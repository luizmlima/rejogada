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
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, UUID, uuid5

from backend.pix_sandbox import PATIENCE, POLL_CAP_SECONDS, MercadoPagoSandbox, PixError, PixService, classify

LOG = logging.getLogger(__name__)
LIVE_ORDER = re.compile(r'ORD(?!TST)[A-Z0-9]{1,100}')
# The API requires payer.email, not an Arena account. Do not store it locally.
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", re.ASCII)


# A creation the provider denied is closed after this many verified empty searches,
# spaced by at least a minute. An unknown outcome also needs an administrator and a day.
EMPTY_SEARCHES = 2
UNKNOWN_CREATION = timedelta(hours=24)
DELIVERED_RECHECK = timedelta(hours=2)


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
        try:
            data = self._create(identifier, amount, email)
        except PixError as exc:
            # Denied before any charge exists. Everything else stays uncertain.
            exc.not_created = exc.code in (400, 401, 403)
            raise
        # A successful POST may not carry all identity fields. Verify an independent
        # GET before exposing a payable QR; never repeat an ambiguous create POST.
        try:
            oid = data['id']
        except (KeyError, TypeError):
            raise PixError('Provider order identity missing') from None
        return self.get(oid)

    def _create(self, identifier, amount, email):
        return self._request('/v1/orders', {
            'type':'online', 'processing_mode':'automatic', 'external_reference':identifier,
            'total_amount':amount, 'payer':{'email':email},
            'transactions':{'payments':[{'amount':amount, 'expiration_time':'PT30M',
                                         'payment_method':{'id':'pix','type':'bank_transfer'}}]},
        }, identifier)

    def find_reference(self, reference, started_at):
        return self.search_reference(reference, started_at)[1]

    def search_reference(self, reference, started_at):
        """(how many charges exist, the only one). None when it cannot be known."""
        # Only GET, and only an exact unique result is eligible for binding.
        start = datetime.fromisoformat(started_at)
        now = datetime.now(UTC)
        if start > now or now-start > timedelta(days=29):
            return None, None
        query = urlencode({'begin_date':(start-timedelta(minutes=5)).isoformat(),
                           'end_date':now.isoformat(), 'external_reference':str(UUID(reference)),
                           'type':'online', 'page':1, 'page_size':2})
        result = self._request('/v1/orders?' + query)
        try:
            total = int(result['paging']['total'])
            if total != len(result['data']) or total != 1:
                return total if total == len(result['data']) else None, None
            row = result['data'][0]
            if row['external_reference'] != reference:
                return None, None
            oid = row['id']
            self.path(oid)
            return 1, oid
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
        self._checked = {}
        self._searched = {}
        self._kept = {}  # notification -> attempts without an answer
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

    def notification(self, provider_id):
        # Called only after HMAC validation. Do not trust the unsigned JSON body.
        # Bound work even if the provider resends a large number of events.
        with self._state_lock:
            if len(self._notified) < 300:
                self._notified.add(provider_id)
            if self._pause[0] == 'unavailable':
                self._pause = (None, 0.0)  # the provider is alive; ask now
        self._wake.set()

    def keep_notification(self, provider_id, exc):
        """An event the provider could not answer yet is asked again, a few times."""
        if not isinstance(exc, PixError) or not (exc.kind in ('paused', 'limited', 'unavailable') or exc.code == 401):
            return
        tries = self._kept.get(provider_id, 0) + (exc.kind != 'paused')
        if tries <= 10 and len(self._kept) < 300:
            self._kept[provider_id] = tries
            with self._state_lock:
                self._notified.add(provider_id)
        else:
            self._kept.pop(provider_id, None)

    def reconcile(self):
        # An authenticated event can recover a create whose response was lost.
        # Never bind a notification to an order without the stored local intent.
        self.settle_interrupted()
        self.answer_requests()
        if self.paused():
            return  # pending notifications stay queued for the next allowed request
        notified = self._take_notified()
        # Buyers waiting on a confirmed event come before any periodic work.
        self.sweep(notified, only_priority=True)
        for provider_id in notified:
            try:
                with self.store.connection() as db:
                    row = db.execute('SELECT p.order_id,p.state,o.status FROM pix_live p JOIN orders o ON o.id=p.order_id WHERE p.provider_id=?', (provider_id,)).fetchone()
                    unbound = db.execute("SELECT 1 FROM pix_live WHERE state IN ('creating','review') AND provider_id IS NULL LIMIT 1").fetchone()
                if row is None and unbound:
                    data = self.ask('get', provider_id)
                    ref = str(UUID(data['external_reference']))
                    if data['id'] != provider_id:
                        continue
                    with self.store.connection() as db:
                        intent = db.execute('SELECT state,provider_id FROM pix_live WHERE order_id=?', (ref,)).fetchone()
                    if intent and intent['state'] == 'creating':
                        # Create may still be in flight. Retry via later loop.
                        self.notification(provider_id)
                    elif intent and intent['state'] == 'review' and not intent['provider_id']:
                        self.conclude(ref, data, recovery=True)
                elif row and row['state'] == 'approved':
                    if row['status'] != 'failed':  # the refund flow already follows those
                        self._checked[row['order_id']] = datetime.now(UTC).timestamp()+60
                        self.inspect_delivered(row['order_id'])
                elif row and row['status'] == 'expired':
                    # A closed order is asked again only when the provider itself calls.
                    self.conclude(row['order_id'], self.ask('get', provider_id))
                self._kept.pop(provider_id, None)
            except (PixError, OSError, ValueError, KeyError, TypeError, sqlite3.IntegrityError) as exc:
                self.keep_notification(provider_id, exc)
                LOG.warning('Live Pix notification requires review')
        self.reconcile_unbound()
        self.sweep(skip=notified)
        self.reconcile_delivered()

    def reconcile_unbound(self):
        # Recover after a lost POST or missed webhook, including after restart.
        # An empty/multiple result never clears the hold or triggers another POST.
        now = datetime.now(UTC).timestamp()
        with self.store.connection() as db:
            rows = db.execute("""SELECT p.order_id,p.started_at FROM pix_live p JOIN orders o ON o.id=p.order_id
                WHERE p.state='review' AND p.provider_id IS NULL AND o.status='pending_payment' ORDER BY p.started_at""").fetchall()
        active = {r['order_id'] for r in rows}
        self._searched = {k:v for k,v in self._searched.items() if k in active}
        due = [r for r in rows if self._searched.get(r['order_id'],(0,0))[0]<=now]
        for row in due[:3]:
            if self._interrupted() or self.paused():
                break
            times=self._searched.get(row['order_id'],(0,0))[1]
            self._searched[row['order_id']]=(now+min(POLL_CAP_SECONDS,60*2**max(0,min(times-PATIENCE,10))),times+1)
            try:
                self.search(row)
            except (PixError, OSError, ValueError, sqlite3.IntegrityError):
                LOG.warning('Live Pix search requires review for %s',row['order_id'])

    def search(self, row, *, manual=False):
        """Look for a charge whose creation was not confirmed. Never creates one."""
        oid = row['order_id']
        total, found = self.ask('search_reference', oid, row['started_at'], manual=manual)
        if found:
            return self.bind_missing(oid, found)
        if total != 0:
            self.record(oid, 'ambiguous')
            return 'ambiguous'
        with self.store.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("""INSERT INTO payment_checks(order_id,searches) VALUES (?,1)
                ON CONFLICT(order_id) DO UPDATE SET searches=searches+1""", (oid,))
            check = db.execute('SELECT rejected,searches FROM payment_checks WHERE order_id=?', (oid,)).fetchone()
            age = datetime.now(UTC) - datetime.fromisoformat(row['started_at'])
            # Nobody ever received a payable code here. Even so, only an explicit denial
            # closes the order by itself; a lost answer waits for the administrator.
            denied = check['rejected'] and age >= timedelta(minutes=1)
            unknown = manual and age >= UNKNOWN_CREATION
            closed = (check['searches'] >= EMPTY_SEARCHES and (denied or unknown)
                      and db.execute("""UPDATE orders SET status='expired',payment_hold=0 WHERE id=? AND status='pending_payment'
                          AND id IN (SELECT order_id FROM pix_live WHERE state='review' AND provider_id IS NULL)""", (oid,)).rowcount)
            if closed:
                self.store.event(db, oid, 'payment_not_created')
        self.record(oid, 'not_created' if closed else 'not_found')
        return 'not_created' if closed else 'not_found'

    def answer_requests(self):
        """Consultations requested in the panel, which holds no provider credential.

        One GET each, through the same verified transitions as the automatic pass.
        Never charges, cancels, refunds or accepts a status from the administrator.
        """
        with self.store.connection() as db:
            rows = db.execute("""SELECT c.order_id,o.status,o.price_cents,o.refund_state,p.state,p.provider_id,p.payment_id,p.started_at
                FROM payment_checks c JOIN orders o ON o.id=c.order_id JOIN pix_live p ON p.order_id=c.order_id
                WHERE c.requested_at IS NOT NULL AND (c.answered_at IS NULL OR c.answered_at<c.requested_at)
                ORDER BY c.requested_at LIMIT 3""").fetchall()
        for row in rows:
            oid = row['order_id']
            try:
                if row['state'] == 'creating':
                    answer = 'creating'
                elif not row['provider_id']:
                    answer = self.search(row, manual=True) if row['status'] == 'pending_payment' else 'not_created'
                elif row['state'] == 'approved':
                    answer = self.inspect_delivered(oid, manual=True)
                else:
                    answer = self.conclude(oid, self.ask('get', row['provider_id'], manual=True)) or 'unverified'
            except PixError as exc:
                answer = self.paused() or 'unavailable' if exc.kind == 'paused' else exc.kind
            except Exception as exc:
                LOG.warning('Requested Pix check failed for %s (%s)', oid, type(exc).__name__)
                answer = 'unverified'
            with self.store.connection() as db:
                db.execute('UPDATE payment_checks SET answer=?,answered_at=? WHERE order_id=?', (answer, datetime.now(UTC).isoformat(), oid))
                self.store.event(db, oid, 'payment_check_' + answer)

    def inspect_delivered(self, oid, *, manual=False):
        """Compare one approved charge with the provider. Only a full refund, verified
        item by item, ends a delivery; the rest is for the administrator to see."""
        with self.store.connection() as db:
            row = db.execute("""SELECT o.price_cents,o.refund_state,p.provider_id,p.payment_id FROM orders o
                JOIN pix_live p ON p.order_id=o.id WHERE o.id=? AND p.state='approved'""", (oid,)).fetchone()
        data = self.ask('get', row['provider_id'], manual=manual)
        identity = (data, oid, row['price_cents'], row['provider_id'], row['payment_id'])
        refunded = self.verify_refund(*identity)
        try:
            outcome = classify(data, self.verify(*identity)[2], refunded)
        except PixError:
            self.record(oid, 'unverified')
            raise
        if refunded:
            now = datetime.now(UTC).isoformat()
            with self.store.connection() as db:
                if db.execute("""UPDATE orders SET status='failed',refund_state='confirmed',refund_at=? WHERE id=? AND payment_source='pix_live'
                        AND (status IN ('paid','processing','ready') OR (status='failed' AND refund_state IN ('queued','submitted','review')))""", (now, oid)).rowcount:
                    self.store.event(db, oid, 'refund_confirmed')
        self.record(oid, outcome, data)
        return outcome

    def reconcile_delivered(self):
        # Re-check active paid orders so externally initiated full refunds revoke
        # future delivery authorizations. Existing presigned URLs expire normally.
        now = datetime.now(UTC)
        with self.store.connection() as db:
            rows = db.execute("""SELECT o.id
                FROM pix_live p JOIN orders o ON p.order_id=o.id
                WHERE p.state='approved' AND o.payment_source='pix_live'
                AND (o.status IN ('paid','processing') OR (o.status='ready' AND o.ready_at>?))""",
                ((now-DELIVERED_RECHECK).isoformat(),)).fetchall()
        active = {r['id'] for r in rows}
        self._checked = {k:v for k,v in self._checked.items() if k in active}
        due = [r for r in rows if self._checked.get(r['id'], 0) <= now.timestamp()]
        for row in due[:10]:
            if self._interrupted() or self.paused():
                break
            self._checked[row['id']] = now.timestamp()+60
            try:
                self.inspect_delivered(row['id'])
            except (PixError, OSError, sqlite3.IntegrityError):
                LOG.warning('Live Pix status recheck not verified for %s', row['id'])
