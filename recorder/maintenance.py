"""Daily storage maintenance; dry-run unless explicitly enabled."""
from __future__ import annotations
import argparse
import json
import logging
import os
import signal
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event

from recorder.continuous import ARENA_ZONE
from recorder.storage_lock import StorageBusy, storage_lock
from recorder.storage_manager import apply_plan, expire_exports_tick, run
from recorder.settings import Settings, load_settings, minutes
from recorder.backup import snapshot_locked

LOG = logging.getLogger(__name__)
MARKER = '.maintenance-last-success'
HEARTBEAT = '.maintenance-health.json'


def publish_health(storage: Path, status: str, now: datetime) -> None:
    """Operational state for the panel. Failing to write it never stops maintenance."""
    try:
        with NamedTemporaryFile(mode='w', dir=storage, prefix='.maintenance-', delete=False) as f:
            json.dump({'updated_at': now.astimezone(UTC).isoformat(), 'status': status}, f)
        try:
            Path(f.name).replace(storage / HEARTBEAT)
        finally:
            Path(f.name).unlink(missing_ok=True)
    except OSError:
        LOG.warning('Maintenance state unavailable')


def read_health(storage: Path) -> dict | None:
    try:
        path = storage / HEARTBEAT
        if path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        return {'updated_at': datetime.fromisoformat(data['updated_at']).isoformat(), 'status': str(data['status'])}
    except (OSError, ValueError, TypeError, KeyError):
        return None


def maintenance_day(now: datetime, settings: Settings) -> date | None:
    if now.utcoffset() is None:
        raise ValueError('Aware datetime required')
    local = now.astimezone(ARENA_ZONE)
    current = local.hour*60 + local.minute
    begin = minutes(settings.maintenance)
    day = local.date() - timedelta(days=int(current < begin))
    openings = [i*1440 + minutes(settings.start_for(day+timedelta(days=i))) for i in (0,1)]
    span = min(t-begin for t in openings if t > begin)-15
    if (current-begin)%1440 >= span:
        return None
    return day


def eligible(now: datetime, settings: Settings | None = None) -> bool:
    return maintenance_day(now, settings or Settings(weekend_start='15:00')) is not None


def daily_tick(storage: Path, now: datetime) -> str:
    """Apply at most once per scheduled local date."""
    storage = storage.resolve()
    today = maintenance_day(now, load_settings(storage))
    if today is None:
        return 'outside_window'
    try:
        with storage_lock(storage, exclusive=True):
            # Settings may have changed while waiting for the lock.
            if maintenance_day(now, load_settings(storage)) != today:
                return 'outside_window'
            marker = storage / MARKER
            if marker.is_symlink():
                raise ValueError('Invalid maintenance marker')
            if marker.exists():
                last = date.fromisoformat(marker.read_text().strip())
                if last >= today:
                    return 'already_done'
            backup = snapshot_locked(storage, now, today)
            LOG.info('Verified daily backup: %s', backup.name)
            items = apply_plan(storage, now, 7, True)
            # Atomic checkpoint only after successful deletion of the complete plan.
            with NamedTemporaryFile(mode='w', dir=storage, prefix='.maintenance-', delete=False) as f:
                tmp = Path(f.name)
                f.write(today.isoformat() + '\n')
                f.flush()
                os.fsync(f.fileno())
            try:
                tmp.replace(marker)
            finally:
                tmp.unlink(missing_ok=True)
            LOG.info('Daily maintenance complete: %d items', len(items))
            return 'applied'
    except StorageBusy:
        return 'busy'


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--storage', type=Path, default=Path('storage'))
    parser.add_argument('--scheduled', action='store_true', help='Run daily; requires explicit --apply')
    parser.add_argument('--apply', action='store_true', help='Enable daily deletion')
    args = parser.parse_args()
    if args.scheduled != args.apply:
        parser.error('Use --scheduled --apply together, or neither for immediate dry-run')
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    if not args.scheduled:
        try:
            items = run(args.storage)
        except Exception as exc:
            parser.exit(1, f'Maintenance check: {exc}\n')
        print(f'DRY RUN: {len(items)} items; no files deleted')
        return 0
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    LOG.info('Daily maintenance uses shared operational settings (America/Fortaleza)')
    last_status = None
    while not stop.is_set():
        try:
            now = datetime.now(UTC)
            expire_exports_tick(args.storage, now)
            status = daily_tick(args.storage, now)
            if status != last_status:
                LOG.info('Maintenance status: %s', status)
            last_status = status
            publish_health(args.storage, status, now)
        except Exception:
            LOG.exception('Maintenance failed; will retry')
            publish_health(args.storage, 'failed', datetime.now(UTC))
        stop.wait(30)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
