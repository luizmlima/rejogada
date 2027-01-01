"""Bounded API guard for a single Uvicorn process; not a replacement for a firewall."""
import asyncio
import os
import secrets
from ipaddress import ip_address, ip_network
import re
import shutil
import time
from pathlib import Path
from threading import BoundedSemaphore, Event, Lock

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from starlette.responses import JSONResponse

from backend.media_delivery import FairSlots

MAX_BODY = 16 * 1024
# Provisional pilot limits. Keep free space for recording and paid exports.
PREVIEW_CACHE_MAX_BYTES = 2 * 1024**3
PREVIEW_FREE_RESERVE_BYTES = 10 * 1024**3
PREVIEW_TTL_SECONDS = 48 * 60 * 60  # local files only; R2 has its own 24-hour rule
# From this age on a local preview is a convenience: it is the first to leave
# when space is needed, so it never displaces today's previews.
PREVIEW_SPARE_SECONDS = 24 * 60 * 60
PREVIEW_LINK_SECONDS = 24 * 60 * 60  # longest signed address of a preview
SINGLE_RANGE = re.compile(rb'bytes=(?:[0-9]{1,19}-[0-9]{0,19}|-[0-9]{1,19})')


async def safe_validation_error(request: Request, exc: RequestValidationError):
    # Do not echo untrusted data (including passwords or order tokens), and
    # avoid serializing non-finite floats from invalid JSON/model input.
    return JSONResponse({'detail': 'Invalid request data'}, status_code=422)


def preview_budget() -> int:
    if "ARENA_PREVIEW_CACHE_MAX_MIB" not in os.environ:
        return PREVIEW_CACHE_MAX_BYTES
    limit = int(os.environ["ARENA_PREVIEW_CACHE_MAX_MIB"]) * 1024**2
    if not 1 <= limit <= 24 * 1024**3:
        raise ValueError("Invalid preview cache budget")
    return limit


def preview_shortage(root: Path) -> int:
    """Bytes missing to respect the free-disk reserve; zero when there is room."""
    return max(0, PREVIEW_FREE_RESERVE_BYTES - shutil.disk_usage(root).free)


def preview_capacity(root: Path, *, reserve_bytes=0) -> bool:
    """Bound retained preview bytes; this is admission control, not a disk quota."""
    if root.is_symlink() or root.parent.is_symlink():
        return False
    if shutil.disk_usage(root).free < PREVIEW_FREE_RESERVE_BYTES:
        return False
    limit = preview_budget() - reserve_bytes
    if limit <= 0:
        return False
    total = 0
    for path in root.iterdir():
        if path.is_symlink():
            return False
        if path.is_file():
            total += path.stat().st_size
            if total >= limit:
                return False
    return True


# Simultaneous unpaid orders per origin; the store accepts 300 in total.
UNPAID_ORDERS_PER_ORIGIN = 60
# (per-client, across all clients), per fixed 60-second window.
LIMITS = {'all': (240, 1200), 'preview': (24, 48), 'catalog': (60, 240), 'order': (30, 120), 'image': (120, 480)}
# Protected tunnel pilot: accommodate several players behind the same Wi-Fi/NAT.
# This is request admission, not an increase in simultaneous encoding/transfers.
TUNNEL_LIMITS = LIMITS | {'preview': (90, 180), 'image': (480, 960)}
HASHED_ASSET = re.compile(r'/assets/[A-Za-z0-9_.-]+-[A-Za-z0-9_-]{8,}\.(?:js|css|woff2|png|webp|svg)')


def client_identity(scope, trust_cloudflare=False):
    peer = (scope.get('client') or ('unknown', 0))[0]
    if not trust_cloudflare or peer not in ('127.0.0.1', '::1'):
        return peer
    values = [v for k, v in scope.get('headers', ()) if k.lower() == b'cf-connecting-ip']
    if len(values) != 1 or len(values[0]) > 45 or b'%' in values[0]:
        return peer
    try:
        address = ip_address(values[0].decode('ascii'))
        # Canonicalize mapped IPv4 and IPv6 to avoid equivalent buckets.
        return str(getattr(address, 'ipv4_mapped', None) or address)
    except (ValueError, UnicodeError):
        return peer

# One active encoder and up to nine admitted preview requests waiting/reading.
# Separate from catalog and checkout slots; all requests still share the global cap.
CATALOG_ADMISSION_SLOTS = 12
PREVIEW_ADMISSION_SLOTS = 10
PREVIEW_WAIT_SECONDS = 60
ABANDONED = 'arena.abandoned'  # scope key: set when the visitor disconnects
# With every waiting place taken, a few requests may still look for a block that is
# already prepared. They never wait nor encode: a miss is answered as busy at once.
READY_ONLY = 'arena.ready_only'  # scope key
READY_ADMISSION_SLOTS = 4
BUSY_DETAIL = 'Server busy. Please retry.'
# Optional editor pictures: they only ever wait for each other.
IMAGE_ADMISSION_SLOTS = 8
IMAGE = re.compile(r'/api/courts/[^/]+/filmstrip/[^/]+')
PUBLIC_READ = re.compile(r'/api/(?:health|courts|checkout/config|courts/court0[1-4]/(?:recordings|filmstrip/[0-9]{1,10})|previews/[0-9a-fA-F-]{36})')
PUBLIC_POST = re.compile(r'/api/courts/court0[1-4]/(?:preview|quote)')


# Who is asking for video, only to divide the transfers fairly: a random number of this
# browser session. It identifies nobody, and is neither stored nor logged here. Who sends
# none shares the places of one visitor with the others like that at the same address.
VISIT_COOKIE = 'arena_visita'
VISIT = re.compile(r'[A-Za-z0-9_-]{22}')
PURCHASE = re.compile(r'/api/downloads/([0-9a-fA-F-]{36})/')
PREVIEW_TRANSFERS, PREVIEW_TRANSFERS_PER_VISIT = 8, 2  # one asks for a block at a time; two tabs
DOWNLOADS, DOWNLOADS_PER_ORDER = 5, 3


def visit_of(scope):
    for name, value in scope.get('headers', ()):
        if name.lower() == b'cookie':
            for pair in value.decode('latin-1').split(';'):
                key, _, token = pair.strip().partition('=')
                if key == VISIT_COOKIE and VISIT.fullmatch(token):
                    return token
    return None


class RequestLimits:
    def __init__(self, clock=time.monotonic, limits=None):
        self.clock = clock
        self.limits = LIMITS if limits is None else limits
        self.lock = Lock()
        self.window = -1
        self.total = {}
        self.clients = {}

    def allow(self, ip, group):
        with self.lock:
            window = int(self.clock() // 60)
            if window != self.window:
                self.window = window
                self.total.clear()
                self.clients.clear()
            # Editor pictures have a budget of their own, so that they
            # never use up the requests of a checkout behind the same address.
            groups = (group,) if group in ('all', 'image') else ('all', group)
            for g in groups:
                per_ip, global_limit = self.limits[g]
                if self.total.get(g, 0) >= global_limit or self.clients.get((ip, g), 0) >= per_ip:
                    return False
            for g in groups:
                self.total[g] = self.total.get(g, 0) + 1
                self.clients[ip, g] = self.clients.get((ip, g), 0) + 1
            return True


class OrderQuota:
    """Unpaid orders one origin may keep open, so it cannot fill the store alone.

    In memory only: no address is persisted or logged. The limit stays far above
    an arena sharing one Wi-Fi address, and a paid or expired order frees its slot.
    """

    def __init__(self, limit=UNPAID_ORDERS_PER_ORIGIN):
        self.limit = limit
        self.lock = Lock()
        self.orders = {}

    @staticmethod
    def origin(scope, trust_cloudflare=False):
        """A stable origin, or None when every client shares the loopback peer."""
        try:
            address = ip_address(client_identity(scope, trust_cloudflare))
        except ValueError:
            return None
        if address.is_loopback:
            return None
        # One IPv6 subscriber normally controls a whole /64.
        return str(address) if address.version == 4 else str(ip_network((address, 64), strict=False))

    def create(self, origin, unpaid, create):
        """Run create() if the origin has room. unpaid(ids) filters open orders."""
        if origin is None:
            return create()
        with self.lock:
            # Drop finished orders everywhere: bounded by the store admission limit.
            tracked = unpaid({i for ids in self.orders.values() for i in ids})
            self.orders = {k: left for k, ids in self.orders.items() if (left := ids & tracked)}
            if len(self.orders.get(origin, ())) >= self.limit:
                return None
            order = create()
            self.orders.setdefault(origin, set()).add(order['id'])
            return order


def group_for(path, method):
    if IMAGE.fullmatch(path):
        return 'image'
    if method == 'POST' and path.endswith('/preview'):
        return 'preview'
    if path.endswith(('/recordings', '/quote')):
        return 'catalog'
    if method == 'POST' and path.endswith(('/orders', '/simulate-payment', '/pix', '/orders/recover')):
        return 'order'
    return 'all'


def private_file(root: Path, path: Path) -> bool:
    """Do not serve symlinked files or directories beneath the resolved storage root."""
    try:
        relative = path.relative_to(root)
        candidate = root
        for part in relative.parts:
            if part in ('.', '..'):
                return False
            candidate = candidate / part
            if candidate.is_symlink():
                return False
        return candidate.resolve(strict=True).is_relative_to(root) and candidate.is_file()
    except (OSError, RuntimeError, ValueError):
        return False


class PublicGuard:
    def __init__(self, app, *, public_mode=False, media=None, trust_cloudflare=False):
        self.app = app
        self.public_mode = public_mode
        self.media = media
        self.trust_cloudflare = trust_cloudflare
        self.limits = RequestLimits(limits=TUNNEL_LIMITS if trust_cloudflare else LIMITS)
        self.slots = BoundedSemaphore(32)
        self.catalog_slots = BoundedSemaphore(CATALOG_ADMISSION_SLOTS)
        self.preview_slots = BoundedSemaphore(PREVIEW_ADMISSION_SLOTS)
        self.ready_slots = BoundedSemaphore(READY_ADMISSION_SLOTS)
        self.image_slots = BoundedSemaphore(IMAGE_ADMISSION_SLOTS)
        self.preview_turn = asyncio.Lock()
        self.parallel_hits = os.environ.get('ARENA_PREVIEW_PARALLEL_HITS') == '1'
        self.media_slots = FairSlots(PREVIEW_TRANSFERS, PREVIEW_TRANSFERS_PER_VISIT)
        self.download_slots = FairSlots(DOWNLOADS, DOWNLOADS_PER_ORDER)
        # Slow uploads and checkout writes must not exhaust all API slots.
        self.write_slots = BoundedSemaphore(12)
        self.order_slots = BoundedSemaphore(8)
        self.order_read_slots = BoundedSemaphore(8)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope['path'].startswith('/api/'):
            return await self._handle(scope, receive, send)
        path = scope['path']
        acquired = []
        method = scope['method']
        group = group_for(path, method)
        needed = [self.image_slots if group == 'image' else self.slots]
        if group == 'preview':
            needed.append(self.preview_slots)
        elif method in ('POST', 'PUT', 'PATCH'):
            needed.append(self.write_slots)
        if group == 'order':
            needed.append(self.order_slots)
        if method in ('GET', 'HEAD') and path.startswith('/api/orders/'):
            needed.append(self.order_read_slots)
        if group == 'catalog':
            needed.append(self.catalog_slots)
        try:
            for semaphore in needed:
                if not semaphore.acquire(blocking=False):
                    if semaphore is self.preview_slots and self.parallel_hits and self.ready_slots.acquire(blocking=False):
                        acquired.append(self.ready_slots)
                        scope = scope | {READY_ONLY: True}
                        continue
                    return await JSONResponse({'detail': BUSY_DETAIL}, status_code=503,
                        headers={'Retry-After': '5', 'Cache-Control': 'no-store',
                                 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
                                 'X-Frame-Options': 'DENY'})(scope, receive, send)
                acquired.append(semaphore)
            return await self._handle(scope, receive, send)
        finally:
            for semaphore in reversed(acquired):
                semaphore.release()

    async def _handle(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path, method = scope['path'], scope['method']
        visit = visit_of(scope)
        new_visit = visit is None and path.startswith('/api/courts')

        async def secured_send(message):
            if message['type'] == 'http.response.start':
                headers = list(message.get('headers', []))
                cache = (b'private, max-age=31536000, immutable'
                         if method in ('GET', 'HEAD') and message['status'] in (200, 304)
                         and HASHED_ASSET.fullmatch(path) else b'no-store')
                if new_visit:
                    headers.append((b'set-cookie', f'{VISIT_COOKIE}={secrets.token_urlsafe(16)}; Path=/api; HttpOnly; SameSite=Strict'.encode()))
                security = [(b'cache-control', cache), (b'x-content-type-options', b'nosniff'),
                            (b'referrer-policy', b'no-referrer'), (b'x-frame-options', b'DENY')]
                names = {k for k, _ in security}
                message = dict(message, headers=[(k, v) for k, v in headers if k.lower() not in names] + security)
            await send(message)

        async def reject(status, detail, headers=None):
            await JSONResponse({'detail': detail}, status_code=status, headers=headers)(scope, receive, secured_send)

        # In public trial mode, no checkout, payment, order or purchased download route is reachable.
        if self.public_mode and not ((method in ('GET', 'HEAD') and PUBLIC_READ.fullmatch(path))
                                     or (method == 'POST' and PUBLIC_POST.fullmatch(path))):
            return await reject(404, 'Not found')
        if not path.startswith('/api/'):
            return await self.app(scope, receive, secured_send)
        # Opt-in only for a dedicated, loopback-only Cloudflare Tunnel origin.
        # Never trust X-Forwarded-For or headers from a non-loopback peer.
        ip = client_identity(scope, self.trust_cloudflare)
        if not self.limits.allow(ip, group_for(path, method)):
            return await reject(429, 'Too many requests. Try again shortly.', {'Retry-After': '60'})
        if path.startswith(('/api/previews/', '/api/downloads/')):
            ranges = [v for k, v in scope['headers'] if k.lower() == b'range']
            # Browser playback and resume need a single byte range, not multipart.
            if ranges and (len(ranges) != 1 or not SINGLE_RANGE.fullmatch(ranges[0])):
                return await reject(400, 'Invalid or unsupported byte range')
        disconnect_receive = receive
        if method in ('POST', 'PUT', 'PATCH'):
            lengths = [v for k, v in scope['headers'] if k.lower() == b'content-length']
            if lengths:
                if len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 10:
                    return await reject(400, 'Invalid content length')
                if int(lengths[0]) > MAX_BODY:
                    return await reject(413, 'Request too large')
            body = bytearray()
            deadline = time.monotonic() + 10
            while True:
                try:
                    chunk = await asyncio.wait_for(receive(), timeout=max(0, deadline - time.monotonic()))
                except TimeoutError:
                    return await reject(408, 'Request timeout')
                if chunk['type'] == 'http.disconnect':
                    return
                if chunk['type'] != 'http.request':
                    return await reject(400, 'Invalid request')
                data = chunk.get('body', b'')
                if len(body) + len(data) > MAX_BODY:
                    return await reject(413, 'Request too large')
                body.extend(data)
                if not chunk.get('more_body', False):
                    break
            if body:
                types = [v.split(b';', 1)[0].strip().lower() for k, v in scope['headers'] if k.lower() == b'content-type']
                if types != [b'application/json']:
                    return await reject(415, 'Expected application/json')
            original_receive = receive
            delivered = False

            async def replay_receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
                return await original_receive()
            receive = replay_receive
        if group_for(path, method) != 'preview':
            if self.media is not None and method == 'GET' and path.startswith(('/api/previews/', '/api/downloads/')):
                kind = 'preview' if path.startswith('/api/previews/') else 'download'
                # Only actual origin bodies take a place; a signed R2 redirect never waits.
                slots = self.media_slots if kind == 'preview' else self.download_slots
                order = PURCHASE.match(path)
                session = order[1].lower() if order else visit or f'address {ip}'
                return await self.media.serve(self.app, scope, receive, secured_send, kind, slots=slots, session=session)
            return await self.app(scope, receive, secured_send)

        # Queue only after body validation and peer/global rate admission. Waiting
        # is async, before the storage lock and before Starlette's worker thread.
        # The lock is FIFO on the single ASGI event loop; the outer semaphore
        # bounds queued+active requests and preserves catalog/checkout capacity.
        async def wait_disconnect():
            while True:
                if (await disconnect_receive())['type'] == 'http.disconnect':
                    return
                await asyncio.sleep(0.05)

        if self.parallel_hits:
            # Endpoint serializes actual cache misses. The outer preview slot
            # limit still bounds both hits and waiters. A visitor who leaves
            # gives the place in that queue back.
            abandoned = Event()

            async def watch():
                await wait_disconnect()
                abandoned.set()
            watcher = asyncio.create_task(watch())

            async def watched_receive():
                if not delivered:
                    return await replay_receive()
                await asyncio.shield(watcher)
                return {'type': 'http.disconnect'}
            try:
                return await self.app(scope | {ABANDONED: abandoned}, watched_receive, secured_send)
            finally:
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)

        turn = asyncio.create_task(self.preview_turn.acquire())
        disconnected = asyncio.create_task(wait_disconnect())
        try:
            done, _ = await asyncio.wait((turn, disconnected),
                timeout=PREVIEW_WAIT_SECONDS, return_when=asyncio.FIRST_COMPLETED)
            if disconnected in done:
                disconnected.result()
                return
            if turn not in done:
                return await reject(503, 'Preview queue busy. Please retry.', {'Retry-After': '5'})
            await turn
            disconnected.cancel()
            await asyncio.gather(disconnected, return_exceptions=True)
            return await self.app(scope, receive, secured_send)
        finally:
            # Also release if a timeout/disconnect races with acquiring the lock.
            turn.cancel()
            disconnected.cancel()
            await asyncio.gather(turn, disconnected, return_exceptions=True)
            if not turn.cancelled() and turn.exception() is None and turn.result():
                self.preview_turn.release()
