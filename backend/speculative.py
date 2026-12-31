"""Optional private pre-rendering. Payment state is never changed here."""
from datetime import UTC, datetime, timedelta
import os
import shutil
from uuid import UUID

from backend.public_security import private_file

TTL = timedelta(minutes=15)
MAX_SECONDS = 120
MAX_RECENT = 8  # global rolling budget; no account/session exists in this pilot


class Speculative:
    def __init__(self, store, *, enabled=True):
        self.store = store
        self.enabled = enabled
        self.max_recent = int(os.getenv('ARENA_SPECULATIVE_MAX_RECENT', str(MAX_RECENT)))
        if not 1 <= self.max_recent <= 32:
            raise ValueError('ARENA_SPECULATIVE_MAX_RECENT must be between 1 and 32')
        with store.connection() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS speculative (
                order_id TEXT PRIMARY KEY, requested_at TEXT NOT NULL,
                expires_at TEXT NOT NULL, state TEXT NOT NULL)''')

    def schedule(self, order, now=None):
        now = now or datetime.now(UTC)
        if (not self.enabled or order['status'] != 'pending_payment' or order['mode'] != 'replay'
                or order['delivery'] != 'combined' or not 0 < order['duration_seconds'] <= MAX_SECONDS):
            return False
        # An unpaid order already reads as expired here; a started Pix has its
        # own validity, always longer than this window.
        expiry = now + TTL
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT COUNT(*) FROM speculative WHERE requested_at>?', ((now-TTL).isoformat(),)).fetchone()[0] >= self.max_recent:
                return False
            # Bound total speculative work as well as the number of requests.
            recent_seconds = db.execute("SELECT COALESCE(SUM(o.duration_seconds),0) FROM speculative s JOIN orders o ON o.id=s.order_id WHERE s.requested_at>?", ((now-TTL).isoformat(),)).fetchone()[0]
            if recent_seconds + order['duration_seconds'] > 960:
                return False
            return bool(db.execute('''INSERT OR IGNORE INTO speculative
                SELECT id, ?, ?, 'queued' FROM orders WHERE id=? AND status='pending_payment' ''',
                (now.isoformat(), expiry.isoformat(), order['id'])).rowcount)

    def claim(self, now=None, *, exclude=()):
        if not self.enabled:
            return None
        now = now or datetime.now(UTC)
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM orders WHERE status IN ('paid','processing') LIMIT 1").fetchone():
                return None
            excluded = tuple(exclude)
            clause = ' AND o.id NOT IN (' + ','.join('?' for _ in excluded) + ')' if excluded else ''
            row = db.execute('''SELECT o.* FROM speculative s JOIN orders o ON o.id=s.order_id
                WHERE s.state='queued' AND s.expires_at>? AND o.status='pending_payment' '''+clause+'''
                ORDER BY s.requested_at LIMIT 1''', (now.isoformat(), *excluded)).fetchone()
            if row is None:
                return None
            db.execute("UPDATE speculative SET state='attempted' WHERE order_id=?", (row['id'],))
            return self.store.public(row, now=now)

    def defer_busy(self, identifier):
        # No encoding slot was available; this is not an encoding failure.
        with self.store.connection() as db:
            db.execute("UPDATE speculative SET state='queued' WHERE order_id=? AND state='attempted' AND order_id IN (SELECT id FROM orders WHERE status='pending_payment')", (identifier,))

    def unpaid(self, identifier):
        with self.store.connection() as db:
            return db.execute("SELECT 1 FROM orders WHERE id=? AND status='pending_payment'", (identifier,)).fetchone() is not None

    def done(self, identifier):
        with self.store.connection() as db:
            db.execute("UPDATE speculative SET state='done' WHERE order_id=? AND state='attempted'", (identifier,))

    def reusable(self, storage, order, names):
        with self.store.connection() as db:
            row = db.execute("SELECT state FROM speculative WHERE order_id=?", (order['id'],)).fetchone()
        if not row or row[0] != 'done':
            return False
        target = storage / 'exports' / 'orders' / str(UUID(order['id']))
        return all(private_file(storage, target/name) and (target/name).stat().st_size > 0 for name in names)

    def forget(self, identifier):
        with self.store.connection() as db:
            db.execute("UPDATE speculative SET state='consumed' WHERE order_id=?", (identifier,))

    def cleanup(self, storage, now=None, *, exclude=()):
        now = now or datetime.now(UTC)
        with self.store.connection() as db:
            rows = db.execute('''SELECT s.order_id FROM speculative s JOIN orders o ON o.id=s.order_id
                WHERE s.state IN ('queued','attempted','done') AND (o.status IN ('expired','failed')
                  OR (o.status='pending_payment' AND s.expires_at<=?))''', (now.isoformat(),)).fetchall()
        for row in rows:
            identifier = str(UUID(row[0]))
            if identifier in exclude:
                continue
            target = storage/'exports'/'orders'/identifier
            if any(p.is_symlink() for p in (storage/'exports', target.parent, target)):
                continue
            if target.is_dir():
                shutil.rmtree(target)
            self.forget(identifier)
        # Keep the idempotency marker while a payment is still possible.
        with self.store.connection() as db:
            db.execute("DELETE FROM speculative WHERE state='consumed' AND requested_at<=? AND order_id IN (SELECT id FROM orders WHERE status IN ('ready','expired','failed'))", ((now-TTL).isoformat(),))
