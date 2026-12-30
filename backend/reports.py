"""Read-only aggregates for the private panel, from data the arena already keeps.

Nothing here contacts Mercado Pago or R2, or changes an order. A number that is
not recorded is returned as None, never estimated silently.
"""
from __future__ import annotations

import csv
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from backend import media_delivery
from backend.usage import read_usage
from recorder import health, maintenance
from recorder.catalog import read_manifest, session_anchor
from recorder.continuous import ARENA_ZONE, COURTS
from recorder.host import cpu_temperature_c, host_stats
from recorder.settings import Settings, minutes

BUCKETS = {'day': 30, 'week': 12, 'month': 12}
# https://developers.cloudflare.com/r2/pricing/ : Standard storage, per month.
FREE_TIER = {'storage_gb_month': 10, 'class_a': 1_000_000, 'class_b': 10_000_000}


def period_starts(today: date, group: str) -> list[date]:
    """First local day of each period, oldest first, ending with the current one."""
    if group == 'day':
        return [today - timedelta(days=n) for n in reversed(range(BUCKETS['day']))]
    if group == 'week':  # Monday to Sunday
        monday = today - timedelta(days=today.weekday())
        return [monday - timedelta(weeks=n) for n in reversed(range(BUCKETS['week']))]
    index = today.year * 12 + today.month - 1
    return [date(n // 12, n % 12 + 1, 1) for n in range(index - BUCKETS['month'] + 1, index + 1)]


def _totals() -> dict:
    return {'paid': 0, 'gross_cents': 0, 'refunded': 0, 'refunded_cents': 0,
            'refund_pending': 0, 'refund_pending_cents': 0}


def _add(total: dict, row):
    if row['cents']:
        total['paid'] += row['n']
        total['gross_cents'] += row['cents']
        if row['refund'] in ('confirmed', 'simulated'):
            total['refunded'] += row['n']
            total['refunded_cents'] += row['cents']
        elif row['status'] == 'failed':
            total['refund_pending'] += row['n']
            total['refund_pending_cents'] += row['cents']


def sales(db, now: datetime, group: str, paid_sql: str) -> dict:
    """Orders by local creation day. Caller registers effective_status.

    Real money and tests never share a total. An unpaid order only belongs to
    one of them once a Pix charge exists; the rest is `uncharged`.
    """
    today = now.astimezone(ARENA_ZONE).date()
    starts = period_starts(today, group)
    summary = {name: {'current': period_starts(today, name)[-1], 'previous': period_starts(today, name)[-2]}
               for name in BUCKETS}
    since = min([starts[0], *(s['previous'] for s in summary.values())])
    db.create_function('local_day', 1, lambda value: datetime.fromisoformat(value).astimezone(ARENA_ZONE).date().isoformat(), deterministic=True)
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    charged = {name: f"EXISTS(SELECT 1 FROM {name} p WHERE p.order_id=o.id)" if name in tables else '0'
               for name in ('pix_live', 'pix_sandbox')}
    review = ' OR '.join(f"EXISTS(SELECT 1 FROM {name} p WHERE p.order_id=o.id AND p.state='review')"
                         for name in charged if name in tables) or '0'
    rows = db.execute(f"""SELECT day,court,source,status,refund,in_review,COUNT(*) n,SUM(cents) cents FROM (
            SELECT local_day(created_at) AS day, json_extract(selection,'$.court') AS court, refund_state AS refund,
              CASE WHEN payment_hold=1 THEN status ELSE effective_status(status,ready_at,created_at) END AS status,
              {paid_sql} AS cents, ({review}) AS in_review,
              CASE WHEN payment_source='pix_live' OR {charged['pix_live']} THEN 'live'
                   WHEN {paid_sql}>0 OR payment_source!='unknown' OR {charged['pix_sandbox']} THEN 'test'
                   ELSE 'uncharged' END AS source
            FROM orders o WHERE created_at>=?)
        GROUP BY day,court,source,status,refund,in_review""",
        (datetime.combine(since, datetime.min.time(), ARENA_ZONE).astimezone(UTC).isoformat(),)).fetchall()

    result = {source: {'series': [{'start': s.isoformat(), 'paid': 0, 'gross_cents': 0} for s in starts],
                       'summary': {name: {'current': _totals(), 'previous': _totals()} for name in BUCKETS},
                       'courts': {court: _totals() for court in COURTS}, 'range': _totals(),
                       'payments': {'approved': 0, 'pending': 0, 'review': 0, 'expired': 0}} for source in ('live', 'test')}
    uncharged = {'pending': 0, 'expired': 0}
    for row in rows:
        day = date.fromisoformat(row['day'])
        inside = day >= starts[0]
        unpaid = 'expired' if row['status'] == 'expired' else 'pending'
        if row['source'] == 'uncharged':
            if inside:
                uncharged[unpaid] += row['n']
            continue
        target = result[row['source']]
        for name, limits in summary.items():
            if day >= limits['previous']:
                _add(target['summary'][name]['current' if day >= limits['current'] else 'previous'], row)
        if not inside:
            continue
        _add(target['range'], row)
        if row['cents']:
            target['payments']['approved'] += row['n']
            bucket = target['series'][sum(s <= day for s in starts) - 1]
            bucket['paid'] += row['n']
            bucket['gross_cents'] += row['cents']
            if row['court'] in target['courts']:
                _add(target['courts'][row['court']], row)
        else:
            target['payments']['review' if unpaid == 'pending' and row['in_review'] else unpaid] += row['n']
    return result | {'group': group, 'start': starts[0].isoformat(), 'end': today.isoformat(), 'uncharged': uncharged,
                     # The provider's answers are checked, not stored: no fee and no
                     # separate refusal reason exists in this database.
                     'fees': None, 'refused': None}


def recording_window(settings: Settings, now: datetime) -> tuple[datetime, datetime]:
    """Most recent scheduled window, up to now."""
    local = now.astimezone(ARENA_ZONE)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    for back in (0, 1):
        day = midnight - timedelta(days=back)
        opening = day + timedelta(minutes=minutes(settings.start_for(day.date())))
        if opening <= local:
            break
    closing = opening + timedelta(minutes=(minutes(settings.end) - minutes(settings.start_for(day.date()))) % 1440)
    return opening, min(local, closing)


def _covered(intervals, start, end) -> int:
    """Seconds of [start, end) inside the union of the intervals."""
    total, cursor = 0.0, start
    for a, b in sorted(intervals):
        a, b = max(a, cursor), min(b, end)
        if b > a:
            total += (b - a).total_seconds()
            cursor = b
    return round(total)


def availability(storage: Path, settings: Settings, now: datetime) -> dict:
    """Recorded time per court from the recorder's own manifests, without ffprobe."""
    start, end = recording_window(settings, now)
    limit = now - timedelta(hours=48)
    oldest = (limit.astimezone(ARENA_ZONE) - timedelta(days=1)).date().isoformat()
    courts = {}
    for court in COURTS:
        intervals = []
        for manifest in (storage / 'recordings' / court).glob('*/*/segments.csv'):
            if manifest.parent.parent.name < oldest or any(p.is_symlink() for p in (manifest, manifest.parent, manifest.parent.parent)):
                continue
            try:
                anchor = session_anchor(manifest.parent)
                rows, _ = read_manifest(manifest)
                intervals += [(anchor + timedelta(seconds=a), anchor + timedelta(seconds=b))
                              for path, a, b in rows if path.is_file()]
            except (OSError, ValueError, csv.Error, OverflowError):
                continue  # already reported as a damaged session
        courts[court] = {'window_seconds': _covered(intervals, start, end), 'recent_seconds': _covered(intervals, limit, now)}
    return {'start': start.isoformat(), 'end': end.isoformat(),
            'expected_seconds': max(0, round((end - start).total_seconds())), 'courts': courts}


class Host:
    """CPU use between two panel refreshes; no background sampling."""

    def __init__(self):
        self.previous = None

    def read(self) -> dict:
        try:
            total, idle, memory, available, _ = host_stats()
        except (OSError, ValueError, KeyError, IndexError):
            return {'cpu_percent': None, 'memory_total_bytes': None, 'memory_available_bytes': None, 'temperature_c': None}
        previous, self.previous = self.previous, (total, idle)
        busy = None
        if previous and total > previous[0]:
            busy = round(max(0, min(100, 100 * (1 - (idle - previous[1]) / (total - previous[0])))), 1)
        return {'cpu_percent': busy, 'memory_total_bytes': memory * 1024,
                'memory_available_bytes': available * 1024, 'temperature_c': cpu_temperature_c()}


def services(storage: Path, now: datetime) -> dict:
    """Last sign of life each service writes by itself. None: never reported."""
    def state(contact, limit):
        age = None if contact is None else (now - contact).total_seconds()
        return {'last_contact_at': contact.astimezone(ARENA_ZONE).isoformat() if contact else None,
                'responding': None if age is None else -5 <= age <= limit}
    recorder = health.last_contact(storage)
    api = media_delivery.last_contact(storage)
    upkeep = maintenance.read_health(storage)
    return {'site': state(datetime.fromtimestamp(api, UTC) if api else None, 20),
            'recorder': state(datetime.fromisoformat(recorder) if recorder else None, health.STALE_SECONDS),
            # A daily cleanup can hold its loop for minutes; it is not a failure.
            'maintenance': state(datetime.fromisoformat(upkeep['updated_at']) if upkeep else None, 900)
                           | {'status': upkeep['status'] if upkeep else None}}


COUNTERS = ('preview_hits', 'preview_misses', 'local_preview_responses', 'r2_preview_responses', 'r2_preview_fallbacks',
            'local_download_responses', 'r2_download_responses', 'r2_download_fallbacks',
            'local_preview_bytes', 'local_download_bytes', 'r2_upload_bytes', 'r2_errors')


def usage(storage: Path, now: datetime) -> dict:
    """Daily counters written by the API, plus this month's share of the free tier."""
    today = now.astimezone(ARENA_ZONE).date()
    days = read_usage(storage)
    series = [{'day': (day := (today - timedelta(days=n)).isoformat()), 'recorded': day in days}
              | {name: days.get(day, {}).get(name, 0) for name in COUNTERS} for n in reversed(range(14))]
    month = {day: values for day, values in days.items() if day[:7] == today.isoformat()[:7] and day <= today.isoformat()}
    peaks = [v['r2_peak_bytes'] for v in month.values() if 'r2_peak_bytes' in v]
    allowance = None
    if peaks:
        allowance = {'estimated': True, 'days_measured': len(peaks), 'days_elapsed': today.day,
                     # Cloudflare averages each day's peak over a 30-day period.
                     'storage_gb_month': round(sum(peaks) / 30 / 1e9, 3),
                     'class_a': sum(v.get('r2_class_a', 0) for v in month.values()),
                     # At least one read per authorized link; ranges add more.
                     'class_b_minimum': sum(v.get('r2_preview_responses', 0) + v.get('r2_download_responses', 0) for v in month.values()),
                     'limits': FREE_TIER}
    return {'series': series, 'month': {name: sum(v.get(name, 0) for v in month.values()) for name in COUNTERS},
            'since': min(days, default=None), 'allowance': allowance}
