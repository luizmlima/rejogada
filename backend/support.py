"""Customer service inside the site: questions, complaints and cancellation requests.

The answer is read on the site with the protocol, so no address has to be asked or kept.
Nothing here cancels or refunds by itself: a person answers in the private panel.
"""
from datetime import UTC, datetime, timedelta
from threading import Lock
import re
import secrets
import time

KINDS = ('cancelamento', 'reclamacao', 'duvida', 'privacidade')
MAX_MESSAGE, MAX_ANSWER = 1500, 3000
PER_ORIGIN_HOUR, PER_ORDER, PER_DAY = 5, 5, 200
PAGE = 20
ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'  # nothing that reads as another character
PROTOCOL = re.compile(rf'[{ALPHABET}]{{12}}')
SCHEMA = '''CREATE TABLE IF NOT EXISTS support_requests (
    id INTEGER PRIMARY KEY, protocol TEXT NOT NULL UNIQUE, request_key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL, order_id TEXT, message TEXT NOT NULL, created_at TEXT NOT NULL,
    answer TEXT, answered_at TEXT)'''


class Refused(ValueError):
    pass


def normal(protocol: str) -> str:
    return re.sub(r'[\s-]', '', protocol).upper()


def public(row) -> dict:
    code = row['protocol']
    return {'protocol': f'{code[:4]}-{code[4:8]}-{code[8:]}'} | {k: row[k] for k in ('kind', 'order_id', 'message', 'created_at', 'answer', 'answered_at')}


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='support_requests'").fetchone() is not None


class Desk:
    """Public side. The limits only stop floods; a real purchase always has its own room."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.lock, self.asked = clock, Lock(), {}

    def _admit(self, origin):
        now = self.clock()
        with self.lock:
            self.asked = {k: kept for k, v in self.asked.items() if (kept := [t for t in v if t > now - 3600])}
            times = self.asked.setdefault(origin, [])
            if len(times) >= PER_ORIGIN_HOUR:
                raise Refused('Muitas solicitações seguidas. Tente novamente mais tarde.')
            times.append(now)

    def open(self, db, key: str, kind: str, message: str, order_id: str | None, origin: str) -> dict:
        """`order_id` only after its owner was checked. Repeating a key never opens another."""
        message = message.strip()
        if kind not in KINDS or not message or len(message) > MAX_MESSAGE:
            raise ValueError('Invalid request')
        db.execute('BEGIN IMMEDIATE')
        db.execute(SCHEMA)
        row = db.execute('SELECT * FROM support_requests WHERE request_key=?', (key,)).fetchone()
        if row:
            return public(row)
        now = datetime.now(UTC)
        if order_id:
            if db.execute('SELECT COUNT(*) FROM support_requests WHERE order_id=?', (order_id,)).fetchone()[0] >= PER_ORDER:
                raise Refused('Este pedido já tem várias solicitações. Aguarde a resposta.')
        else:
            self._admit(origin)
            if db.execute('SELECT COUNT(*) FROM support_requests WHERE order_id IS NULL AND created_at>?',
                          ((now - timedelta(days=1)).isoformat(),)).fetchone()[0] >= PER_DAY:
                raise Refused('Muitas solicitações hoje. Tente novamente mais tarde.')
        protocol = ''.join(secrets.choice(ALPHABET) for _ in range(12))
        db.execute('INSERT INTO support_requests(protocol,request_key,kind,order_id,message,created_at) VALUES (?,?,?,?,?,?)',
                   (protocol, key, kind, order_id, message, now.isoformat()))
        return public(db.execute('SELECT * FROM support_requests WHERE protocol=?', (protocol,)).fetchone())


def find(db, protocol: str) -> dict | None:
    code = normal(protocol)
    if not PROTOCOL.fullmatch(code) or not exists(db):
        return None
    row = db.execute('SELECT * FROM support_requests WHERE protocol=?', (code,)).fetchone()
    return public(row) if row else None


def waiting(db) -> dict:
    """For the panel's attention list."""
    if not exists(db):
        return {'open': 0, 'oldest_at': None}
    row = db.execute('SELECT COUNT(*) AS n, MIN(created_at) AS oldest FROM support_requests WHERE answered_at IS NULL').fetchone()
    return {'open': row['n'], 'oldest_at': row['oldest']}


def page(db, number: int) -> dict:
    if not exists(db):
        return {'items': [], 'total': 0, 'pages': 1}
    total = db.execute('SELECT COUNT(*) FROM support_requests').fetchone()[0]
    rows = db.execute('SELECT * FROM support_requests ORDER BY answered_at IS NOT NULL, CASE WHEN answered_at IS NULL THEN id ELSE -id END LIMIT ? OFFSET ?',
                      (PAGE, (number - 1) * PAGE)).fetchall()
    return {'items': [public(r) | {'id': r['id']} for r in rows], 'total': total, 'pages': max(1, -(-total // PAGE))}


def answer(db, identifier: int, text: str) -> bool:
    """One answer per request, never rewritten: the customer may already have read it."""
    return exists(db) and db.execute('UPDATE support_requests SET answer=?, answered_at=? WHERE id=? AND answered_at IS NULL',
                                     (text, datetime.now(UTC).isoformat(), identifier)).rowcount == 1
