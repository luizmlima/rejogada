"""Read-only, local administration. No production authentication yet."""
from __future__ import annotations

import csv
import json
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path


from backend import support
from backend.orders import OrderStore, effective_status
from backend.media_delivery import read_metrics
from backend.pix_sandbox import ALERTS
from recorder.catalog import damaged_sessions
from recorder.continuous import ARENA_ZONE, COURTS
from recorder.settings import load_settings
from recorder.health import read_health
from recorder.backup import backup_status

ASSETS = Path(__file__).resolve().parent / 'admin_ui'
STATUSES = ('pending_payment', 'paid', 'processing', 'ready', 'failed', 'expired')
SECURITY = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
            'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY',
            'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"}


def last_segment(root: Path, court: str) -> datetime | None:
    """Last finalized segment by filesystem mtime; not a camera heartbeat."""
    latest = None
    for manifest in (root / 'recordings' / court).glob('*/*/segments.csv'):
        if manifest.is_symlink() or manifest.parent.is_symlink() or manifest.parent.parent.is_symlink():
            continue
        try:
            with manifest.open(newline='', encoding='utf-8') as handle:
                rows = list(csv.reader(handle))
            for row in reversed(rows):
                if len(row) != 3 or not re.fullmatch(r'[0-9]+\.ts', row[0]):
                    continue
                path = manifest.parent / row[0]
                if path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat()
                if stat.st_size <= 0:
                    continue
                value = datetime.fromtimestamp(stat.st_mtime, UTC)
                latest = value if latest is None else max(latest, value)
                break
        except (OSError, ValueError, csv.Error):
            # A manifest can be finalized while the recorder is writing another.
            continue
    return latest


def register_order_status(db, now: datetime) -> None:
    """Derive expiry without rewriting payment history or running cleanup."""
    db.create_function('effective_status', 3, lambda status, ready_at, created_at:
                       effective_status(status, ready_at, created_at, now), deterministic=True)


# An expired export still represents a simulated payment. Legacy expired orders
# without a publication timestamp cannot be assumed to have been paid.
PAID_CENTS_SQL = "CASE WHEN status IN ('paid','processing','ready','failed') OR (status='expired' AND ready_at IS NOT NULL) THEN price_cents ELSE 0 END"


# Automatic retries and provider confirmation normally finish well before this.
ATTENTION_AFTER = timedelta(minutes=35)
ATTENTION_LIMIT = 50


def has_table(db, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def attention(db, now: datetime) -> dict:
    """Money that is not settled yet, oldest first. Never changes any order."""
    items = []
    for row in db.execute("""SELECT o.id,o.selection,o.price_cents,o.payment_source,o.refund_state,
                COALESCE((SELECT MIN(e.created_at) FROM order_events e WHERE e.order_id=o.id AND e.event LIKE 'refund_%'), o.created_at) AS since
            FROM orders o WHERE o.status='failed' AND o.refund_state NOT IN ('confirmed','simulated')"""):
        overdue = datetime.fromisoformat(row['since']) <= now - ATTENTION_AFTER
        items.append({'id': row['id'], 'kind': 'refund', 'court': json.loads(row['selection'])['court'],
                      'price_cents': row['price_cents'], 'payment_source': row['payment_source'],
                      'state': row['refund_state'], 'since': row['since'],
                      # Queued and submitted are automatic; anything else waits for a person.
                      'action_required': overdue or row['refund_state'] not in ('queued', 'submitted')})
    for table in ('pix_live', 'pix_sandbox'):
        if not has_table(db, table):
            continue
        for row in db.execute(f"""SELECT o.id,o.selection,o.price_cents,p.provider_id,p.started_at AS since,c.outcome,c.checked_at
                FROM orders o JOIN {table} p ON p.order_id=o.id LEFT JOIN payment_checks c ON c.order_id=o.id
                WHERE o.status='pending_payment' AND o.payment_hold=1 AND (p.state='review' OR p.started_at<=?)""",
                ((now - ATTENTION_AFTER).isoformat(),)):
            items.append({'id': row['id'], 'kind': 'payment', 'court': json.loads(row['selection'])['court'],
                          'price_cents': row['price_cents'], 'payment_source': table,
                          'state': 'unverified' if row['provider_id'] else 'unbound', 'since': row['since'],
                          'outcome': row['outcome'], 'checked_at': row['checked_at'],
                          'action_required': row['outcome'] in ALERTS or datetime.fromisoformat(row['since']) <= now - ATTENTION_AFTER})
    items += payment_alerts(db, now, {item['id'] for item in items})
    items.sort(key=lambda item: (not item['action_required'], item['since'], item['id']))
    return {'total': len(items), 'action_required': sum(i['action_required'] for i in items), 'items': items[:ATTENTION_LIMIT]}


# Alerts on already delivered orders leave the first screen after this; the order keeps them.
ALERT_WINDOW = timedelta(days=30)
CHECK_INTERVAL = timedelta(seconds=30)
# Without an answer after this, the API was not running; another request is accepted.
CHECK_TIMEOUT = timedelta(minutes=2)
CHECKS_PER_MINUTE = 10


def payment_alerts(db, now: datetime, listed: set[str]) -> list[dict]:
    """Disputes, partial refunds and money without a matching order state."""
    rows = db.execute("""SELECT o.id,o.selection,o.price_cents,o.payment_source,c.alert,c.alert_at FROM payment_checks c
        JOIN orders o ON o.id=c.order_id WHERE c.alert IS NOT NULL AND c.alert_at>?""", ((now - ALERT_WINDOW).isoformat(),))
    return [{'id': r['id'], 'kind': 'alert', 'court': json.loads(r['selection'])['court'], 'price_cents': r['price_cents'],
             'payment_source': r['payment_source'] if r['payment_source'] != 'unknown' else 'pix_live',
             'state': r['alert'], 'since': r['alert_at'], 'action_required': True} for r in rows if r['id'] not in listed]


def provider_alert(db) -> dict | None:
    row = db.execute('SELECT kind,since,last_at FROM provider_health').fetchone()
    return dict(row) if row else None


def payment_label(row) -> str | None:
    """One word for the badge. `row` joins the order, its Pix record and the last answer."""
    if row['refund_state'] in ('confirmed', 'simulated'):
        return 'refunded'
    if row['alert']:
        return row['alert']
    if row['status'] == 'failed':
        return 'refunding' if row['refund_state'] in ('queued', 'submitted') else 'reconcile'
    if row['pix_state'] is None:
        return None
    if row['status'] == 'expired' and not row['ready_at']:
        return row['outcome'] if row['outcome'] in ('refused', 'refunded', 'not_created') else 'closed'
    if row['status'] == 'pending_payment' and row['pix_state'] != 'pending':
        return 'analysis' if row['outcome'] == 'analysis' else 'reconcile'
    return None


def payment_rows(db, identifiers) -> dict:
    """Order, charge and last provider answer of each order, by id."""
    if not identifiers:
        return {}
    charges = ' UNION ALL '.join(f"SELECT order_id,state,provider_id,'{t}' AS ledger FROM {t}" for t in ('pix_live', 'pix_sandbox') if has_table(db, t))
    charges = charges or 'SELECT NULL AS order_id,NULL AS state,NULL AS provider_id,NULL AS ledger'
    rows = db.execute(f"""SELECT o.id,o.status,o.ready_at,o.payment_hold,o.payment_source,o.refund_state,p.state AS pix_state,p.provider_id,p.ledger,
            c.outcome,c.detail,c.checked_at,c.alert,c.requested_at,c.answer,c.answered_at
        FROM orders o LEFT JOIN ({charges}) p ON p.order_id=o.id LEFT JOIN payment_checks c ON c.order_id=o.id
        WHERE o.id IN ({','.join('?' for _ in identifiers)})""", tuple(identifiers)).fetchall()
    return {row['id']: row for row in rows}


def can_check(row) -> bool:
    """Only real charges that still need reconciliation; the API does the consulting."""
    return row['ledger'] == 'pix_live' and bool(
        row['alert'] or (row['status'] == 'pending_payment' and row['payment_hold'])
        or (row['status'] == 'failed' and row['payment_source'] == 'pix_live' and row['refund_state'] in ('queued', 'submitted', 'review')))


def waiting_answer(row, now: datetime) -> bool:
    return bool(row['requested_at'] and (row['answered_at'] is None or row['answered_at'] < row['requested_at'])
                and datetime.fromisoformat(row['requested_at']) > now - CHECK_TIMEOUT)


def payment_view(row, now: datetime) -> dict:
    # The payment's own reason, already restricted to a plain word by the API.
    reason = (row['detail'] or '').split('/')[-1]
    answered = row['answered_at'] and row['requested_at'] and row['answered_at'] >= row['requested_at']
    return {'label': payment_label(row), 'outcome': row['outcome'], 'reason': reason or None, 'checked_at': row['checked_at'],
            'can_check': can_check(row), 'waiting': waiting_answer(row, now), 'requested_at': row['requested_at'],
            'answer': row['answer'] if answered else None, 'answered_at': row['answered_at'] if answered else None}


def snapshot(storage: Path, store: OrderStore, limit: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    local = now.astimezone(ARENA_ZONE)
    disk = shutil.disk_usage(storage)
    settings = load_settings(storage)
    with store.connection() as db:
        db.execute('BEGIN')
        counts = {status: 0 for status in STATUSES}
        register_order_status(db, now)
        paid_cents = 0
        live_cents = 0
        for row in db.execute(f"SELECT CASE WHEN payment_hold=1 THEN status ELSE effective_status(status, ready_at, created_at) END AS effective, COUNT(*) AS n, SUM(CASE WHEN payment_source!='pix_live' THEN {PAID_CENTS_SQL} ELSE 0 END) AS cents, SUM(CASE WHEN payment_source='pix_live' THEN {PAID_CENTS_SQL} ELSE 0 END) AS live FROM orders GROUP BY effective"):
            counts[row['effective']] = row['n']
            paid_cents += row['cents']
            live_cents += row['live']
        refunds = db.execute("SELECT COALESCE(SUM(CASE WHEN payment_source!='pix_live' AND refund_state IN ('confirmed','simulated') THEN price_cents ELSE 0 END),0) AS cents, COALESCE(SUM(CASE WHEN payment_source='pix_live' AND refund_state='confirmed' THEN price_cents ELSE 0 END),0) AS live, COALESCE(SUM(CASE WHEN status='failed' AND refund_state NOT IN ('confirmed','simulated') THEN 1 ELSE 0 END),0) AS pending FROM orders").fetchone()
        rows = db.execute('SELECT id, selection, duration_seconds, price_cents, CASE WHEN payment_hold=1 THEN status ELSE effective_status(status, ready_at, created_at) END AS status, created_at '
                          'FROM orders ORDER BY created_at DESC, id DESC LIMIT ?', (limit,)).fetchall()
        unsettled = attention(db, now)
        provider = provider_alert(db)
        requests = support.waiting(db)
        # Created only when the API runs with production Pix credentials.
        live_ledger = has_table(db, 'pix_live')
        orders = []
        for row in rows:
            selection = json.loads(row['selection'])
            orders.append({'id': row['id'], 'court': selection['court'], 'mode': selection['mode'],
                           'delivery': selection['delivery'], 'duration_seconds': row['duration_seconds'],
                           'price_cents': row['price_cents'], 'status': row['status'], 'created_at': row['created_at']})
    cameras = []
    states = read_health(storage, now)
    for court in COURTS:
        last = last_segment(storage, court)
        age = (now - last).total_seconds() if last else None
        cameras.append({'court': court, 'last_segment_at': last.astimezone(ARENA_ZONE).isoformat() if last else None,
                        'status': states[court],
                        'damaged_sessions': damaged_sessions(storage / 'recordings', court),
                        'recent_segment': age is not None and 0 <= age <= 120})
    marker = storage / '.maintenance-last-success'
    last_maintenance = None
    if not marker.is_symlink():
        try:
            last_maintenance = datetime.strptime(marker.read_text().strip(), '%Y-%m-%d').date().isoformat()
        except (OSError, ValueError):
            pass
    return {'as_of': local.isoformat(), 'orders': orders, 'counts': counts,
            'simulated_paid_cents': paid_cents, 'live_paid_cents': live_cents,
            'refunds': {'test_refunded_cents': refunds['cents'], 'live_refunded_cents': refunds['live'], 'pending_review': refunds['pending']},
            'attention': unsettled, 'support': requests, 'payment_provider': provider, 'payment_environment': 'production' if live_ledger else 'test',
            'media': read_metrics(storage, now.timestamp()),
            'disk': {'total_bytes': disk.total, 'used_bytes': disk.used, 'free_bytes': disk.free},
            'cameras': cameras, 'last_maintenance': last_maintenance, 'backup': backup_status(storage),
            'defaults': settings.payload() | {'within_recording_window': settings.includes(now), 'today_start': settings.start_for(now.astimezone(ARENA_ZONE).date())}}


