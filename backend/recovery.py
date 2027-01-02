"""Open purchases again with the e-mail used to pay. No account and no stored address.

The database keeps only a keyed digest of the address, tied to the order in the same
transaction that starts the payment. The key lives outside the database and its backups.
Codes, sessions and counters exist only in the memory of this single process: a restart
withdraws them all. Nothing here logs an address, a code or a session.
"""
from collections import deque
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import logging
import os
from pathlib import Path
import secrets
from threading import Lock, Thread
import time

from backend.mailer import MailError
from backend.orders import OrderStore, effective_status
from backend.pix_live import valid_email

LOG = logging.getLogger(__name__)
COOKIE = 'rejogada_recuperacao'
CODE_SECONDS = 5 * 60
SESSION_SECONDS = 60 * 60
ATTEMPTS = 5                 # wrong codes before the code dies
RESEND_SECONDS = 60
HOUR = 60 * 60
PER_ADDRESS = 5              # codes per hour to one address
PER_ORIGIN = 20              # codes per hour asked by one connection (the arena's Wi-Fi is one)
# Messages per UTC day. Strangers cannot spend what customers need: an address without an
# available purchase stops receiving earlier, and the answer does not tell which case it is.
PER_DAY = 90
PER_DAY_UNKNOWN = 40
MAX_ENTRIES = 2000
QUEUE = 20
CONTACT_LIMIT = timedelta(days=30)
LATE_PAYMENT = timedelta(days=2)
# What is worth showing. Expired orders look exactly like orders that never existed.
SHOWN = ('paid', 'processing', 'ready', 'failed')
SCHEMA = '''CREATE TABLE IF NOT EXISTS order_contacts (
    order_id TEXT PRIMARY KEY, contact TEXT NOT NULL, created_at TEXT NOT NULL)'''


def forget_contacts(db, now: datetime) -> int:
    """Drop the digest of every order that e-mail can no longer open. Caller serializes writes."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='order_contacts'").fetchone():
        return 0
    rows = db.execute('''SELECT c.order_id, c.created_at, o.status, o.ready_at, o.created_at, o.payment_hold, o.refund_state, o.refund_at
        FROM order_contacts c LEFT JOIN orders o ON o.id=c.order_id''').fetchall()
    gone = []
    for identifier, linked, status, ready_at, created_at, hold, refund, refund_at in rows:
        settled = refund in ('confirmed', 'simulated') and (not refund_at or now - datetime.fromisoformat(refund_at) > timedelta(hours=2))
        expired = status is not None and effective_status(status, ready_at, created_at, now, bool(hold)) == 'expired'
        age = now - datetime.fromisoformat(linked)
        # A payment confirmed late is still delivered: an unpaid order waits for it a little.
        if status is None or settled or age > CONTACT_LIMIT or expired and (ready_at or age > LATE_PAYMENT):
            gone.append((identifier,))
    db.executemany('DELETE FROM order_contacts WHERE order_id=?', gone)
    return len(gone)


def contact_key(storage: Path) -> bytes:
    """Random, private and permanent: without it the stored digests mean nothing."""
    path = storage / 'config' / 'recovery.key'
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Invalid recovery key path')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not path.exists():
        # Written whole before it gets its name; whoever links first wins.
        temporary = path.with_name(f'.recovery-{secrets.token_hex(8)}')
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(secrets.token_bytes(32))
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass
        finally:
            temporary.unlink()
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError('Invalid recovery key')
    return key


class Refused(RuntimeError):
    def __init__(self, status, detail, retry_after=None):
        super().__init__(detail)
        self.status, self.detail, self.retry_after = status, detail, retry_after


class Recovery:
    def __init__(self, storage: Path, mailer=None, clock=time.time):
        self.storage, self.mailer, self.clock = storage, mailer, clock
        self.lock = Lock()
        self._secret = secrets.token_bytes(32)
        self._contact_key = None
        self.codes, self.sessions = {}, {}
        self.asked = {}            # ('address' or 'origin', digest) -> recent times
        self.day, self.sent, self.sent_unknown = None, 0, 0
        self.queue, self.sending = deque(), False

    def _digest(self, *parts) -> str:
        return hmac.new(self._secret, '\0'.join(parts).encode(), hashlib.sha256).hexdigest()

    def contact(self, email) -> str | None:
        email = email.strip() if isinstance(email, str) else ''
        if not valid_email(email):
            return None
        with self.lock:
            if self._contact_key is None:
                self._contact_key = contact_key(self.storage)
        return hmac.new(self._contact_key, b'contact/' + email.lower().encode(), hashlib.sha256).hexdigest()

    def binder(self, email):
        """Ties the address to the order inside the payment's own transaction; None without one."""
        try:
            contact = self.contact(email)
        except (OSError, ValueError) as exc:
            # Losing this convenience must never stop a payment.
            LOG.error('Purchase not tied to an e-mail (%s)', type(exc).__name__)
            return None
        if contact is None:
            return None

        def bind(db, identifier):
            now = datetime.now(UTC)
            db.execute(SCHEMA)
            db.execute('CREATE INDEX IF NOT EXISTS order_contacts_contact_idx ON order_contacts(contact)')
            forget_contacts(db, now)
            # The first payment decides; nothing later moves an order to another address.
            db.execute('INSERT OR IGNORE INTO order_contacts VALUES (?,?,?)', (identifier, contact, now.isoformat()))
        return bind

    def orders(self, store: OrderStore, contact: str) -> list[dict]:
        with store.connection() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='order_contacts'").fetchone():
                return []
            rows = db.execute('''SELECT o.* FROM order_contacts c JOIN orders o ON o.id=c.order_id
                WHERE c.contact=? ORDER BY o.created_at DESC''', (contact,)).fetchall()
        return [order for order in map(store.public, rows) if order['status'] in SHOWN]

    def _prune(self, now):
        for entries in (self.codes, self.sessions):
            for key in [k for k, v in entries.items() if v['until'] <= now]:
                del entries[key]
        for key in [k for k, times in self.asked.items() if times[-1] <= now - HOUR]:
            del self.asked[key]

    def _count(self, key, limit, now):
        times = [t for t in self.asked.get(key, ()) if t > now - HOUR]
        if len(times) >= limit:
            raise Refused(429, 'Muitos pedidos de código. Tente novamente mais tarde.', int(times[0] + HOUR - now) + 1)
        return times

    def request(self, store: OrderStore, email: str, origin: str | None) -> dict:
        contact = self.contact(email)
        if contact is None:
            raise Refused(422, 'Informe um e-mail válido.')
        known = bool(self.orders(store, contact))
        now = self.clock()
        challenge, code = secrets.token_urlsafe(24), f'{secrets.randbelow(10**6):06}'
        with self.lock:
            self._prune(now)
            address_key, origin_key = ('address', contact), ('origin', self._digest('origin', origin or ''))
            mine = self._count(address_key, PER_ADDRESS, now)
            if mine and now - mine[-1] < RESEND_SECONDS:
                raise Refused(429, 'Aguarde um instante para pedir outro código.', int(mine[-1] + RESEND_SECONDS - now) + 1)
            # Without the address given by the tunnel, everybody would share one counter.
            theirs = self._count(origin_key, PER_ORIGIN, now) if origin else None
            day = int(now // 86400)
            if day != self.day:
                self.day, self.sent, self.sent_unknown = day, 0, 0
            if self.sent >= PER_DAY or len(self.queue) >= QUEUE or len(self.codes) >= MAX_ENTRIES:
                LOG.warning('Recovery e-mail limit reached')
                raise Refused(503, 'Não foi possível enviar o código agora. Tente novamente mais tarde.', 60)
            self.asked[address_key] = [*mine, now]
            if theirs is not None:
                self.asked[origin_key] = [*theirs, now]
            entry = self.codes[challenge] = {'contact': contact, 'hash': self._digest(challenge, code), 'tries': 0,
                                             'until': now + CODE_SECONDS, 'failed': False}
            if known or self.sent_unknown < PER_DAY_UNKNOWN:
                self.sent += 1
                self.sent_unknown += not known
                self.queue.append((email.strip(), code, challenge, entry, address_key, now))
                # Sent apart, so that the time of the answer says nothing either.
                if not self.sending:
                    self.sending = True
                    Thread(target=self._deliver, name='recovery-mail', daemon=True).start()
            elif self.sent_unknown == PER_DAY_UNKNOWN:
                self.sent_unknown += 1
                LOG.warning('Recovery e-mails kept for customers until tomorrow')
        return {'challenge': challenge, 'expires_in': CODE_SECONDS, 'retry_after': RESEND_SECONDS}

    def _deliver(self):
        while True:
            with self.lock:
                if not self.queue:
                    self.sending = False
                    return
                to, code, challenge, entry, address_key, asked = self.queue.popleft()
            try:
                self.mailer.send(to, code, CODE_SECONDS // 60, self._digest('key', challenge))
            except Exception as exc:
                LOG.warning('Recovery e-mail not sent (%s)', type(exc).__name__ if not isinstance(exc, MailError) else exc)
                with self.lock:
                    entry['failed'] = True
                    # A failure of ours neither costs a try nor makes the customer wait.
                    if asked in (times := self.asked.get(address_key, [])):
                        times.remove(asked)
                        if not times:
                            del self.asked[address_key]
            del to, code

    def failed(self, challenge: str) -> bool:
        with self.lock:
            entry = self.codes.get(challenge)
            return bool(entry and entry['failed'])

    def verify(self, challenge: str, code: str) -> tuple[str, str]:
        """(session, contact). The code is spent by the first right answer."""
        now = self.clock()
        given = self._digest(challenge, code)
        with self.lock:
            self._prune(now)
            entry = self.codes.get(challenge)
            if entry is None:
                raise Refused(400, 'Código incorreto ou vencido.')
            if not hmac.compare_digest(entry['hash'], given):
                entry['tries'] += 1
                if entry['tries'] >= ATTEMPTS:
                    del self.codes[challenge]
                    raise Refused(429, 'Muitas tentativas. Peça um novo código.')
                raise Refused(400, 'Código incorreto ou vencido.')
            del self.codes[challenge]
            if len(self.sessions) >= MAX_ENTRIES:
                del self.sessions[next(iter(self.sessions))]
            session = secrets.token_urlsafe(32)
            self.sessions[self._digest('session', session)] = {'contact': entry['contact'], 'until': now + SESSION_SECONDS}
            return session, entry['contact']

    def owner(self, session: str | None) -> str | None:
        """The address digest behind a live session."""
        if not session or len(session) > 100:
            return None
        with self.lock:
            entry = self.sessions.get(self._digest('session', session))
            return entry['contact'] if entry and entry['until'] > self.clock() else None

    def close(self, session: str | None):
        if session and len(session) <= 100:
            with self.lock:
                self.sessions.pop(self._digest('session', session), None)
