"""Persistent, local-only checkout records. No payment or fulfillment in v0.1."""
from __future__ import annotations

import hashlib
import fcntl
import hmac
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4


DOWNLOAD_WINDOW = timedelta(hours=2)
# Time to start a payment. Once a charge may exist (payment_hold), only the
# provider's own validity and a verified reconciliation can close the order.
UNPAID_WINDOW = timedelta(minutes=30)
# Pilot admission limits, not provider-side payment limits.
MAX_PENDING_ORDERS = 300
MAX_TEST_PAID_QUEUE = 32
EXPORT_RETRY_DELAYS = (1, 2)


def payment_deadline(created_at: str) -> datetime:
    """Last instant to start paying for an order that has no charge yet."""
    value = datetime.fromisoformat(created_at)
    if value.utcoffset() is None:
        raise ValueError('Invalid order timestamp')
    return value.astimezone(UTC) + UNPAID_WINDOW


def effective_status(status: str, ready_at: str | None, created_at: str, now: datetime, payment_hold: bool = False) -> str:
    if status == 'pending_payment' and not payment_hold and now >= payment_deadline(created_at):
        return 'expired'
    if status == 'ready':
        deadline = download_deadline(ready_at)
        if deadline is not None and now >= deadline:
            return 'expired'
    return status


def expire_pending(db: sqlite3.Connection, now: datetime) -> int:
    """Close abandoned orders without any charge. Caller serializes writes.

    Never touches payment_hold: provider reconciliation alone releases it.
    """
    columns = {row[1] for row in db.execute('PRAGMA table_info(orders)')}
    hold = ' AND payment_hold=0' if 'payment_hold' in columns else ''
    rows = db.execute("SELECT id, created_at FROM orders WHERE status='pending_payment'" + hold).fetchall()
    ids = [(row[0],) for row in rows if now >= payment_deadline(row[1])]
    db.executemany("UPDATE orders SET status='expired' WHERE id=? AND status='pending_payment'" + hold, ids)
    return len(ids)



def download_deadline(ready_at: str | None) -> datetime | None:
    if ready_at is None:
        return None
    value = datetime.fromisoformat(ready_at)
    if value.utcoffset() is None:
        raise ValueError('Invalid ready timestamp')
    return value + DOWNLOAD_WINDOW


class OrderConflict(ValueError):
    """The checkout token has already been used for another selection."""


class OrderCapacity(RuntimeError):
    """Temporary admission limit; an existing checkout remains retryable."""


class OrderStore:
    def __init__(self, path: Path):
        self.path = path
        if path.name == 'orders.sqlite3' and path.parent.name == 'database':
            from recorder.backup import candidates, RESTORE_MARKER
            if (path.parent.parent/RESTORE_MARKER).exists():
                raise ValueError('Interrupted database restore. Complete recovery before starting.')
            if not path.exists() and candidates(path.parent.parent):
                raise ValueError('Database missing but backups exist. Stop services and restore a verified backup before starting.')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.with_suffix('.init.lock').open('a') as guard, self.connection(create=True) as db:
            fcntl.flock(guard, fcntl.LOCK_EX)
            if db.execute('PRAGMA journal_mode').fetchone()[0].lower() != 'wal':
                db.execute('PRAGMA journal_mode=WAL')
            db.execute('''CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                token_hash TEXT NOT NULL UNIQUE,
                selection TEXT NOT NULL,
                duration_seconds REAL NOT NULL CHECK(duration_seconds > 0),
                price_cents INTEGER NOT NULL CHECK(price_cents > 0),
                currency TEXT NOT NULL CHECK(currency = 'BRL'),
                status TEXT NOT NULL CHECK(status IN (
                    'pending_payment', 'paid', 'processing', 'ready', 'failed', 'expired'
                )),
                created_at TEXT NOT NULL,
                ready_at TEXT,
                payment_hold INTEGER NOT NULL DEFAULT 0 CHECK(payment_hold IN (0,1))
            )''')
            db.execute('CREATE INDEX IF NOT EXISTS orders_status_idx ON orders(status)')
            if 'ready_at' not in {row['name'] for row in db.execute('PRAGMA table_info(orders)')}:
                db.execute('BEGIN IMMEDIATE')
                db.execute('ALTER TABLE orders ADD COLUMN ready_at TEXT')
                # Legacy completed orders lack a publication timestamp. Give them one
                # migration window rather than immediately invalidating paid purchases.
                db.execute("UPDATE orders SET ready_at=? WHERE status='ready'", (datetime.now(UTC).isoformat(),))

            if 'payment_hold' not in {row['name'] for row in db.execute('PRAGMA table_info(orders)')}:
                db.execute('ALTER TABLE orders ADD COLUMN payment_hold INTEGER NOT NULL DEFAULT 0 CHECK(payment_hold IN (0,1))')

            columns = {row['name'] for row in db.execute('PRAGMA table_info(orders)')}
            if 'export_failures' not in columns:
                db.execute('ALTER TABLE orders ADD COLUMN export_failures INTEGER NOT NULL DEFAULT 0')
            if 'export_retry_at' not in columns:
                db.execute('ALTER TABLE orders ADD COLUMN export_retry_at TEXT')
            for name, definition in (
                ('payment_source', "TEXT NOT NULL DEFAULT 'unknown'"),
                ('refund_state', "TEXT NOT NULL DEFAULT 'none'"),
                ('refund_checked_at', 'TEXT'),
                ('refund_at', 'TEXT'),
                ('admin_retries', 'INTEGER NOT NULL DEFAULT 0'),
            ):
                if name not in columns:
                    db.execute(f'ALTER TABLE orders ADD COLUMN {name} {definition}')
            db.execute('''CREATE TABLE IF NOT EXISTS order_events (
                id INTEGER PRIMARY KEY, order_id TEXT NOT NULL, event TEXT NOT NULL,
                created_at TEXT NOT NULL)''')
            db.execute('CREATE INDEX IF NOT EXISTS order_events_order_idx ON order_events(order_id,id)')
            # What the payment provider last answered, for the panel. Written by the API;
            # the panel only fills requested_at. Older versions ignore both tables.
            db.execute('''CREATE TABLE IF NOT EXISTS payment_checks (
                order_id TEXT PRIMARY KEY, outcome TEXT, detail TEXT, checked_at TEXT,
                rejected INTEGER, searches INTEGER NOT NULL DEFAULT 0, alert TEXT, alert_at TEXT,
                requested_at TEXT, answer TEXT, answered_at TEXT)''')
            db.execute('''CREATE TABLE IF NOT EXISTS provider_health (
                id INTEGER PRIMARY KEY CHECK(id=1), kind TEXT NOT NULL, since TEXT NOT NULL, last_at TEXT NOT NULL)''')
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pix_sandbox'").fetchone():
                db.execute("UPDATE orders SET payment_source='pix_sandbox' WHERE payment_source='unknown' AND id IN (SELECT order_id FROM pix_sandbox WHERE state='approved')")


    @contextmanager
    def connection(self, *, create=False):
        # Only the explicit initialization path may create a database. Runtime
        # connections must fail closed if the file was lost/unmounted.
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('Invalid database path')
        if self.path.name == 'orders.sqlite3' and self.path.parent.name == 'database':
            from recorder.backup import RESTORE_MARKER
            if (self.path.parent.parent / RESTORE_MARKER).exists():
                raise ValueError('Interrupted database restore. Complete recovery before starting.')
        mode = 'rwc' if create else 'rw'
        db = sqlite3.connect(self.path.absolute().as_uri() + '?mode=' + mode, uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def digest(token: UUID) -> str:
        return hashlib.sha256(token.bytes).hexdigest()

    @staticmethod
    def canonical(selection: dict) -> str:
        return json.dumps(selection, sort_keys=True, separators=(',', ':'))

    @staticmethod
    def public(row: sqlite3.Row, *, now: datetime | None = None) -> dict:
        deadline = download_deadline(row['ready_at'])
        status = effective_status(row['status'], row['ready_at'], row['created_at'], now or datetime.now(UTC), bool(row['payment_hold']))
        return {
            'id': row['id'], **json.loads(row['selection']),
            'duration_seconds': row['duration_seconds'], 'price_cents': row['price_cents'],
            'currency': row['currency'], 'status': status,
            'created_at': row['created_at'],
            'payment_expires_at': payment_deadline(row['created_at']).isoformat(),
            'download_expires_at': deadline.isoformat() if deadline else None,
            'payment_source': row['payment_source'],
            'refund_state': row['refund_state'],
            'refund_at': row['refund_at'],
        }

    def existing(self, token: UUID, selection: dict) -> dict | None:
        with self.connection() as db:
            row = db.execute('SELECT * FROM orders WHERE token_hash = ?', (self.digest(token),)).fetchone()
        if row is None:
            return None
        if row['selection'] != self.canonical(selection):
            raise OrderConflict('Checkout token already used for another selection.')
        return self.public(row)

    def create(self, token: UUID, selection: dict, quote: dict) -> dict:
        digest = self.digest(token)
        payload = self.canonical(selection)
        with self.connection() as db:
            # Serialize competing checkout writes and reuse an existing order on retries.
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM orders WHERE token_hash = ?', (digest,)).fetchone()
            if row is not None:
                if row['selection'] != payload:
                    raise OrderConflict('Checkout token already used for another selection.')
                return self.public(row)
            pending = db.execute("SELECT COUNT(*) FROM orders WHERE status='pending_payment'").fetchone()[0]
            if pending >= MAX_PENDING_ORDERS:
                # Reclaim expired pilot checkouts before rejecting new ones.
                pending -= expire_pending(db, datetime.now(UTC))
                if pending >= MAX_PENDING_ORDERS:
                    raise OrderCapacity('Too many pending orders. Please retry later.')
            identifier = str(uuid4())
            db.execute('''INSERT INTO orders
                (id, token_hash, selection, duration_seconds, price_cents, currency, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending_payment', ?)''', (
                identifier, digest, payload, quote['duration_seconds'], quote['price_cents'],
                quote['currency'], datetime.now(UTC).isoformat(),
            ))
            return self.public(db.execute('SELECT * FROM orders WHERE id = ?', (identifier,)).fetchone())

    def known(self, token: UUID) -> bool:
        with self.connection() as db:
            return db.execute('SELECT 1 FROM orders WHERE token_hash=?', (self.digest(token),)).fetchone() is not None

    def unpaid(self, identifiers, now: datetime | None = None) -> set[str]:
        """Which of these orders still occupy an unpaid admission slot."""
        now = now or datetime.now(UTC)
        identifiers = tuple(identifiers)
        if not identifiers:
            return set()
        with self.connection() as db:
            rows = db.execute("SELECT id,status,ready_at,created_at,payment_hold FROM orders WHERE id IN ("
                              + ','.join('?' for _ in identifiers) + ")", identifiers).fetchall()
        return {r['id'] for r in rows if effective_status(r['status'], r['ready_at'], r['created_at'], now, bool(r['payment_hold'])) == 'pending_payment'}

    def get(self, identifier: UUID, token: UUID) -> dict | None:
        with self.connection() as db:
            row = db.execute('SELECT * FROM orders WHERE id = ?', (str(identifier),)).fetchone()
        if row is None or not hmac.compare_digest(row['token_hash'], self.digest(token)):
            return None
        return self.public(row)

    def recover(self, token: UUID) -> dict | None:
        """Recover by the existing high-entropy checkout secret, never by public ID."""
        with self.connection() as db:
            row = db.execute('SELECT * FROM orders WHERE token_hash = ?', (self.digest(token),)).fetchone()
        return self.public(row) if row is not None else None

    def mark_test_paid(self, identifier: UUID, token: UUID, bind=None) -> dict | None:
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM orders WHERE id = ?', (str(identifier),)).fetchone()
            if row is None or not hmac.compare_digest(row['token_hash'], self.digest(token)):
                return None
            if row['status'] == 'pending_payment' and not row['payment_hold']:
                status = effective_status(row['status'], row['ready_at'], row['created_at'], datetime.now(UTC))
                if status == 'pending_payment':
                    queued = db.execute("SELECT COUNT(*) FROM orders WHERE status IN ('paid','processing')").fetchone()[0]
                    if queued >= MAX_TEST_PAID_QUEUE:
                        raise OrderCapacity('Test fulfillment queue full. Please retry later.')
                db.execute('UPDATE orders SET status=?, payment_source=? WHERE id=?', ('paid' if status == 'pending_payment' else 'expired', 'simulated' if status == 'pending_payment' else 'unknown', str(identifier)))
                if bind is not None and status == 'pending_payment':
                    bind(db, str(identifier))
            return self.public(db.execute('SELECT * FROM orders WHERE id=?', (str(identifier),)).fetchone())

    def recover_interrupted(self):
        with self.connection() as db:
            db.execute("UPDATE orders SET status='paid' WHERE status='processing'")

    def claim(self, *, exclude=()) -> dict | None:
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            excluded = tuple(exclude)
            clause = ' AND id NOT IN (' + ','.join('?' for _ in excluded) + ')' if excluded else ''
            row = db.execute("SELECT * FROM orders WHERE status='paid' AND (export_retry_at IS NULL OR export_retry_at<=?)" + clause + " ORDER BY created_at, id LIMIT 1", (datetime.now(UTC).isoformat(), *excluded)).fetchone()
            if row is None:
                return None
            db.execute("UPDATE orders SET status='processing' WHERE id=?", (row['id'],))
            return self.public(row) | {'status': 'processing'}

    def retry_export(self, identifier: str):
        """Persist failed attempts; release the worker and storage lock between retries."""
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT export_failures FROM orders WHERE id=? AND status='processing'", (identifier,)).fetchone()
            if row is None:
                return
            failures = row['export_failures'] + 1
            retry = failures <= len(EXPORT_RETRY_DELAYS)
            deadline = (datetime.now(UTC) + timedelta(seconds=EXPORT_RETRY_DELAYS[failures-1])).isoformat() if retry else None
            db.execute("UPDATE orders SET status=?, export_failures=?, export_retry_at=?, ready_at=NULL WHERE id=? AND status='processing'",
                       ('paid' if retry else 'failed', failures, deadline, identifier))
            if not retry:
                self._terminal_failure(db, identifier)

    def finish(self, identifier: str, success: bool):
        with self.connection() as db:
            changed = db.execute("UPDATE orders SET status=?, ready_at=?, export_retry_at=NULL WHERE id=? AND status='processing'",
                       ('ready' if success else 'failed', datetime.now(UTC).isoformat() if success else None, identifier)).rowcount
            if changed and not success:
                self._terminal_failure(db, identifier)

    @staticmethod
    def event(db, identifier: str, event: str):
        db.execute('INSERT INTO order_events(order_id,event,created_at) VALUES (?,?,?)',
                   (identifier, event, datetime.now(UTC).isoformat()))

    def _terminal_failure(self, db, identifier: str):
        row = db.execute('SELECT payment_source,refund_state FROM orders WHERE id=?', (identifier,)).fetchone()
        if row['refund_state'] != 'none':
            return
        state = {'simulated':'simulated', 'pix_sandbox':'queued', 'pix_live':'queued'}.get(row['payment_source'], 'review')
        db.execute('UPDATE orders SET refund_state=?,refund_at=? WHERE id=?',
                   (state, datetime.now(UTC).isoformat() if state == 'simulated' else None, identifier))
        self.event(db, identifier, 'refund_' + state)

    def admin_requeue(self, identifier: UUID) -> dict | None:
        """One extra recovery for legacy failed orders; never race a refund."""
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM orders WHERE id=?', (str(identifier),)).fetchone()
            if row is None:
                return None
            if not self.can_admin_requeue(row):
                raise OrderConflict('Pedido não pode ser reprocessado neste estado.')
            if db.execute("SELECT COUNT(*) FROM orders WHERE status IN ('paid','processing')").fetchone()[0] >= MAX_TEST_PAID_QUEUE:
                raise OrderCapacity('Fila de exportação cheia. Tente novamente.')
            db.execute("UPDATE orders SET status='paid', export_failures=0, export_retry_at=NULL, refund_state='none', admin_retries=admin_retries+1 WHERE id=?", (str(identifier),))
            self.event(db, str(identifier), 'admin_requeue')
            return self.public(db.execute('SELECT * FROM orders WHERE id=?', (str(identifier),)).fetchone())

    @staticmethod
    def can_admin_requeue(row):
        return (row['status'] == 'failed' and not row['payment_hold'] and row['payment_source'] == 'unknown'
                and row['refund_state'] in ('none', 'review') and row['admin_retries'] == 0)

    def ready(self, identifier: UUID) -> dict | None:
        with self.connection() as db:
            row = db.execute("SELECT * FROM orders WHERE id=? AND status='ready'", (str(identifier),)).fetchone()
        order = self.public(row) if row is not None else None
        return order if order and order['status'] == 'ready' and order['download_expires_at'] else None
