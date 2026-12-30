"""Persistent order upload queue derived from SQLite and completed local files.

No credentials, signed URLs, or customer tokens are included in timing logs.
Local delivery is never gated on optional cloud availability.
"""
from datetime import UTC, datetime
import json
import logging
import time

from backend.fulfillment import filenames
from backend.orders import DOWNLOAD_WINDOW
from backend.public_security import private_file
from recorder.storage_lock import StorageBusy, storage_lock

log = logging.getLogger(__name__)


def candidates(store, now):
    with store.connection() as db:
        # Paid, completed files first, oldest ready order first. Never upload
        # unfinished local output or an expired speculative preparation.
        rows = db.execute("SELECT * FROM orders WHERE status='ready' ORDER BY ready_at, id").fetchall()
        has_spec = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='speculative'").fetchone()
        if has_spec:
            rows += db.execute("""SELECT o.* FROM orders o JOIN speculative s ON s.order_id=o.id
                WHERE o.status='pending_payment' AND s.state='done' AND s.expires_at>?
                ORDER BY s.requested_at, o.id""", (now.isoformat(),)).fetchall()
    orders = [store.public(row, now=now) for row in rows]
    return [order for order in orders if order['status'] in ('ready', 'pending_payment')]


def upload_loop(storage, store, cloud, stop):
    next_cleanup = 0.0
    retry_at = {}
    capacity_blocked = set()
    while not stop.is_set():
        attempted = False
        try:
            with storage_lock(storage):
                if time.monotonic() >= next_cleanup:
                    metrics = cloud.cleanup(store)
                    if metrics is not None:
                        log.info('R2 occupancy: %s', metrics)
                    next_cleanup = time.monotonic()+30
                orders = candidates(store, datetime.now(UTC))
                eligible = {o['id'] for o in orders}
                retry_at = {k:v for k,v in retry_at.items() if k in eligible}
                capacity_blocked.intersection_update(eligible)
                for order in orders:
                    if stop.is_set():
                        break
                    identifier = order['id']
                    if retry_at.get(identifier, 0)>time.monotonic():
                        continue
                    root = storage/'exports'/'orders'/identifier
                    paths = [root/name for name in filenames(order)]
                    if not paths or not all(private_file(storage, p) for p in paths):
                        continue
                    if not cloud.needs_order(order, paths):
                        retry_at.pop(identifier, None)
                        capacity_blocked.discard(identifier)
                        continue
                    if not cloud.order_capacity(order, paths):
                        if identifier not in capacity_blocked:
                            log.info('R2 order budget full; keeping local file: %s', identifier)
                            capacity_blocked.add(identifier)
                        continue
                    capacity_blocked.discard(identifier)
                    # Refresh on the next pass so a newly paid order overtakes
                    # queued unpaid work. Do not interrupt a transfer in flight.
                    started = time.monotonic()
                    ready = order['download_expires_at']
                    queued = max(0, (datetime.now(UTC) - (datetime.fromisoformat(ready)-DOWNLOAD_WINDOW)).total_seconds()) if ready else None
                    metrics = {}
                    ok = cloud.publish_order(order, paths, priority=True, metrics=metrics)
                    log.info('Upload metric: %s', json.dumps({'order':identifier,
                        'paid':order['status']=='ready', 'ok':bool(ok),
                        'ready_to_upload_start_s':round(queued,3) if queued is not None else None,
                        'wait_and_upload_s':round(time.monotonic()-started,3), **metrics}))
                    if not ok:
                        retry_at[identifier] = time.monotonic()+15
                    else:
                        retry_at.pop(identifier, None)
                    attempted = True
                    break
        except StorageBusy:
            pass
        except Exception:
            log.warning('Optional R2 upload queue unavailable; local media retained')
        # Short yield between orders; never create an unbounded in-memory queue.
        stop.wait(.2 if attempted else .5)
