"""Mercado Pago Orders sandbox and shared durable payment state machine."""
from __future__ import annotations

import base64
import json
import logging
import re
import ssl
import sqlite3
import time
import urllib.request
import urllib.error
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from threading import Event
from urllib.parse import urlsplit
from uuid import UUID, uuid5, NAMESPACE_URL

from backend.orders import OrderStore, payment_deadline
from recorder.storage_lock import storage_lock, StorageBusy

LOG = logging.getLogger(__name__)
MARKER = '.pix-sandbox-only'
MARKER_TEXT = 'ARENA PIX SANDBOX\n'
AMOUNT_CENTS = 5000  # official sandbox fixture, never override the Arena quote
BASE = 'https://api.mercadopago.com'


class PixError(RuntimeError):
    pass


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
            raise PixError('Mercado Pago request failed') from None
        except (OSError, ValueError):
            # Never log provider bodies, headers, QR or credential material.
            raise PixError('Mercado Pago request failed') from None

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
        return payment_deadline(row['created_at'])

    def __init__(self, store: OrderStore, provider):
        self.store, self.provider = store, provider
        self._wake = Event()
        self._cancel_retry = {}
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
            # Legacy failed sandbox orders become reviewable, not automatically charged/refunded on upgrade.


    def public(self, identifier: str):
        with self.store.connection() as db:
            row = db.execute(f'SELECT p.state, p.qr, p.image, p.started_at, o.status, o.created_at FROM {self.table} p JOIN orders o ON o.id=p.order_id WHERE p.order_id=?', (identifier,)).fetchone()
        if row is None:
            return None
        state = row['state']
        if state == 'pending' and self.expires(row) <= datetime.now(UTC):
            state = 'review'  # hide payable QR once local deadline passes
        return {'state': state, 'qr_code': row['qr'] if state=='pending' else None,
                'qr_code_base64': row['image'] if state=='pending' else None} | ({'expires_at':self.expires(row).isoformat()} if self.live_identity else {})

    def start(self, identifier: UUID, token: UUID, email=None):
        oid = str(identifier)
        now = datetime.now(UTC)
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM orders WHERE id=? AND token_hash=?', (oid, self.store.digest(token))).fetchone()
            if row is None:
                return None
            existing = db.execute(f'SELECT 1 FROM {self.table} WHERE order_id=?', (oid,)).fetchone()
            if existing:
                return self.store.public(row)
            if row['status'] != 'pending_payment' or payment_deadline(row['created_at']) <= now + timedelta(minutes=30):
                raise PixError('Pedido fora da janela segura para pagamento')
            self.check_creation(row, email)
            # Persist intent + source hold before any external side effect. No blind
            # POST retry on an ambiguous failure: recover by operator/reference later.
            db.execute(f'INSERT INTO {self.table} (order_id,state,started_at) VALUES (?,\'creating\',?)', (oid,now.isoformat()))
            db.execute('UPDATE orders SET payment_hold=1 WHERE id=?', (oid,))
        try:
            response = self.create_provider(oid, row['price_cents'], email)
            self.apply(oid, response, creation=True)
        except (PixError, OSError, sqlite3.IntegrityError):
            with self.store.connection() as db:
                db.execute(f"UPDATE {self.table} SET state='review' WHERE order_id=? AND state='creating'", (oid,))
            raise PixError('Cobrança não confirmada. Não gere outra; consulte o mesmo pedido.') from None
        return self.store.get(identifier, token)

    def apply(self, identifier, data, *, creation=False, recovery=False):
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(f'SELECT p.*,o.price_cents,o.status FROM {self.table} p JOIN orders o ON o.id=p.order_id WHERE p.order_id=?', (identifier,)).fetchone()
            if row is None or row['state'] == 'approved' or row['status'] == 'expired':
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
            if state in ('approved','closed') and row['status'] != 'pending_payment':
                raise PixError('Unexpected Arena order status')
            db.execute(f'UPDATE {self.table} SET provider_id=?,payment_id=?,state=?,qr=?,image=? WHERE order_id=?',
                       (oid,pid,'review' if state == 'closed' else state,qr,image,identifier))
            if state == 'approved':
                db.execute(f"UPDATE orders SET status='paid',payment_hold=0,payment_source='{self.source}' WHERE id=? AND status='pending_payment'", (identifier,))

            elif state == 'closed':
                db.execute("UPDATE orders SET status='expired',payment_hold=0 WHERE id=? AND status='pending_payment'", (identifier,))
        return state

    def bind_missing(self, identifier: str, provider_id: str):
        """Operator supplies an existing sandbox ID; authenticated GET validates binding.
        No creation retry, no manual approval, no clearing holds on not-found.
        Caller holds the exclusive worker lease and shared storage lock.
        """
        with self.store.connection() as db:
            row = db.execute(f'SELECT state,provider_id,payment_id FROM {self.table} WHERE order_id=?', (identifier,)).fetchone()
        if not row or row['state'] != 'review' or row['provider_id'] or row['payment_id']:
            raise PixError('No unbound reviewed intent')
        data = self.provider.get(provider_id)
        if not isinstance(data, dict) or data.get('id') != provider_id:
            raise PixError('Provider ID mismatch')
        return self.apply(identifier, data, recovery=True)

    def reconcile(self):
        with self.store.connection() as db:
            pending = db.execute(f"SELECT p.order_id,p.provider_id,p.started_at,o.created_at FROM {self.table} p JOIN orders o ON o.id=p.order_id WHERE p.state IN ('pending','review') AND p.provider_id IS NOT NULL AND o.status='pending_payment' ORDER BY p.started_at").fetchall()
        active_ids = {row['order_id'] for row in pending}
        self._cancel_retry = {k:v for k,v in self._cancel_retry.items() if k in active_ids}
        for row in pending:
            try:
                state = self.apply(row['order_id'], self.provider.get(row['provider_id']))
                if (state == 'pending' and self.expires(row) <= datetime.now(UTC)
                        and time.monotonic() >= self._cancel_retry.get(row['order_id'], 0)):
                    self._cancel_retry[row['order_id']] = time.monotonic() + 60
                    # GET before cancel: a late approval wins. Ignore POST response;
                    # another verified GET is mandatory before releasing any hold.
                    self.provider.cancel(row['provider_id'], row['order_id'])
                    self.apply(row['order_id'], self.provider.get(row['provider_id']))
            except (PixError, OSError, sqlite3.IntegrityError):
                LOG.warning('Pix reconciliation not verified for %s', row['order_id'])

    def reconcile_refunds(self):
        """One durable submission, then GET-only reconciliation after ambiguity.

        Never retry an uncertain POST blindly or release a source hold prematurely.
        Sandbox-only: provider IDs, stored approval and amounts must all match.
        """
        now = datetime.now(UTC)
        with self.store.connection() as db:
            rows = db.execute(f"""SELECT o.id,o.price_cents,o.refund_state,p.provider_id,p.payment_id
                FROM orders o JOIN {self.table} p ON p.order_id=o.id
                WHERE o.status='failed' AND o.payment_source='{self.source}' AND p.state='approved'
                AND o.refund_state IN ('queued','submitted') AND p.provider_id IS NOT NULL AND p.payment_id IS NOT NULL
                AND (o.refund_checked_at IS NULL OR o.refund_checked_at<=?)
                ORDER BY o.refund_checked_at,o.id LIMIT 10""", ((now-timedelta(seconds=30)).isoformat(),)).fetchall()
        for row in rows:
            oid, provider_id, pid, cents = row['id'], row['provider_id'], row['payment_id'], row['price_cents']
            with self.store.connection() as db:
                changed = db.execute("UPDATE orders SET refund_checked_at=? WHERE id=? AND status='failed' AND refund_state=? AND (refund_checked_at IS NULL OR refund_checked_at<=?)",
                    (now.isoformat(), oid, row['refund_state'], (now-timedelta(seconds=30)).isoformat())).rowcount
            if not changed:
                continue
            try:
                data = self.provider.get(provider_id)
                if not self.verify_refund(data, oid, cents, provider_id, pid) and row['refund_state'] == 'queued':
                    approval = self.verify(data, oid, cents, provider_id, pid)[2]
                    # Any pre-existing refund activity or unexpected provider state requires review.
                    if approval != 'approved' or data['transactions'].get('refunds'):
                        continue
                    with self.store.connection() as db:
                        changed = db.execute("UPDATE orders SET refund_state='submitted' WHERE id=? AND status='failed' AND refund_state='queued'", (oid,)).rowcount
                        if changed:
                            self.store.event(db, oid, 'refund_submitted')
                    if not changed:
                        continue
                    self.provider.refund(provider_id, oid)
                    data = self.provider.get(provider_id)
                if self.verify_refund(data, oid, cents, provider_id, pid):
                    with self.store.connection() as db:
                        changed = db.execute("UPDATE orders SET refund_state='confirmed',refund_at=? WHERE id=? AND status='failed' AND refund_state IN ('queued','submitted')",
                            (datetime.now(UTC).isoformat(), oid)).rowcount
                        if changed:
                            self.store.event(db, oid, 'refund_confirmed')
            except (PixError, OSError, sqlite3.IntegrityError):
                LOG.warning('Pix refund not verified for %s; no blind retry', oid)

    def recover(self):
        with self.store.connection() as db:
            db.execute(f"UPDATE {self.table} SET state='review' WHERE state='creating'")

    def notification(self, provider_id: str):
        # The body is unsigned. Only a known, pending identity may wake polling.
        with self.store.connection() as db:
            known = db.execute(f"SELECT 1 FROM {self.table} p JOIN orders o ON o.id=p.order_id WHERE p.provider_id=? AND o.status='pending_payment'", (provider_id,)).fetchone()
        if known:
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
