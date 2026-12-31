"""Single-server development fulfillment worker and temporary download tickets."""
import hashlib
import fcntl
from contextlib import contextmanager, nullcontext
import hmac
import logging
import json
import os
import secrets
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from uuid import UUID

from backend.orders import OrderStore
from recorder.catalog import export_ranges, load_catalog
from recorder.storage_lock import StorageBusy, storage_lock
from video_worker.encoding import VideoBusy, VideoPreempted, background_video, give_way, purchase, video_wanted

log = logging.getLogger(__name__)


@contextmanager
def worker_lease(storage: Path):
    """Only one fulfillment owner may recover or process jobs per storage root."""
    storage.mkdir(parents=True, exist_ok=True)
    with (storage / '.fulfillment.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('Another fulfillment worker owns this storage; use one API worker.') from exc
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def filenames(order: dict) -> list[str]:
    names = []
    if order['delivery'] in ('combined', 'both'):
        names.append('hora-completa.mp4' if order['mode'] == 'full_hour' else 'melhores-momentos.mp4')
    if order['delivery'] in ('individual', 'both'):
        names.extend(f'jogada-{i:02d}.mp4' for i in range(1, len(order['ranges']) + 1))
    return names


def fulfill(storage: Path, order: dict):
    ranges = [(datetime.fromisoformat(r['start']), datetime.fromisoformat(r['end'])) for r in order['ranges']]
    segments = load_catalog(storage / 'recordings', order['court'])
    root = storage / 'exports' / 'orders'
    root.mkdir(parents=True, exist_ok=True)
    target = root / str(UUID(order['id']))
    with TemporaryDirectory(prefix='job-', dir=root) as temp:
        work = Path(temp) / 'output'
        work.mkdir()
        for name in filenames(order):
            selected = [ranges[int(name[7:-4]) - 1]] if name.startswith('jogada-') else ranges
            export_ranges(segments, selected, work / name, delivery_quality=order.get('quality', 'original'))
        # Only publish a complete set. A restarted processing job replaces its own output.
        if target.exists():
            shutil.rmtree(target)
        work.rename(target)


def worker(storage: Path, store: OrderStore, stop: Event, speculative=None, cloud=None):
    """One owner, bounded render lanes. Uploading never occupies a render lane."""
    lanes = int(os.getenv('ARENA_EXPORT_WORKERS', '1'))
    if not 1 <= lanes <= 2:
        raise ValueError('ARENA_EXPORT_WORKERS must be between 1 and 2')
    dispatch = Lock()
    active = set()
    # Optional exports give way to people once; the second time they are finished, so
    # that a busy hour does not keep repeating the same half.
    priority, stopped = os.getenv('ARENA_PREVIEW_PRIORITY', '0') == '1', set()

    def needed(identifier):
        # Never when it was paid meanwhile: it became somebody's purchase.
        return video_wanted() and speculative.unpaid(identifier)

    def lane():
        while not stop.is_set():
            order = None
            try:
                with storage_lock(storage):
                    with dispatch:
                        if stop.is_set():
                            return
                        if speculative is not None:
                            speculative.cleanup(storage, exclude=active)
                        # A payment can arrive while a speculative encode is running.
                        # Never claim that same order in a second lane.
                        order = store.claim(exclude=active) if active else store.claim()
                        if order is None and speculative is not None:
                            order = speculative.claim(exclude=active)
                        if order is not None:
                            active.add(order['id'])
                    if order is not None:
                        identifier = order['id']
                        paid = order['status'] == 'processing' if speculative is not None else True
                        start = time.monotonic()
                        created = order.get('created_at')
                        queue_age = max(0, (datetime.now(UTC)-datetime.fromisoformat(created)).total_seconds()) if created else None
                        reused = False
                        outcome = 'failed'
                        try:
                            if paid:
                                reused = speculative is not None and speculative.reusable(storage, order, filenames(order))
                                if not reused:
                                    with purchase():
                                        fulfill(storage, order)
                                store.finish(identifier, True)
                                if speculative is not None:
                                    speculative.forget(identifier)
                            else:
                                once = priority and identifier not in stopped
                                with background_video(), give_way(lambda: needed(identifier)) if once else nullcontext():
                                    fulfill(storage, order)
                                speculative.done(identifier)
                            outcome = 'ready'
                        except VideoBusy as busy:
                            if paid:
                                store.retry_export(identifier)
                            else:
                                speculative.defer_busy(identifier)
                                outcome = 'busy'
                                if isinstance(busy, VideoPreempted):
                                    if len(stopped) >= 1024:
                                        stopped.clear()
                                    stopped.add(identifier)
                                stop.wait(.3)
                        except Exception:
                            if paid:
                                log.exception('Fulfillment failed for %s', identifier)
                                store.retry_export(identifier)
                            else:
                                log.warning('Optional pre-export unavailable for %s', identifier)
                        finally:
                            with dispatch:
                                active.discard(identifier)
                            log.info('Render metric: %s', json.dumps({'order':identifier,'paid':paid,'reused':reused,'outcome':outcome,
                                'checkout_to_claim_s':round(queue_age,3) if queue_age is not None else None,
                                'render_and_finalize_s':round(time.monotonic()-start,3)}))
                if order is None:
                    stop.wait(0.3)
            except StorageBusy:
                stop.wait(1)
            except Exception:
                log.exception('Worker database failure')
                stop.wait(2)

    # Preserve single-lane behavior by default; shared ownership is held by lifespan.
    threads = [Thread(target=lane, name=f'render-{i}', daemon=True) for i in range(lanes-1)]
    for thread in threads:
        thread.start()
    try:
        lane()
    finally:
        stop.set()
        for thread in threads:
            thread.join()


class Tickets:
    def __init__(self):
        self.key = secrets.token_bytes(32)

    def signature(self, identifier: UUID, filename: str, expires: int) -> str:
        return hmac.new(self.key, f'{identifier}/{filename}/{expires}'.encode(), hashlib.sha256).hexdigest()

    def issue(self, identifier: UUID, filename: str, deadline: int | None = None) -> str:
        expires = int(time.time()) + 600
        if deadline is not None:
            expires = min(expires, deadline)
        return f'/api/downloads/{identifier}/{filename}?expires={expires}&signature={self.signature(identifier, filename, expires)}'

    def valid(self, identifier: UUID, filename: str, expires: int, signature: str) -> bool:
        return (expires >= time.time() and len(signature) == 64 and signature.isascii()
                and hmac.compare_digest(self.signature(identifier, filename, expires), signature))
