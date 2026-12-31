"""Private R2 object cache. Disabled by default; no credentials in URLs or logs except S3 signatures.
One writer process per dedicated prefix; remote inventory is authoritative for admission.
"""
from dataclasses import dataclass
from datetime import datetime
import logging
import os
import re
from threading import Lock
import time
from uuid import UUID

from backend.orders import download_deadline
from backend.public_security import private_file

log = logging.getLogger(__name__)
PREFIX = 'rejogada-v1/'
PREVIEW = re.compile(r'rejogada-v1/previews/(\d+)/([0-9a-f-]{36})\.mp4')
ORDER = re.compile(r'rejogada-v1/orders/([0-9a-f-]{36})/(\d+-\d+)/([a-z0-9-]+\.mp4)')


@dataclass(frozen=True)
class Config:
    account: str
    bucket: str
    preview_limit: int = 9_000_000_000
    order_limit: int = 1_000_000_000
    upload_mbps: int = 8

    def __post_init__(self):
        if not re.fullmatch('[a-f0-9]{32}', self.account) or not re.fullmatch('[a-z0-9][a-z0-9-]{1,61}[a-z0-9]', self.bucket):
            raise ValueError('Invalid R2 account or bucket')
        if not 0 < self.preview_limit <= 9_000_000_000 or not 0 < self.order_limit <= 1_000_000_000 or not 1 <= self.upload_mbps <= 100:
            raise ValueError('Invalid R2 budget or upload rate')

    @property
    def bandwidth_bytes(self):
        # Separate, concurrently usable lanes. The sum never exceeds the
        # configured R2 payload budget; at 8 Mbps this is 3 + 5 Mbps.
        total = self.upload_mbps * 1_000_000 // 8
        preview = total * 3 // 8
        return {"previews": preview, "orders": total-preview}

    @property
    def endpoint(self):
        return f'https://{self.account}.r2.cloudflarestorage.com'

    @classmethod
    def environment(cls):
        if os.getenv('ARENA_R2_ENABLED', '0') != '1':
            return None
        return cls(os.environ['ARENA_R2_ACCOUNT'], os.environ['ARENA_R2_BUCKET'],
                   int(os.getenv('ARENA_R2_PREVIEW_BYTES', '9000000000')),
                   int(os.getenv('ARENA_R2_ORDER_BYTES', '1000000000')),
                   int(os.getenv('ARENA_R2_UPLOAD_MBPS', '8')))


def make_cache(storage):
    cfg = Config.environment()
    if cfg is None:
        return None
    import boto3
    from botocore.config import Config as SDKConfig
    from boto3.s3.transfer import TransferConfig
    sdk = boto3.client('s3', endpoint_url=cfg.endpoint, region_name='auto',
                       aws_access_key_id=os.environ['ARENA_R2_ACCESS_KEY'],
                       aws_secret_access_key=os.environ['ARENA_R2_SECRET_KEY'],
                       config=SDKConfig(signature_version='s3v4', s3={'addressing_style':'path'},
                                        connect_timeout=3, read_timeout=10, retries={'total_max_attempts':1},
                                        request_checksum_calculation='when_required', response_checksum_validation='when_required'))
    transfers = {group: TransferConfig(max_concurrency=1, max_bandwidth=rate,
                       multipart_threshold=16*1024**2, multipart_chunksize=8*1024**2,
                       preferred_transfer_client='classic')
                 for group, rate in cfg.bandwidth_bytes.items()}
    return R2Cache(storage, cfg, sdk, transfers=transfers)


class R2Cache:
    def __init__(self, storage, config, client, *, transfers=None, clock=time.time):
        self.storage, self.config, self.client, self.clock = storage, config, client, clock
        self.transfers = transfers or {'previews': None, 'orders': None}
        self.lanes = {group: Lock() for group in ('previews', 'orders')}
        self.inventory = Lock()
        self.inflight = {}  # reservations, protected by inventory
        self.objects = {}  # key -> bytes, protected by inventory for mutations
        self.synced = False
        self.next_sync = 0
        self.next_retry = 0
        self.uploads = self.deletes = self.errors = 0
        self.synced_at = None
        self.usage = None  # optional daily counters; never adds a request

    def _count(self, name, amount=1):
        if self.usage is not None:
            self.usage.add(name, amount)

    def status(self):
        """Occupancy from the inventory already in memory. No request to R2."""
        objects = self.objects.copy()
        previews = [k for k in objects if k.startswith(PREFIX+'previews/')]
        deadlines = [int(m[1]) for k in previews if (m := PREVIEW.fullmatch(k))]
        return {'synced': self.synced, 'synced_at': self.synced_at,
                'preview_bytes': sum(objects[k] for k in previews), 'preview_objects': len(previews),
                'preview_limit_bytes': self.config.preview_limit,
                'next_expiry': min(deadlines, default=None),
                'order_bytes': sum(n for k, n in objects.items() if k.startswith(PREFIX+'orders/')),
                'order_objects': sum(k.startswith(PREFIX+'orders/') for k in objects),
                'order_limit_bytes': self.config.order_limit, 'upload_mbps': self.config.upload_mbps,
                'uploads': self.uploads, 'deletes': self.deletes, 'errors': self.errors}

    def idle_mbps(self):
        """What the upload lanes are not using now. No lock: one reading a little late
        only delays by one chunk the return of the bandwidth."""
        rates, busy = self.config.bandwidth_bytes, tuple(self.inflight.copy())
        return sum(rate for group, rate in rates.items() if not any(key.startswith(f'{PREFIX}{group}/') for key in busy)) * 8 / 1_000_000

    def _used(self, group):
        # A remote listing may already contain a just-completed in-flight PUT.
        # Count each key once, including its reservation, until it is committed.
        prefix = PREFIX+group+'/'
        return sum(n for k,n in (self.objects | self.inflight).items() if k.startswith(prefix))

    def _fits(self, group, sizes, limit):
        current = self.objects | self.inflight
        return self._used(group) + sum(n-current.get(k, 0) for k,n in sizes.items()) <= limit

    def _failure(self):
        self.errors += 1
        self._count('r2_errors')
        self.next_retry = self.clock()+15
        # Ambiguous upload/delete: re-list before admitting more bytes.
        self.synced = False
        log.warning('R2 operation unavailable; retaining local media')

    def _sync(self):
        objects = {}
        pages = self.client.get_paginator('list_objects_v2').paginate(Bucket=self.config.bucket, Prefix=PREFIX)
        for page in pages:
            self._count('r2_class_a')
            for obj in page.get('Contents', []):
                if obj['Key'].startswith(PREFIX):
                    objects[obj['Key']] = int(obj['Size'])
        self.objects = objects
        self.synced = True
        self.synced_at = self.clock()
        self.next_sync = self.clock()+300

    def _ensure(self):
        if self.clock() < self.next_retry:
            return False
        if not self.synced or self.clock() >= self.next_sync:
            self._sync()
        return True

    def _delete(self, key):
        self.client.delete_object(Bucket=self.config.bucket, Key=key)
        self.objects.pop(key, None)
        self.deletes += 1

    def _put(self, key, path, limit, group, filename=None):
        # Caller holds the group lane, but never the inventory lock across a
        # long transfer. Both lanes reserve against the same authoritative list.
        if not private_file(self.storage, path):
            return False
        size = path.stat().st_size
        if size <= 0:
            return False
        with self.inventory:
            if not self._ensure():
                return False
            if self.objects.get(key) == size:
                return True
            if not self._fits(group, {key: size}, limit):
                return False
            self.inflight[key] = size
        args = {'ContentType':'video/mp4', 'CacheControl':'private, no-store'}
        if filename:
            args['ContentDisposition'] = f'attachment; filename="{filename}"'
        # One PUT, or a multipart upload: create, 8 MiB parts and complete.
        self._count('r2_class_a', 1 if size < 16*1024**2 else 2 + -(-size // (8*1024**2)))
        try:
            self.client.upload_file(str(path), self.config.bucket, key, ExtraArgs=args,
                                    Config=self.transfers[group])
            with self.inventory:
                self.objects[key] = size
                self.uploads += 1
            self._count('r2_upload_bytes', size)
            return True
        except Exception:
            with self.inventory:
                self._failure()
            return False
        finally:
            with self.inventory:
                self.inflight.pop(key, None)

    def _preview_present(self, identifier, now):
        return self.synced and any((m:=PREVIEW.fullmatch(k)) and m[2]==str(identifier) and
                                   int(m[1])>now for k in self.objects.copy())

    def has_preview(self, identifier):
        return self._preview_present(identifier, int(self.clock()))

    def publish_preview(self, identifier, path, start, *, demand=False, wait=False):
        now = int(self.clock())
        recorded = int(start.timestamp())
        if recorded > now or recorded+172800 <= now:
            return False
        deadline = recorded+86400
        if deadline <= now:
            if not demand:
                return False
            deadline = min(now+900, recorded+172800)
        # A cache hit needs neither upload lane, even during a slow order PUT.
        if self._preview_present(identifier, now):
            return True
        lane = self.lanes['previews']
        # Brief wait for a concurrent identical upload; do not accumulate an
        # unbounded queue of HTTP handlers when the lane is busy.
        acquired = (lane.acquire() if wait else lane.acquire(timeout=1.0) if demand
                    else lane.acquire(blocking=False))
        if not acquired:
            return self._preview_present(identifier, int(self.clock()))
        try:
            with self.inventory:
                if not self._ensure():
                    return False
                if self._preview_present(identifier, int(self.clock())):
                    return True
            if deadline <= self.clock():
                return False
            return self._put(f'{PREFIX}previews/{deadline}/{UUID(str(identifier))}.mp4', path, self.config.preview_limit, 'previews')
        except Exception:
            with self.inventory:
                self._failure()
            return False
        finally:
            lane.release()

    @staticmethod
    def order_key(identifier, path):
        stat = path.stat()
        return f'{PREFIX}orders/{UUID(str(identifier))}/{stat.st_mtime_ns}-{stat.st_size}/{path.name}'

    def needs_order(self, order, paths):
        # Immutable snapshot: no need to wait for an unrelated preview upload.
        if not self.synced:
            return True
        try:
            objects = self.objects.copy()
            return any(self.order_key(order['id'], p) not in objects for p in paths)
        except OSError:
            return False

    def order_capacity(self, order, paths):
        """False only for a known budget rejection, not a temporary outage.

        Called by the uploader before scheduling work, so full buckets do not
        repeatedly trigger PUT attempts. Cleanup can make the order eligible again.
        """
        try:
            sizes = {self.order_key(order['id'], p): p.stat().st_size for p in paths}
            with self.inventory:
                return not self.synced or self._fits('orders', sizes, self.config.order_limit)
        except OSError:
            return True

    def publish_order(self, order, paths, *, priority=False, metrics=None):
        lane = self.lanes['orders']
        acquired = False
        started = time.monotonic()
        locked_at = None
        outcome = 'busy'
        try:
            acquired = lane.acquire(blocking=priority)
            if not acquired:
                return False
            locked_at = time.monotonic()
            if not paths or not all(private_file(self.storage, p) for p in paths):
                outcome = 'missing'
                return False
            sizes = {self.order_key(order['id'], p): p.stat().st_size for p in paths}
            with self.inventory:
                if not self._ensure():
                    outcome = 'unavailable'
                    return False
                if not self._fits('orders', sizes, self.config.order_limit):
                    outcome = 'capacity'
                    return False
            ok = all(self._put(self.order_key(order["id"], p), p,
                               self.config.order_limit, 'orders', p.name) for p in paths)
            outcome = 'uploaded' if ok else 'unavailable'
            return ok
        except Exception:
            with self.inventory:
                self._failure()
            outcome = 'unavailable'
            return False
        finally:
            if metrics is not None:
                metrics['lock_wait_s'] = round((locked_at or time.monotonic())-started,3)
                metrics['r2_io_s'] = round(time.monotonic()-locked_at,3) if locked_at is not None else 0
                metrics['outcome'] = outcome
            if acquired:
                lane.release()

    def _sign(self, key, deadline):
        ttl = min(600, int(deadline-self.clock()))
        if ttl < 1:
            return None
        return self.client.generate_presigned_url('get_object', Params={'Bucket': self.config.bucket,'Key':key}, ExpiresIn=ttl)

    def preview_url(self, identifier, deadline):
        if not self.synced:
            return None
        try:
            # Signing is local; do not wait for unrelated uploads or cleanup.
            for key in self.objects.copy():
                match = PREVIEW.fullmatch(key)
                if match and match[2] == str(identifier) and int(match[1])>self.clock():
                    return self._sign(key, min(deadline, int(match[1])))
        except Exception:
            log.warning('R2 signature unavailable; retaining local media')
        return None

    def order_url(self, identifier, path, deadline):
        if not self.synced:
            return None
        try:
            key = self.order_key(identifier, path)
            if self.objects.get(key) == path.stat().st_size:
                return self._sign(key, deadline)
        except Exception:
            log.warning('R2 signature unavailable; retaining local media')
        return None

    def cleanup(self, store):
        if not self.inventory.acquire(blocking=False):
            return
        try:
            if not self._ensure():
                return
            now = self.clock()
            with store.connection() as db:
                rows = {r['id']:r for r in db.execute('SELECT id,status,ready_at FROM orders')}
                specs = {}
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='speculative'").fetchone():
                    specs = {r[0]: datetime.fromisoformat(r[1]).timestamp() for r in db.execute("SELECT order_id,expires_at FROM speculative WHERE state IN ('attempted','done')")}
            for key in list(self.objects):
                if key in self.inflight:
                    continue  # never delete an object while its PUT is in flight
                p = PREVIEW.fullmatch(key)
                o = ORDER.fullmatch(key)
                if p and int(p[1])<=now:
                    self._delete(key)
                elif o:
                    row = rows.get(o[1])
                    keep = bool(row and (row['status'] in ('paid','processing') or
                           (row['status']=='pending_payment' and specs.get(o[1],0)>now) or
                           (row['status']=='ready' and row['ready_at'] and download_deadline(row['ready_at']).timestamp()>now)))
                    if not keep:
                        self._delete(key)
            return {'preview_bytes':sum(n for k,n in self.objects.items() if k.startswith(PREFIX+'previews/')),
                    'order_bytes':sum(n for k,n in self.objects.items() if k.startswith(PREFIX+'orders/')),
                    'uploads':self.uploads,'deletes':self.deletes,'errors':self.errors}
        except Exception:
            self._failure()
        finally:
            self.inventory.release()
