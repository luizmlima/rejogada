"""Explicitly enabled Mercado Pago production Orders/Pix pilot.

No provider requests occur at import time. Use a private Cloudflare Access pilot
until the payment and refund paths have been validated against the real API.
"""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import logging
import os
import re
import sqlite3
from threading import Lock
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, UUID, uuid5

from backend.pix_sandbox import MercadoPagoSandbox, PixError, PixService
from backend.orders import payment_deadline

LOG = logging.getLogger(__name__)
LIVE_ORDER = re.compile(r'ORD(?!TST)[A-Z0-9]{1,100}')
# The API requires payer.email, not an Arena account. Do not store it locally.
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", re.ASCII)


def valid_email(email):
    return isinstance(email, str) and len(email) <= 254 and EMAIL.fullmatch(email) is not None


class MercadoPagoProduction(MercadoPagoSandbox):
    def __init__(self, token, seller_id, application_id, *, accept_new=False, max_cents=250):
        super().__init__(token)
        if not re.fullmatch(r'[0-9]{1,32}', seller_id) or not re.fullmatch(r'[0-9]{1,32}', application_id):
            raise ValueError('Configure the verified production seller and application IDs')
        if not 1 <= max_cents <= 100_000:
            raise ValueError('Invalid pilot payment cap')
        self.identity = (seller_id, application_id)
        self.accept_new = accept_new
        self.max_cents = max_cents

    @staticmethod
    def path(provider_id):
        if not isinstance(provider_id, str) or not LIVE_ORDER.fullmatch(provider_id):
            raise PixError('Unrecognized production order')
        return '/v1/orders/' + provider_id

    def get(self, provider_id):
        return self._request(self.path(provider_id))

    def create(self, identifier, cents, email):
        if not self.accept_new or not 0 < cents <= self.max_cents or not valid_email(email):
            raise PixError('Production checkout not enabled for this request')
        amount = f'{Decimal(cents)/100:.2f}'
        data = self._request('/v1/orders', {
            'type':'online', 'processing_mode':'automatic', 'external_reference':identifier,
            'total_amount':amount, 'payer':{'email':email},
            'transactions':{'payments':[{'amount':amount, 'expiration_time':'PT30M',
                                         'payment_method':{'id':'pix','type':'bank_transfer'}}]},
        }, identifier)
        # A successful POST may not carry all identity fields. Verify an independent
        # GET before exposing a payable QR; never repeat an ambiguous create POST.
        try:
            oid = data['id']
        except (KeyError, TypeError):
            raise PixError('Provider order identity missing') from None
        return self.get(oid)

    def find_reference(self, reference, started_at):
        # Only GET, and only an exact unique result is eligible for binding.
        start = datetime.fromisoformat(started_at)
        now = datetime.now(UTC)
        if start > now or now-start > timedelta(days=29):
            return None
        query = urlencode({'begin_date':(start-timedelta(minutes=5)).isoformat(),
                           'end_date':now.isoformat(), 'external_reference':str(UUID(reference)),
                           'type':'online', 'page':1, 'page_size':2})
        result = self._request('/v1/orders?' + query)
        try:
            if str(result['paging']['total']) != '1' or len(result['data']) != 1:
                return None
            row = result['data'][0]
            if row['external_reference'] != reference:
                return None
            oid = row['id']
            self.path(oid)
            return oid
        except (KeyError, TypeError, ValueError):
            raise PixError('Provider search could not be verified') from None

    def cancel(self, provider_id, reference):
        key = str(uuid5(NAMESPACE_URL, 'arena-live-cancel:' + reference))
        return self._request(self.path(provider_id) + '/cancel', {}, key)

    def refund(self, provider_id, reference):
        key = str(uuid5(NAMESPACE_URL, 'arena-live-full-refund:' + reference))
        return self._request(self.path(provider_id) + '/refund', {}, key)


def environment():
    """Only the pilot factory may opt in; test fixtures do not load this config."""
    mode = os.getenv('ARENA_MP_MODE', 'disabled')
    if mode == 'disabled':
        return None, None
    if mode != 'production':
        raise RuntimeError('Unrecognized ARENA_MP_MODE')
    secret = os.getenv('ARENA_MP_WEBHOOK_SECRET', '')
    if not secret or len(secret) > 512:
        raise RuntimeError('Production webhook secret required')
    gate = os.getenv('ARENA_MP_ACCEPT_NEW', '0')
    if gate not in ('0', '1'):
        raise RuntimeError('Invalid production checkout gate')
    provider = MercadoPagoProduction(os.getenv('ARENA_MP_ACCESS_TOKEN', ''),
                                     os.getenv('ARENA_MP_USER_ID', ''), os.getenv('ARENA_MP_APPLICATION_ID', ''),
                                     accept_new=gate == '1', max_cents=int(os.getenv('ARENA_MP_MAX_CENTS', '250')))
    return provider, secret


class LivePixService(PixService):
    table = 'pix_live'
    source = 'pix_live'

    def __init__(self, store, provider):
        self.live_identity = provider.identity
        self._notification_lock = Lock()
        self._notified = set()
        self._checked = {}
        self._searched = {}
        super().__init__(store, provider)
        # A previous sandbox database is not a production ledger.
        with store.connection() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pix_sandbox'").fetchone():
                if db.execute('SELECT 1 FROM pix_sandbox LIMIT 1').fetchone():
                    raise RuntimeError('Sandbox payments must remain isolated from production')

    def check_creation(self, row, email):
        if not self.provider.accept_new:
            raise PixError('Novas cobranças Pix temporariamente desativadas')
        if row['currency'] != 'BRL' or not 0 < row['price_cents'] <= self.provider.max_cents:
            raise PixError('Valor fora do limite atual de homologação Pix')
        if not valid_email(email):
            raise PixError('Informe um e-mail válido para gerar o Pix')
        if row['payment_hold'] or row['payment_source'] != 'unknown':
            raise PixError('Pedido já possui pagamento em conciliação')

    def create_provider(self, oid, cents, email):
        return self.provider.create(oid, cents, email)

    def expires(self, row):
        return min(payment_deadline(row['created_at']), datetime.fromisoformat(row['started_at']) + timedelta(minutes=30))

    def notification(self, provider_id):
        # Called only after HMAC validation. Do not trust the unsigned JSON body.
        # Bound work even if the provider resends a large number of events.
        with self._notification_lock:
            if len(self._notified) < 300:
                self._notified.add(provider_id)
        self._wake.set()

    def reconcile(self):
        # An authenticated event can recover a create whose response was lost.
        # Never bind a notification to an order without the stored local intent.
        with self._notification_lock:
            notified = self._notified
            self._notified = set()
        for provider_id in notified:
            try:
                with self.store.connection() as db:
                    row = db.execute('SELECT order_id,state FROM pix_live WHERE provider_id=?', (provider_id,)).fetchone()
                    unbound = db.execute("SELECT 1 FROM pix_live WHERE state IN ('creating','review') AND provider_id IS NULL LIMIT 1").fetchone()
                if row is None and unbound:
                    data = self.provider.get(provider_id)
                    ref = str(UUID(data['external_reference']))
                    if data['id'] != provider_id:
                        continue
                    with self.store.connection() as db:
                        intent = db.execute('SELECT state,provider_id FROM pix_live WHERE order_id=?', (ref,)).fetchone()
                    if intent and intent['state'] == 'creating':
                        # Create may still be in flight. Retry via later loop.
                        self.notification(provider_id)
                    elif intent and intent['state'] == 'review' and not intent['provider_id']:
                        self.apply(ref, data, recovery=True)
                elif row and row['state'] == 'approved':
                    self._checked.pop(row['order_id'], None)
            except (PixError, OSError, ValueError, KeyError, TypeError, sqlite3.IntegrityError):
                LOG.warning('Live Pix notification requires review')
        self.reconcile_unbound()
        super().reconcile()
        self.reconcile_delivered()

    def reconcile_unbound(self):
        # Recover after a lost POST or missed webhook, including after restart.
        # An empty/multiple result never clears the hold or triggers another POST.
        now = datetime.now(UTC).timestamp()
        with self.store.connection() as db:
            rows = db.execute("SELECT order_id,started_at FROM pix_live WHERE state='review' AND provider_id IS NULL ORDER BY started_at").fetchall()
        active = {r['order_id'] for r in rows}
        self._searched = {k:v for k,v in self._searched.items() if k in active}
        due = [r for r in rows if self._searched.get(r['order_id'],0)<=now]
        for row in due[:3]:
            self._searched[row['order_id']]=now+60
            try:
                found=self.provider.find_reference(row['order_id'],row['started_at'])
                if found:
                    self.bind_missing(row['order_id'],found)
            except (PixError, OSError, ValueError, sqlite3.IntegrityError):
                LOG.warning('Live Pix search requires review for %s',row['order_id'])

    def reconcile_delivered(self):
        # Re-check active paid orders so externally initiated full refunds revoke
        # future delivery authorizations. Existing presigned URLs expire normally.
        now = datetime.now(UTC)
        with self.store.connection() as db:
            rows = db.execute("""SELECT o.id,o.price_cents,p.provider_id,p.payment_id
                FROM pix_live p JOIN orders o ON p.order_id=o.id
                WHERE p.state='approved' AND o.payment_source='pix_live'
                AND (o.status IN ('paid','processing') OR (o.status='ready' AND o.ready_at>?))""",
                ((now-timedelta(hours=2)).isoformat(),)).fetchall()
        active = {r['id'] for r in rows}
        self._checked = {k:v for k,v in self._checked.items() if k in active}
        due = [r for r in rows if self._checked.get(r['id'], 0) <= now.timestamp()]
        for row in due[:10]:
            self._checked[row['id']] = now.timestamp()+60
            try:
                data = self.provider.get(row['provider_id'])
                if self.verify_refund(data,row['id'],row['price_cents'],row['provider_id'],row['payment_id']):
                    with self.store.connection() as db:
                        if db.execute("UPDATE orders SET status='failed',refund_state='confirmed',refund_at=? WHERE id=? AND payment_source='pix_live' AND status IN ('paid','processing','ready')", (now.isoformat(),row['id'])).rowcount:
                            self.store.event(db,row['id'],'refund_confirmed')
            except (PixError, OSError, sqlite3.IntegrityError):
                LOG.warning('Live Pix status recheck not verified for %s', row['id'])
