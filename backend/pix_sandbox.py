"""Mercado Pago Orders sandbox and shared durable payment state machine."""
from __future__ import annotations

import base64
import http.client
import json
import logging
import random
import re
import ssl
import sqlite3
import time
import urllib.request
import urllib.error
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from threading import Event, Lock
from urllib.parse import urlsplit
from uuid import UUID, uuid5, NAMESPACE_URL

from backend.legal import acceptance
from backend.orders import OrderStore, payment_deadline
from recorder.storage_lock import storage_lock, StorageBusy

LOG = logging.getLogger(__name__)
MARKER = '.pix-sandbox-only'
MARKER_TEXT = 'ARENA PIX SANDBOX\n'
# Requested from the provider (PT30M) and applied locally from the same instant.
PIX_VALIDITY = timedelta(minutes=30)
# Bound one reconciliation pass; the loop resumes with the least recently checked.
SWEEP_SECONDS = 10
# Older charges are polled less often. An authenticated notification skips this.
RECENT = timedelta(minutes=10)
POLL_OLD_SECONDS = 20
POLL_REVIEW_SECONDS = 60
# Escalate a refund that the provider has not confirmed; keep checking by GET.
REFUND_ESCALATION = timedelta(minutes=30)
REFUND_REVIEW_SECONDS = 600
# Refund requests the provider explicitly denied without executing, before a person decides.
REFUND_ATTEMPTS = 5
# After this many identical inconclusive answers, the interval doubles up to the cap.
PATIENCE = 4
POLL_CAP_SECONDS = 900
# Provider-wide pauses: first wait and cap, doubled while the failure repeats.
PAUSES = {'limited': (30, 900), 'auth': (60, 300), 'unavailable': (10, 120)}
AMOUNT_CENTS = 5000  # official sandbox fixture, never override the Arena quote
BASE = 'https://api.mercadopago.com'


class PixError(RuntimeError):
    """A payment step that did not complete. `kind` never carries provider text.

    invalid: 400, malformed or not accepted request. auth: 401/403. missing: 404. conflict: 409/423,
    the resource changed or is busy. limited: 429. unavailable: 5xx, timeout, broken
    answer; the outcome is unknown. payment: 402, the charge may exist. paused: nothing was sent. unverified: an answer
    that does not match the order.
    """
    def __init__(self, message, *, kind='unverified', code=None, retry_after=None):
        super().__init__(message)
        self.kind, self.code, self.retry_after = kind, code, retry_after
        # Only the creation POST itself, definitively rejected, sets this.
        self.not_created = False


def error_kind(code):
    return {400: 'invalid', 401: 'auth', 402: 'payment', 403: 'auth', 404: 'missing', 409: 'conflict',
            422: 'invalid', 423: 'conflict', 429: 'limited'}.get(code, 'unavailable')


def retry_after(value):
    """Seconds asked by the provider; dates and absurd values are ignored."""
    return min(int(value), 3600) if isinstance(value, str) and re.fullmatch(r'[0-9]{1,6}', value.strip()) else None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class MercadoPagoSandbox:
    def __init__(self, token: str):
        if not re.fullmatch(r'APP_USR[A-Za-z0-9_-]{10,300}', token):
            raise ValueError('Invalid Mercado Pago test credential format')
        self._token = token

    def _request(self, path, payload=None, key=None):
        headers = {'Authorization': 'Bearer ' + self._token, 'Accept': 'application/json'}
        data = None
        if payload is not None:
            headers.update({'Content-Type': 'application/json', 'X-Idempotency-Key': key})
            data = json.dumps(payload).encode()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                             urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        try:
            with opener.open(urllib.request.Request(BASE + path, data=data, headers=headers), timeout=15) as response:
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ValueError('Oversized response')
                return json.loads(raw)
        except urllib.error.HTTPError as exc:
            LOG.warning('Mercado Pago API returned HTTP %s', exc.code)
            raise PixError('Mercado Pago request failed', kind=error_kind(exc.code), code=exc.code,
                           retry_after=retry_after((exc.headers or {}).get('Retry-After'))) from None
        except (OSError, ValueError, http.client.HTTPException):
            # Includes truncated or malformed responses: the outcome is unknown.
            # Never log provider bodies, headers, QR or credential material.
            raise PixError('Mercado Pago request failed', kind='unavailable') from None

    def create(self, identifier: str, cents: int):
        if cents != AMOUNT_CENTS:
            raise PixError('Only the documented R$50 sandbox fixture is enabled')
        amount = f'{Decimal(cents)/100:.2f}'
        return self._request('/v1/orders', {
            'type': 'online', 'processing_mode': 'automatic', 'external_reference': identifier,
            'total_amount': amount, 'payer': {'email': 'test_payer@example.com', 'first_name': 'APRO'},
            'transactions': {'payments': [{'amount': amount, 'payment_method': {'id': 'pix', 'type': 'bank_transfer'}}]},
        }, identifier)

    def cancel(self, provider_id: str, reference: str):
        if not re.fullmatch(r'ORDTST[A-Za-z0-9_-]{1,100}', provider_id):
            raise PixError('Unrecognized sandbox order')
        key = str(uuid5(NAMESPACE_URL, "arena-pix-cancel:" + reference))
        return self._request('/v1/orders/' + provider_id + '/cancel', {}, key)

    def refund(self, provider_id: str, reference: str):
        if not re.fullmatch(r'ORDTST[A-Za-z0-9_-]{1,100}', provider_id):
            raise PixError('Unrecognized sandbox order')
        key = str(uuid5(NAMESPACE_URL, 'arena-pix-full-refund:' + reference))
        return self._request('/v1/orders/' + provider_id + '/refund', {}, key)

    def get(self, provider_id: str):
        if not re.fullmatch(r'ORDTST[A-Za-z0-9_-]{1,100}', provider_id):
            raise PixError('Unrecognized sandbox order')
        return self._request('/v1/orders/' + provider_id)


def verified(data, reference, cents, provider_id=None, payment_id=None, *, live_identity=None):
    """Validate the entire provider response, never the browser or webhook body."""
    try:
        oid = data['id']
        pattern = r'ORD(?!TST)[A-Z0-9]{1,100}' if live_identity else r'ORDTST[A-Za-z0-9_-]{1,100}'
        if not re.fullmatch(pattern, oid) or (provider_id and oid != provider_id):
            raise ValueError
        if data['external_reference'] != reference or data['country_code'] != 'BRA' or data['type'] != 'online':
            raise ValueError
        if data.get('currency_id', data.get('currency', 'BRL')) != 'BRL' or data.get('live_mode') is (False if live_identity else True):
            raise ValueError
        if live_identity and (str(data['user_id']) != live_identity[0] or
                              str(data['integration_data']['application_id']) != live_identity[1]):
            raise ValueError
        amount = Decimal(cents) / 100
        if Decimal(str(data['total_amount'])) != amount:
            raise ValueError
        payments = data['transactions']['payments']
        if len(payments) != 1:
            raise ValueError
        p = payments[0]
        pid = p['id']
        if not re.fullmatch(r'PAY[A-Za-z0-9_-]{1,100}', pid) or (payment_id and pid != payment_id):
            raise ValueError
        if Decimal(str(p['amount'])) != amount or p.get('live_mode') is (False if live_identity else True) or p.get('currency_id', 'BRL') != 'BRL':
            raise ValueError
        m = p['payment_method']
        if (m['id'], m['type']) != ('pix', 'bank_transfer'):
            raise ValueError
        ticket = m.get('ticket_url') or ''
        if ticket:
            u = urlsplit(ticket)
            if (u.scheme != 'https' or u.hostname != 'www.mercadopago.com.br'
                    or u.username or u.password or u.port not in (None, 443)
                    or u.path.startswith('/sandbox/') == bool(live_identity)):
                raise ValueError
        statuses = (data['status'], data['status_detail'], p['status'], p['status_detail'])
        approved = statuses == ('processed', 'accredited', 'processed', 'accredited')
        if live_identity and approved and (data['transactions'].get('refunds') or data['transactions'].get('chargebacks')):
            approved = False
        waiting = statuses == ('action_required', 'waiting_transfer', 'action_required', 'waiting_transfer')
        # Only provider-confirmed approval is allowed to authorize exports. Unknown or
        # terminal statuses need review; do not release source holds automatically.
        # Release a hold only for an explicitly canceled unpaid transaction.
        # Failed, disputed, refunded and unknown combinations remain reviewable.
        closed = (statuses[:2] in (('canceled','canceled'), ('canceled','expired'))
                  and statuses[2:] == ('canceled','canceled')
                  and all(Decimal(str(v)) == 0 for v in
                          (data.get('total_paid_amount', '0'), p.get('paid_amount', '0'))))
        if approved:
            for value in ((data['total_paid_amount'], p['paid_amount']) if live_identity else
                          (data.get('total_paid_amount', str(amount)), p.get('paid_amount', str(amount)))):
                if Decimal(str(value)) != amount:
                    raise ValueError
        if live_identity and statuses[:2] in (('failed','expired'), ('canceled','expired')):
            closed = (statuses[2:] in (('canceled','canceled'), ('canceled','expired'), ('failed','expired'))
                      and all(Decimal(str(v)) == 0 for v in (data.get('total_paid_amount','0'), p.get('paid_amount','0'))))
        # Documented as final by the provider: a refused or expired transaction "will not
        # be completed". Only without any money received, returned or disputed.
        if live_identity and ((statuses[0], statuses[2]) == ('failed','failed')
                              or statuses[2:] == ('expired','expired') and statuses[:2] in
                              (('expired','expired'), ('failed','expired'), ('canceled','expired'))):
            closed = (all(Decimal(str(v)) == 0 for v in (data.get('total_paid_amount','0'), p.get('paid_amount','0')))
                      and not data['transactions'].get('refunds') and not data['transactions'].get('chargebacks'))
        state = 'approved' if approved else 'pending' if waiting else 'closed' if closed else 'review'
        qr, image = None, None
        if waiting:
            if not ticket and not live_identity:
                raise ValueError
            qr = m.get('qr_code') or None
            if qr is not None and (not isinstance(qr, str) or not qr.isascii() or len(qr) > 4096):
                raise ValueError
            image = m.get('qr_code_base64') or None
            if image is not None:
                if not isinstance(image, str) or len(image) > 500_000:
                    raise ValueError
                if not base64.b64decode(image, validate=True).startswith(b'\x89PNG\r\n\x1a\n'):
                    raise ValueError
        if live_identity and waiting and not (qr or image):
            raise ValueError
        return oid, pid, state, qr, image
    except (KeyError, TypeError, ValueError, InvalidOperation, AttributeError):
        raise PixError('Provider response could not be verified') from None


def provider_status(data):
    """The four provider states, safe to show: plain lowercase words, nothing else."""
    try:
        payment = data['transactions']['payments'][0]
        values = (data['status'], data['status_detail'], payment['status'], payment['status_detail'])
    except (KeyError, TypeError, IndexError):
        return ('?',) * 4
    return tuple(v if isinstance(v, str) and re.fullmatch(r'[a-z_]{1,60}', v) else '?' for v in values)


MONEY_BACK = ('partially_refunded', 'refunded')


def classify(data, state, fully_refunded):
    """What an already verified answer means for the administrator."""
    if state != 'review':
        if state != 'closed':
            return state
        states = provider_status(data)
        return 'refused' if (states[0], states[2]) == ('failed', 'failed') else 'expired'
    if fully_refunded:
        return 'refunded'
    transactions, states = data['transactions'], provider_status(data)
    if 'charged_back' in states or transactions.get('chargebacks'):
        return 'disputed'
    if transactions.get('refunds') or any(s in MONEY_BACK for s in states):
        return 'partial'
    try:
        if any(Decimal(str(v or '0')) for v in (data.get('total_paid_amount'), data['transactions']['payments'][0].get('paid_amount'))):
            return 'money'
    except InvalidOperation:
        return 'money'
    return 'analysis' if states[0] in ('created', 'processing', 'in_review', 'action_required') else 'unknown'


# Money moved in a way that no automatic rule settles.
ALERTS = ('disputed', 'partial', 'money')
CLOSED_EVENT = {'refused': 'payment_refused', 'expired': 'payment_expired', 'refunded': 'payment_returned'}


def verified_full_refund(data, reference, cents, provider_id, payment_id, *, live_identity=None):
    """Accept only authenticated GET evidence of the entire original Pix refund."""
    try:
        # Full GET must still match the bound order and payment identities.
        verified(data, reference, cents, provider_id, payment_id, live_identity=live_identity)
        if (data['status'], data['status_detail']) != ('refunded', 'refunded'):
            return False
        refunds = data['transactions']['refunds']
        if not isinstance(refunds, list) or not refunds:
            return False
        seen, amount = set(), Decimal(0)
        for item in refunds:
            rid = item['id']
            value = Decimal(str(item['amount']))
            if (not isinstance(rid, str) or not rid or rid in seen or item['transaction_id'] != payment_id
                    or item['status'] != 'processed' or not value.is_finite() or value <= 0):
                return False
            seen.add(rid)
            amount += value
        return amount == Decimal(cents) / 100
    except (PixError, KeyError, TypeError, ValueError, InvalidOperation, AttributeError):
        return False


def require_sandbox(storage: Path):
    marker = storage / MARKER
    if (not storage.name.startswith('.arena-pix-test-') or marker.is_symlink()
            or not marker.is_file() or marker.read_text() != MARKER_TEXT
            or storage.stat().st_mode & 0o077):
        raise RuntimeError('Pix requires an explicitly isolated, private sandbox directory')


class PixService:
    table = 'pix_sandbox'
    needs_terms = False  # the site turns it on: no charge without a recorded acceptance
    source = 'pix_sandbox'
    live_identity = None

    def verify(self, *args):
        return verified(*args, live_identity=self.live_identity)

    def verify_refund(self, *args):
        return verified_full_refund(*args, live_identity=self.live_identity)

    def check_creation(self, row, email):
        if row['price_cents'] != AMOUNT_CENTS or row['currency'] != 'BRL':
            raise PixError('Neste teste Pix, selecione um pedido de R$ 50,00')

    def create_provider(self, oid, cents, email):
        return self.provider.create(oid, AMOUNT_CENTS)

    def expires(self, row):
        return datetime.fromisoformat(row['started_at']) + PIX_VALIDITY

    def __init__(self, store: OrderStore, provider):
        self.store, self.provider = store, provider
        self._wake = Event()
        self._cancel_retry, self._cancels = {}, {}
        self._polled = {}
        self._answers = {}  # order -> (last inconclusive answer, how many times in a row)
        self._pause = (None, 0.0)  # (kind, monotonic instant when requests resume)
        self._failing = (None, 0)  # (kind, consecutive failures)
        self._health = False  # whether a provider alert is stored
        self._starting = set()  # creates in flight in this process
        self._notified = set()
        self._state_lock = Lock()
        with store.connection() as db:
            db.execute(f'''CREATE TABLE IF NOT EXISTS {self.table} (
                order_id TEXT PRIMARY KEY, provider_id TEXT UNIQUE, payment_id TEXT UNIQUE,
                state TEXT NOT NULL CHECK(state IN ('creating','pending','approved','review')),
                qr TEXT, image TEXT, started_at TEXT NOT NULL
            )''')
            predicate = ("(o.status IN ('paid','processing') OR (o.payment_source='pix_live' AND o.status IN ('ready','failed')))"
                         if self.live_identity else "o.status IN ('paid','processing','ready','failed')")
            if db.execute(f"SELECT 1 FROM orders o LEFT JOIN {self.table} p ON p.order_id=o.id WHERE {predicate} AND (p.state IS NULL OR p.state!='approved') LIMIT 1").fetchone():
                raise RuntimeError('Storage contains active orders without verified Pix approval')
            if not self.live_identity:
                db.execute(f"UPDATE orders SET payment_source='{self.source}' WHERE payment_source='unknown' AND id IN (SELECT order_id FROM {self.table} WHERE state='approved')")
            # A restart is how credentials are replaced: the next request decides again.
            db.execute('DELETE FROM provider_health')
            # Legacy failed sandbox orders become reviewable, not automatically charged/refunded on upgrade.


    def public(self, identifier: str):
        with self.store.connection() as db:
            row = db.execute(f'SELECT p.state, p.qr, p.image, p.started_at, o.status, o.created_at FROM {self.table} p JOIN orders o ON o.id=p.order_id WHERE p.order_id=?', (identifier,)).fetchone()
        if row is None:
            return None
        state = row['state']
        if state == 'pending' and self.expires(row) <= datetime.now(UTC):
            state = 'review'  # hide payable QR once local deadline passes
        # Only a closed order carries a reason, so the buyer reads why it ended.
        reason = self.closing_reason(identifier) if self.live_identity and row['status'] == 'expired' else None
        return ({'reason': reason} if reason else {}) | {'state': state, 'qr_code': row['qr'] if state=='pending' else None,
                'qr_code_base64': row['image'] if state=='pending' else None} | ({'expires_at':self.expires(row).isoformat()} if self.live_identity else {})

    def closing_reason(self, oid):
        with self.store.connection() as db:
            row = db.execute('SELECT outcome FROM payment_checks WHERE order_id=?', (oid,)).fetchone()
        return row[0] if row and row[0] in ('refused', 'not_created') else None

    # --- provider requests -------------------------------------------------

    def ask(self, method, *args, manual=False):
        """Every provider request passes here, so one failure slows all of them.

        A rate limit is always respected. An administrator may still probe while
        the credential is rejected or the provider is out.
        """
        kind = self.paused()
        if kind and not (manual and kind != 'limited'):
            raise PixError('Mercado Pago requests are paused', kind='paused')
        try:
            result = getattr(self.provider, method)(*args)
        except PixError as exc:
            self._failed(exc)
            raise
        self._answered()
        return result

    def paused(self):
        with self._state_lock:
            return self._pause[0] if time.monotonic() < self._pause[1] else None

    def _failed(self, exc):
        if exc.kind not in PAUSES:
            # The provider answered about one order; nothing is wrong with the service.
            return self._answered() if exc.code else None
        with self._state_lock:
            kind, count = self._failing
            count = count + 1 if kind == exc.kind else 1
            self._failing = (exc.kind, count)
            # One 403 or one timeout may concern a single order or request.
            tolerated = 0 if exc.kind == 'limited' or exc.code == 401 else 1 if exc.kind == 'auth' else 2
            if count <= tolerated:
                return
            first, cap = PAUSES[exc.kind]
            wait = max(exc.retry_after or 0, min(cap, first * 2 ** min(count - tolerated - 1, 10)))
            self._pause = (exc.kind, time.monotonic() + wait * random.uniform(1, 1.2))
        LOG.warning('Mercado Pago requests paused for about %d s (%s)', wait, exc.kind)
        now = datetime.now(UTC)
        try:
            with self.store.connection() as db:
                db.execute("""INSERT INTO provider_health(id,kind,since,last_at) VALUES (1,?,?,?) ON CONFLICT(id) DO UPDATE SET
                    since=CASE WHEN kind=excluded.kind THEN since ELSE excluded.since END,kind=excluded.kind,last_at=excluded.last_at""",
                    (exc.kind, now.isoformat(), now.isoformat()))
            self._health = True
        except sqlite3.Error:
            LOG.error('Payment provider alert could not be stored')

    def _answered(self):
        with self._state_lock:
            self._failing, self._pause = (None, 0), (None, 0.0)
        if self._health:
            try:
                with self.store.connection() as db:
                    db.execute('DELETE FROM provider_health')
                self._health = False
                LOG.info('Mercado Pago requests are being answered again')
            except sqlite3.Error:
                LOG.error('Payment provider alert could not be cleared')

    def record(self, oid, outcome, data=None):
        """Keep the last conclusion for the panel: safe words and a time, no provider text."""
        detail = '/'.join(provider_status(data)) if data is not None else None
        now, clock = datetime.now(UTC).isoformat(), time.monotonic()
        with self._state_lock:
            last = self._answers.get(oid)
            same = last is not None and last[0] == (outcome, detail)
            fresh = same and outcome == 'pending' and clock - last[2] < 30
            self._answers[oid] = ((outcome, detail), last[1] + 1 if same else 1, last[2] if fresh else clock)
        if fresh:
            return  # an open charge is asked every few seconds; the answer did not change
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            # An alert outlives later errors, and is settled only by a verified answer.
            before = db.execute('SELECT alert FROM payment_checks WHERE order_id=?', (oid,)).fetchone()
            before = before['alert'] if before else None
            alert = outcome if outcome in ALERTS else None if data is not None and outcome != 'unverified' else before
            db.execute("""INSERT INTO payment_checks(order_id,outcome,detail,checked_at,alert,alert_at) VALUES (?,?,?,?,?,?)
                ON CONFLICT(order_id) DO UPDATE SET outcome=excluded.outcome,detail=excluded.detail,checked_at=excluded.checked_at,
                alert_at=CASE WHEN alert IS excluded.alert THEN alert_at ELSE excluded.alert_at END,alert=excluded.alert""",
                (oid, outcome, detail, now, alert, now if alert else None))
            if alert and alert != before:
                self.store.event(db, oid, 'payment_' + alert)
        if alert and alert != before:
            LOG.error('Pix requires an operator for %s: %s', oid, detail)

    def start(self, identifier: UUID, token: UUID, email=None, bind=None):
        oid = str(identifier)
        owner = False
        try:
            now = datetime.now(UTC)
            with self.store.connection() as db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT * FROM orders WHERE id=? AND token_hash=?', (oid, self.store.digest(token))).fetchone()
                if row is None:
                    return None
                existing = db.execute(f'SELECT 1 FROM {self.table} WHERE order_id=?', (oid,)).fetchone()
                if existing:
                    return self.store.public(row)
                if row['status'] != 'pending_payment' or payment_deadline(row['created_at']) <= now:
                    raise PixError('O prazo para pagar este pedido terminou')
                self.check_creation(row, email)
                if self.paused():
                    # Refuse before the intent: nothing to reconcile, same order can retry.
                    raise PixError('Pagamento temporariamente indisponível. Tente novamente em alguns minutos.')
                # Persist intent + source hold before any external side effect. No blind
                # POST retry on an ambiguous failure: recover by operator/reference later.
                owner = True
                with self._state_lock:
                    self._starting.add(oid)
                db.execute(f'INSERT INTO {self.table} (order_id,state,started_at) VALUES (?,\'creating\',?)', (oid,now.isoformat()))
                db.execute('UPDATE orders SET payment_hold=1 WHERE id=?', (oid,))
                if bind is not None:
                    bind(db, oid)  # what was accepted, and who can recover this purchase later
                if self.needs_terms and acceptance(db, oid) is None:
                    raise PixError('Pagamento não iniciado: falta o aceite dos termos.')
            try:
                response = self.create_provider(oid, row['price_cents'], email)
                self._answered()
                self.apply(oid, response, creation=True)
            except Exception as exc:
                # Past the intent, every failure is ambiguous: a charge may exist.
                if not isinstance(exc, PixError):
                    LOG.error('Pix creation outcome unknown (%s)', type(exc).__name__)
                else:
                    self._failed(exc)
                self.mark_uncertain(oid, exc.code if isinstance(exc, PixError) and exc.not_created else None)
                raise PixError('Cobrança não confirmada. Não gere outra; consulte o mesmo pedido.') from None
        finally:
            if owner:
                with self._state_lock:
                    self._starting.discard(oid)
        return self.store.get(identifier, token)

    def mark_uncertain(self, oid, rejected=None):
        """`rejected` is the HTTP code of a creation the provider definitively denied."""
        try:
            with self.store.connection() as db:
                changed = db.execute(f"UPDATE {self.table} SET state='review' WHERE order_id=? AND state='creating'", (oid,)).rowcount
                if changed and rejected:
                    db.execute("""INSERT INTO payment_checks(order_id,rejected) VALUES (?,?)
                        ON CONFLICT(order_id) DO UPDATE SET rejected=excluded.rejected""", (oid, rejected))
        except sqlite3.Error:
            LOG.error('Pix intent could not be updated; the next reconciliation retries it')

    def settle_interrupted(self):
        """Send abandoned creates to reconciliation without waiting for a restart.

        worker_lease guarantees a single owner, so an intent still 'creating'
        that no request here is handling lost its outcome. Never POST again.
        """
        with self.store.connection() as db:
            rows = db.execute(f"SELECT order_id FROM {self.table} WHERE state='creating'").fetchall()
        for row in rows:
            with self._state_lock:
                active = row['order_id'] in self._starting
            if not active:
                self.mark_uncertain(row['order_id'])

    def apply(self, identifier, data, *, creation=False, recovery=False):
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(f'SELECT p.*,o.price_cents,o.status,o.ready_at FROM {self.table} p JOIN orders o ON o.id=p.order_id WHERE p.order_id=?', (identifier,)).fetchone()
            if row is None or row['state'] == 'approved':
                return
            # Closed here, but the provider may still report money: it must not be lost.
            late = row['status'] == 'expired'
            if late and (creation or not self.live_identity or row['ready_at']):
                return
            if creation and row['state'] != 'creating':
                raise PixError('Unexpected create state')
            if recovery and (row['state'] != 'review' or row['provider_id'] or row['payment_id']):
                raise PixError('Only an unbound reviewed intent may be recovered')
            if not creation and not recovery and not row['provider_id']:
                raise PixError('Unbound provider order')
            oid, pid, state, qr, image = self.verify(data, identifier, row['price_cents'], row['provider_id'], row['payment_id'])
            # POST binds identities but never releases fulfillment; only an authenticated GET may do so.
            if creation and state in ('approved','closed'):
                state = 'pending' if state == 'approved' else 'review'
            refunded = state == 'review' and bool(self.live_identity) and self.verify_refund(data, identifier, row['price_cents'], oid, pid)
            outcome = classify(data, state, refunded)
            if late and state != 'approved' and outcome not in ALERTS:
                return outcome
            if state in ('approved','closed') and row['status'] != 'pending_payment' and not late:
                raise PixError('Unexpected Arena order status')
            db.execute(f'UPDATE {self.table} SET provider_id=?,payment_id=?,state=?,qr=?,image=? WHERE order_id=?',
                       (oid,pid,'review' if state == 'closed' else state,qr,image,identifier))
            if state == 'approved':
                changed = db.execute(f"UPDATE orders SET status='paid',payment_hold=0,payment_source='{self.source}' WHERE id=? AND status=?", (identifier, row['status'])).rowcount
                if changed and late:
                    self.store.event(db, identifier, 'payment_late_approved')
                    LOG.error('Pix approved after the order was closed; delivering %s', identifier)
            elif late:
                # Money without an approval: protect the recordings again and keep asking.
                if db.execute("UPDATE orders SET status='pending_payment',payment_hold=1 WHERE id=? AND status='expired'", (identifier,)).rowcount:
                    self.store.event(db, identifier, 'payment_reopened')
            elif state == 'closed' or refunded:
                changed = db.execute("UPDATE orders SET status='expired',payment_hold=0 WHERE id=? AND status='pending_payment'", (identifier,)).rowcount
                if changed:
                    self.store.event(db, identifier, CLOSED_EVENT[outcome])
        return outcome

    def bind_missing(self, identifier: str, provider_id: str):
        """Operator supplies an existing sandbox ID; authenticated GET validates binding.
        No creation retry, no manual approval, no clearing holds on not-found.
        Caller holds the exclusive worker lease and shared storage lock.
        """
        with self.store.connection() as db:
            row = db.execute(f'SELECT state,provider_id,payment_id FROM {self.table} WHERE order_id=?', (identifier,)).fetchone()
        if not row or row['state'] != 'review' or row['provider_id'] or row['payment_id']:
            raise PixError('No unbound reviewed intent')
        data = self.ask('get', provider_id)
        if not isinstance(data, dict) or data.get('id') != provider_id:
            raise PixError('Provider ID mismatch')
        return self.conclude(identifier, data, recovery=True)

    def conclude(self, oid, data, **how):
        """Apply one provider answer and keep its meaning. Raises when unverified."""
        try:
            outcome = self.apply(oid, data, **how)
        except PixError:
            self.record(oid, 'unverified')
            raise
        if outcome:
            self.record(oid, outcome, data)
        return outcome

    def _take_notified(self):
        with self._state_lock:
            taken, self._notified = self._notified, set()
        return taken

    def _interrupted(self):
        """New authenticated work arrived: optional sweeps yield to it."""
        with self._state_lock:
            return bool(self._notified)

    def _due(self, row, now):
        if row['state'] == 'review':
            interval = POLL_REVIEW_SECONDS
        elif now - datetime.fromisoformat(row['started_at']) > RECENT:
            interval = POLL_OLD_SECONDS
        else:
            interval = 0
        interval = self.patient(row['order_id'], interval)
        last = self._polled.get(row['order_id'])
        return last is None or time.monotonic() - last >= interval

    def patient(self, oid, interval):
        """Repeating a question that keeps the same inconclusive answer is wasteful."""
        answer, times, _ = self._answers.get(oid, (('pending', None), 0, 0))
        if answer[0] == 'pending' or times < PATIENCE:
            return interval
        return min(POLL_CAP_SECONDS, max(interval, 15) * 2 ** min(times - PATIENCE, 10))

    def reconcile(self):
        self.settle_interrupted()
        self.sweep(self._take_notified())

    def sweep(self, priority=(), *, only_priority=False, skip=()):
        """Check open charges: notified ones first, then least recently checked."""
        with self.store.connection() as db:
            rows = db.execute(f"SELECT p.order_id,p.provider_id,p.state,p.started_at,o.created_at FROM {self.table} p JOIN orders o ON o.id=p.order_id WHERE p.state IN ('pending','review') AND p.provider_id IS NOT NULL AND o.status='pending_payment' ORDER BY p.started_at").fetchall()
        active = {row['order_id'] for row in rows}
        self._cancel_retry = {k:v for k,v in self._cancel_retry.items() if k in active}
        self._cancels = {k:v for k,v in self._cancels.items() if k in active}
        self._polled = {k:v for k,v in self._polled.items() if k in active}
        self._answers = {k:v for k,v in self._answers.items() if k in active}
        now = datetime.now(UTC)
        chosen = [r for r in rows if r['provider_id'] in priority or
                  (not only_priority and r['provider_id'] not in skip and self._due(r, now))]
        chosen.sort(key=lambda r: (r['provider_id'] not in priority, self._polled.get(r['order_id'], float('-inf'))))
        waiting = {r['provider_id']: r for r in chosen}
        deadline = time.monotonic() + SWEEP_SECONDS
        while waiting:
            if self.paused():
                # Not checked, so nobody loses the turn; notified ones stay first.
                with self._state_lock:
                    self._notified.update(p for p in waiting if p in priority)
                break
            with self._state_lock:
                urgent = next((p for p in waiting if p in self._notified), None)
                self._notified.discard(urgent)
            row = waiting.pop(urgent if urgent is not None else next(iter(waiting)))
            self._polled[row['order_id']] = time.monotonic()
            self.check(row)
            if time.monotonic() >= deadline:
                with self._state_lock:
                    self._notified.update(p for p in waiting if p in priority)
                break

    def check(self, row):
        try:
            data = self.ask('get', row['provider_id'])
            state = self.conclude(row['order_id'], data)
            if state in ('analysis', 'unknown', *ALERTS):
                # Verified, but not a state that releases the order: without this line
                # it would be asked again every minute and nobody would know why.
                LOG.warning('Pix kept in review for %s: %s', row['order_id'], '/'.join(provider_status(data)))
            if (state == 'pending' and self.expires(row) <= datetime.now(UTC)
                    and time.monotonic() >= self._cancel_retry.get(row['order_id'], 0)):
                tries = self._cancels.get(row['order_id'], 0)
                self._cancels[row['order_id']] = tries + 1
                self._cancel_retry[row['order_id']] = time.monotonic() + min(POLL_CAP_SECONDS, 60 * 2 ** min(tries, 10))
                # GET before cancel: a late approval wins. Ignore POST response;
                # another verified GET is mandatory before releasing any hold.
                self.ask('cancel', row['provider_id'], row['order_id'])
                self.conclude(row['order_id'], self.ask('get', row['provider_id']))
        except PixError as exc:
            if exc.kind not in ('paused', 'unverified', *PAUSES):
                self.record(row['order_id'], exc.kind)  # about this charge, not the service
            LOG.warning('Pix reconciliation not verified for %s (%s)', row['order_id'], exc.kind)
        except Exception as exc:
            # One unreadable charge must never stop the others from being checked.
            LOG.warning('Pix reconciliation not verified for %s (%s)', row['order_id'], type(exc).__name__)

    def reconcile_refunds(self):
        """One durable submission, then GET-only reconciliation after ambiguity.

        Never retry an uncertain POST blindly or release a source hold prematurely.
        A refund the provider does not confirm is escalated to an operator, never
        resubmitted; it keeps being checked by GET, so a refund completed in the
        provider's own panel is still recognized.
        """
        now = datetime.now(UTC)
        with self.store.connection() as db:
            rows = db.execute(f"""SELECT o.id,o.price_cents,o.refund_state,p.provider_id,p.payment_id
                FROM orders o JOIN {self.table} p ON p.order_id=o.id
                WHERE o.status='failed' AND o.payment_source='{self.source}' AND p.state='approved'
                AND o.refund_state IN ('queued','submitted','review') AND p.provider_id IS NOT NULL AND p.payment_id IS NOT NULL
                AND (o.refund_checked_at IS NULL OR o.refund_checked_at<=CASE o.refund_state WHEN 'review' THEN ? ELSE ? END)
                ORDER BY o.refund_state='review',o.refund_checked_at,o.id LIMIT 10""",
                ((now-timedelta(seconds=REFUND_REVIEW_SECONDS)).isoformat(), (now-timedelta(seconds=30)).isoformat())).fetchall()
        for row in rows:
            if self._interrupted() or self.paused():
                break  # a payment confirmation is waiting, or the provider is; resume next pass
            oid, provider_id, pid, cents = row['id'], row['provider_id'], row['payment_id'], row['price_cents']
            with self.store.connection() as db:
                changed = db.execute("UPDATE orders SET refund_checked_at=? WHERE id=? AND status='failed' AND refund_state=? AND (refund_checked_at IS NULL OR refund_checked_at<=?)",
                    (now.isoformat(), oid, row['refund_state'], (now-timedelta(seconds=30)).isoformat())).rowcount
            if not changed:
                continue
            try:
                data = self.ask('get', provider_id)
                if not self.verify_refund(data, oid, cents, provider_id, pid) and row['refund_state'] == 'queued':
                    approval = self.verify(data, oid, cents, provider_id, pid)[2]
                    # Any pre-existing refund activity or unexpected provider state requires review.
                    if approval != 'approved' or data['transactions'].get('refunds'):
                        self._escalate_refund(oid, 'queued')
                        continue
                    with self.store.connection() as db:
                        changed = db.execute("UPDATE orders SET refund_state='submitted' WHERE id=? AND status='failed' AND refund_state='queued'", (oid,)).rowcount
                        if changed:
                            self.store.event(db, oid, 'refund_submitted')
                    if not changed:
                        continue
                    try:
                        self.ask('refund', provider_id, oid)
                    except PixError as exc:
                        if exc.kind in ('auth', 'limited', 'paused'):
                            # Certainly not executed. The next attempt starts again from
                            # the GET above and repeats the same idempotency key.
                            self._postpone_refund(oid)
                        raise
                    data = self.ask('get', provider_id)
                if self.verify_refund(data, oid, cents, provider_id, pid):
                    with self.store.connection() as db:
                        changed = db.execute("UPDATE orders SET refund_state='confirmed',refund_at=? WHERE id=? AND status='failed' AND refund_state IN ('queued','submitted','review')",
                            (datetime.now(UTC).isoformat(), oid)).rowcount
                        if changed:
                            self.store.event(db, oid, 'refund_confirmed')
            except (PixError, OSError, sqlite3.IntegrityError):
                LOG.warning('Pix refund not verified for %s; no blind retry', oid)
            if row['refund_state'] == 'submitted' and self._submitted_before(oid, now-REFUND_ESCALATION):
                self._escalate_refund(oid, 'submitted')  # no-op if just confirmed

    def _postpone_refund(self, oid):
        with self.store.connection() as db:
            if db.execute("""UPDATE orders SET refund_state='queued' WHERE id=? AND status='failed' AND refund_state='submitted'
                    AND (SELECT COUNT(*) FROM order_events e WHERE e.order_id=orders.id AND e.event='refund_postponed')<?""", (oid, REFUND_ATTEMPTS)).rowcount:
                self.store.event(db, oid, 'refund_postponed')

    def _escalate_refund(self, oid, state):
        with self.store.connection() as db:
            if db.execute("UPDATE orders SET refund_state='review' WHERE id=? AND status='failed' AND refund_state=?", (oid, state)).rowcount:
                self.store.event(db, oid, 'refund_review')
                LOG.error('Pix refund requires an operator: %s', oid)

    def _submitted_before(self, oid, limit):
        with self.store.connection() as db:
            row = db.execute("SELECT MAX(created_at) FROM order_events WHERE order_id=? AND event='refund_submitted'", (oid,)).fetchone()
        return row[0] is not None and row[0] <= limit.isoformat()

    def recover(self):
        with self.store.connection() as db:
            db.execute(f"UPDATE {self.table} SET state='review' WHERE state='creating'")

    def notification(self, provider_id: str):
        # The body is unsigned. Only a known, pending identity may wake polling.
        with self.store.connection() as db:
            known = db.execute(f"SELECT 1 FROM {self.table} p JOIN orders o ON o.id=p.order_id WHERE p.provider_id=? AND o.status='pending_payment'", (provider_id,)).fetchone()
        if known:
            with self._state_lock:
                self._notified.add(provider_id)
            self._wake.set()

    def loop(self, storage: Path, stop: Event):
        while not stop.is_set():
            self._wake.wait(5)
            self._wake.clear()
            if stop.is_set():
                break
            try:
                with storage_lock(storage):
                    self.reconcile()
                    self.reconcile_refunds()
            except StorageBusy:
                pass
            except Exception:
                LOG.error('Pix reconciliation failed; source holds retained')
            # Coalesce repeated deliveries and bound the rate of provider queries.
            stop.wait(2)
