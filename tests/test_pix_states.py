"""Every documented charge state and API failure, with synthetic provider answers."""
from datetime import UTC, datetime, timedelta
from email.message import Message
import time
import urllib.error
import urllib.request

import pytest

import backend.pix_live as live
import backend.pix_sandbox as pix
from backend.orders import OrderStore, expire_pending
from backend.pix_live import LivePixService
from backend.pix_sandbox import PixError
from recorder.storage_manager import protected
from tests.test_pix_live import EMAIL, IDENTITY, OID, PID, Fake, order, payload  # noqa: F401


class Provider(Fake):
    """`states` overrides the four provider states; `failing` breaks chosen requests."""
    def __init__(self, ref, **kw):
        super().__init__(ref, accept_new=True, **kw)
        self.states, self.extra, self.paid, self.failing, self.found = None, {}, None, {}, 1

    def _request(self, path, body=None, key=None):
        kind = ('search' if '?' in path else 'create' if path == '/v1/orders' else path.rsplit('/', 1)[1]
                if path.endswith(('/refund', '/cancel')) else 'get')
        if kind in self.failing:
            self.calls.append((path, body, key))
            raise http(*self.failing[kind])
        if kind == 'search' and self.found != 1:
            self.calls.append((path, body, key))
            return {'data': [{}] * self.found, 'paging': {'total': str(self.found)}}
        data = super()._request(path, body, key)
        if kind == 'get' and self.states:
            data = payload(self.ref, 'closed')
            item = data['transactions']['payments'][0]
            data['status'], data['status_detail'], item['status'], item['status_detail'] = self.states
            data['transactions'] |= self.extra
            if self.paid:
                data['total_paid_amount'] = item['paid_amount'] = self.paid
        return data

    def count(self, kind):
        return len([p for p, _, _ in self.calls if (p == '/v1/orders' if kind == 'create' else p.endswith('/' + kind)
                    if kind in ('refund', 'cancel') else '?' in p if kind == 'search' else p == '/v1/orders/' + OID)])


def http(code, retry=None):
    if code is None:
        return PixError('timeout', kind='unavailable')
    return PixError('failed', kind=pix.error_kind(code), code=code, retry_after=retry)


@pytest.fixture
def setup(order):
    store, oid, token = order
    provider = Provider(str(oid))
    return store, oid, token, provider, LivePixService(store, provider)


def record(store):
    with store.connection() as db:
        return tuple(db.execute('SELECT status,payment_hold FROM orders').fetchone())


def check_row(store):
    with store.connection() as db:
        return dict(db.execute('SELECT * FROM payment_checks').fetchone())


def events(store):
    with store.connection() as db:
        return [r[0] for r in db.execute('SELECT event FROM order_events ORDER BY id')]


def health(store):
    with store.connection() as db:
        row = db.execute('SELECT kind FROM provider_health').fetchone()
    return row and row[0]


def sql(store, statement, *args):
    with store.connection() as db:
        db.execute(statement, args)


def soon(service):
    """Every waiting period has passed."""
    service._polled.clear(); service._checked.clear(); service._pause = (None, 0.0)
    service._searched = {k: (0, n) for k, (_, n) in service._searched.items()}
    sql(service.store, 'UPDATE orders SET refund_checked_at=NULL')


def paid(setup):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.state = 'paid'; service.reconcile()
    assert record(store) == ('paid', 0)


# --- charge states -----------------------------------------------------------

FAILED = ('failed', 'failed', 'failed')

@pytest.mark.parametrize('states,event,label', [
    ((*FAILED, 'processing_error'), 'payment_refused', 'refused'), ((*FAILED, 'high_risk'), 'payment_refused', 'refused'),
    (('expired',) * 4, 'payment_expired', 'expired'), (('canceled', 'expired', 'expired', 'expired'), 'payment_expired', 'expired'),
    (('canceled',) * 4, 'payment_expired', 'expired')])
def test_final_states_without_money_release_the_order_alone(setup, tmp_path, states, event, label):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.states = states
    assert protected(tmp_path, datetime.now(UTC))['court01']
    service.reconcile()
    assert record(store) == ('expired', 0) and events(store) == [event] and check_row(store)['outcome'] == label
    assert service.public(str(oid)).get('reason') == ('refused' if label == 'refused' else None)
    assert not protected(tmp_path, datetime.now(UTC))['court01']
    assert provider.count('create') == 1 and not provider.count('refund')


@pytest.mark.parametrize('states,extra,money,outcome', [
    (('processing', 'in_process') * 2, {}, None, 'analysis'), (('processing', 'in_review', 'in_review', 'in_review'), {}, None, 'analysis'),
    (('processing', 'in_process', 'processing', 'pending_review_manual'), {}, None, 'analysis'), (('created',) * 4, {}, None, 'analysis'),
    (('processed', 'partially_refunded') * 2, {'refunds': [{'id': 'R'}]}, '2.50', 'partial'),
    (('charged_back', 'in_process') * 2, {}, '2.50', 'disputed'), (('processed', 'accredited') * 2, {'chargebacks': [{'id': 'C'}]}, '2.50', 'disputed'),
    ((*FAILED, 'processing_error'), {}, '2.50', 'money'), (('something_new',) * 4, {}, None, 'unknown')])
def test_open_or_moved_money_never_releases_the_order(setup, tmp_path, states, extra, money, outcome):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL)
    provider.states, provider.extra, provider.paid = states, extra, money
    sql(store, 'UPDATE pix_live SET started_at=?', (datetime.now(UTC) - timedelta(days=3)).isoformat())
    service.reconcile()
    with store.connection() as db:
        assert expire_pending(db, datetime.now(UTC) + timedelta(days=3)) == 0  # maintenance
    assert record(store) == ('pending_payment', 1) and check_row(store)['outcome'] == outcome
    assert (check_row(store)['alert'] == outcome) is (outcome in pix.ALERTS)
    assert protected(tmp_path, datetime.now(UTC) + timedelta(days=3))['court01']
    provider.states = None; provider.state = 'paid'; soon(service); service.reconcile()
    assert record(store) == ('paid', 0) and check_row(store)['alert'] is None


def test_payment_returned_before_it_was_seen_closes_the_order(setup):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.state = 'refund'; service.reconcile()
    assert record(store) == ('expired', 0) and events(store) == ['payment_returned'] and not provider.count('refund')


# --- API failures ------------------------------------------------------------

@pytest.mark.parametrize('code,kind', [(400, 'invalid'), (401, 'auth'), (402, 'payment'), (403, 'auth'), (404, 'missing'), (409, 'conflict'),
                                       (423, 'conflict'), (429, 'limited'), (500, 'unavailable'), (503, 'unavailable'), (418, 'unavailable')])
def test_http_failures_are_told_apart_without_provider_text(monkeypatch, caplog, code, kind):
    headers = Message(); headers['Retry-After'] = '17'
    def refuse(*a, **k): raise urllib.error.HTTPError('https://private.example/secret', code, 'secret', headers, None)
    monkeypatch.setattr(urllib.request.OpenerDirector, 'open', refuse)
    provider = live.MercadoPagoProduction('APP_USR' + 'x' * 20, *IDENTITY)
    with pytest.raises(PixError) as caught:
        provider.get(OID)
    assert (caught.value.kind, caught.value.code, caught.value.retry_after) == (kind, code, 17)
    assert 'secret' not in str(caught.value) + caplog.text


def test_network_failure_has_an_unknown_outcome(monkeypatch):
    def refuse(*a, **k): raise TimeoutError
    monkeypatch.setattr(urllib.request.OpenerDirector, 'open', refuse)
    with pytest.raises(PixError) as caught:
        live.MercadoPagoProduction('APP_USR' + 'x' * 20, *IDENTITY).get(OID)
    assert caught.value.kind == 'unavailable' and caught.value.code is None


@pytest.mark.parametrize('value,seconds', [('5', 5), ('999999', 3600), ('Wed, 21 Oct 2026 07:28:00 GMT', None), ('-1', None), (None, None)])
def test_retry_after_is_bounded(value, seconds):
    assert pix.retry_after(value) == seconds


@pytest.mark.parametrize('code', [400, 401, 403])
def test_denied_creation_closes_after_two_spaced_empty_searches(setup, code):
    store, oid, token, provider, service = setup
    provider.failing, provider.found = {'create': (code,)}, 0
    with pytest.raises(PixError): service.start(oid, token, EMAIL)
    soon(service); service.reconcile()
    assert record(store) == ('pending_payment', 1) and provider.count('search') == 1
    service.reconcile()
    assert provider.count('search') == 1  # not repeated before a minute
    sql(store, 'UPDATE pix_live SET started_at=?', (datetime.now(UTC) - timedelta(minutes=2)).isoformat())
    soon(service); service.reconcile()
    assert record(store) == ('expired', 0) and events(store) == ['payment_not_created']
    assert service.public(str(oid))['reason'] == 'not_created'
    provider.failing = {}
    assert service.start(oid, token, EMAIL)['status'] == 'expired' and provider.count('create') == 1


@pytest.mark.parametrize('code', [None, 402, 404, 409, 423, 429, 500])
def test_uncertain_creation_is_never_closed_by_itself(setup, code):
    store, oid, token, provider, service = setup
    provider.failing, provider.found = {'create': (code,)}, 0
    with pytest.raises(PixError): service.start(oid, token, EMAIL)
    sql(store, 'UPDATE pix_live SET started_at=?', (datetime.now(UTC) - timedelta(days=3)).isoformat())
    for _ in range(6):
        soon(service); service.reconcile()
    assert record(store) == ('pending_payment', 1) and provider.count('create') == 1
    provider.failing, provider.found, provider.state = {}, 1, 'paid'  # the charge existed after all
    soon(service); service.reconcile()
    assert record(store) == ('paid', 0) and provider.count('create') == 1


def test_a_denied_get_after_a_created_charge_is_not_a_denied_creation(setup):
    store, oid, token, provider, service = setup
    provider.failing, provider.found = {'get': (403,)}, 0
    with pytest.raises(PixError): service.start(oid, token, EMAIL)
    sql(store, 'UPDATE pix_live SET started_at=?', (datetime.now(UTC) - timedelta(hours=1)).isoformat())
    for _ in range(4):
        soon(service); service.reconcile()
    assert record(store) == ('pending_payment', 1)


@pytest.mark.parametrize('found', [2])
def test_more_than_one_charge_never_closes_or_binds(setup, found):
    store, oid, token, provider, service = setup
    provider.failing, provider.found = {'create': (400,)}, found
    with pytest.raises(PixError): service.start(oid, token, EMAIL)
    sql(store, 'UPDATE pix_live SET started_at=?', (datetime.now(UTC) - timedelta(hours=1)).isoformat())
    for _ in range(4):
        soon(service); service.reconcile()
    assert record(store) == ('pending_payment', 1) and check_row(store)['outcome'] == 'ambiguous'


@pytest.mark.parametrize('code,wait', [(429, 90), (401, 60)])
def test_rate_limit_and_credential_pause_everything_then_resume(setup, code, wait):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL)
    provider.failing = {'get': (code, 90 if code == 429 else None)}
    service.reconcile()
    before = len(provider.calls)
    service.notification(OID)
    for _ in range(3):
        service._polled.clear(); service.reconcile(); service.reconcile_refunds()
    assert len(provider.calls) == before  # not even a notification breaks the pause
    assert wait <= service._pause[1] - time.monotonic() + 1 <= wait * 1.2 + 1
    assert health(store) == pix.error_kind(code) and record(store) == ('pending_payment', 1)
    provider.failing, provider.state, service._pause = {}, 'paid', (None, 0.0)
    service.reconcile()
    assert record(store) == ('paid', 0) and health(store) is None


def test_no_new_charge_is_attempted_while_paused(setup):
    store, oid, token, provider, service = setup
    service._pause = ('limited', time.monotonic() + 60)
    with pytest.raises(PixError, match='temporariamente'): service.start(oid, token, EMAIL)
    assert not provider.calls and record(store) == ('pending_payment', 0)
    service._pause = (None, 0.0)
    assert service.start(oid, token, EMAIL) and provider.count('create') == 1


def test_outage_waits_progressively_and_a_notification_resumes_at_once(setup):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.failing = {'get': (None,)}
    waits = []
    for _ in range(9):
        soon(service); service.reconcile()
        waits.append(max(0, service._pause[1] - time.monotonic()))
    assert waits[:2] == [0, 0] and 9 <= waits[2] <= 13 and waits[4] > waits[3] > waits[2] and max(waits) <= 145
    assert health(store) == 'unavailable' and record(store) == ('pending_payment', 1)
    provider.failing, provider.state = {}, 'paid'
    service.notification(OID); service.reconcile()
    assert record(store) == ('paid', 0) and health(store) is None


def test_one_forbidden_or_missing_charge_does_not_stop_the_others(setup):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL)
    for code in (403, 404, 409, 400):
        provider.failing = {'get': (code,)}
        service._failing = (None, 0); service._polled.clear(); service.reconcile()
        assert service.paused() is None and health(store) is None and record(store) == ('pending_payment', 1)
    assert check_row(store)['outcome'] == 'invalid'


def test_repeated_answers_are_asked_progressively_less(setup, monkeypatch):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.states = ('processing', 'in_process') * 2
    clock = [time.monotonic()]
    monkeypatch.setattr(pix.time, 'monotonic', lambda: clock[0])
    start = provider.count('get')
    for _ in range(6 * 60):  # one loop every 10 s, for an hour
        clock[0] += 10; service.reconcile()
    assert 6 <= provider.count('get') - start <= 12  # was 60
    provider.states, provider.state = None, 'paid'
    service.notification(OID); service.reconcile()
    assert record(store) == ('paid', 0)


def test_an_unreadable_answer_never_blocks_the_other_orders(setup, monkeypatch):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL)
    monkeypatch.setattr(service, 'verify', lambda *a: (_ for _ in ()).throw(RuntimeError('bug')))
    service.reconcile()
    assert record(store) == ('pending_payment', 1)


# --- notifications -----------------------------------------------------------

def test_duplicate_and_late_notifications_change_nothing_twice(setup):
    store, oid, token, provider, service = setup
    paid(setup)
    seen = provider.count('get')
    for _ in range(5): service.notification(OID)
    service.reconcile()
    assert provider.count('get') == seen + 1  # coalesced, and not repeated by the periodic pass
    assert record(store) == ('paid', 0) and events(store) == []


def test_closed_order_is_asked_again_only_by_a_notification(setup, tmp_path):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.states = (*FAILED, 'high_risk'); service.reconcile()
    seen = len(provider.calls)
    soon(service); service.reconcile()
    assert len(provider.calls) == seen
    service.notification(OID); service.reconcile()
    assert record(store) == ('expired', 0) and events(store) == ['payment_refused']
    provider.states, provider.state = None, 'paid'  # approval verified after the closing
    service.notification(OID); service.reconcile(); service.notification(OID); service.reconcile()
    assert record(store) == ('paid', 0) and events(store) == ['payment_refused', 'payment_late_approved']
    assert protected(tmp_path, datetime.now(UTC))['court01'] and store.claim()['id'] == str(oid)


def test_money_on_a_closed_order_protects_it_again(setup, tmp_path):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.states = (*FAILED, 'high_risk'); service.reconcile()
    provider.states, provider.paid = ('charged_back', 'in_process') * 2, '2.50'
    service.notification(OID); service.reconcile()
    assert record(store) == ('pending_payment', 1) and check_row(store)['alert'] == 'disputed'
    assert protected(tmp_path, datetime.now(UTC))['court01'] and store.claim() is None


def test_a_notification_without_answer_is_kept(setup):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.states = (*FAILED, 'high_risk'); service.reconcile()
    provider.states, provider.state, provider.failing = None, 'paid', {'get': (500,)}
    service.notification(OID); service.reconcile()
    assert record(store) == ('expired', 0)
    provider.failing = {}; service.reconcile()
    assert record(store) == ('paid', 0) and not service._kept


# --- refunds and disputes after delivery -------------------------------------

@pytest.mark.parametrize('states,extra,alert', [
    (('processed', 'partially_refunded') * 2, {'refunds': [{'id': 'R'}]}, 'partial'), (('charged_back', 'settled') * 2, {}, 'disputed')])
def test_delivered_order_shows_partial_refund_or_dispute_once(setup, states, extra, alert):
    store, oid, token, provider, service = setup
    paid(setup); store.claim(); store.finish(str(oid), True)
    provider.states, provider.extra, provider.paid = states, extra, '2.50'
    for _ in range(3): soon(service); service.reconcile()
    assert record(store) == ('ready', 0) and events(store) == ['payment_' + alert]
    assert check_row(store)['alert'] == alert and not provider.count('refund')
    # Days later only a notification asks again; the full refund settles the alert.
    sql(store, 'UPDATE orders SET ready_at=?', (datetime.now(UTC) - timedelta(days=5)).isoformat())
    seen = provider.count('get'); soon(service); service.reconcile(); assert provider.count('get') == seen
    provider.states, provider.state = None, 'refund'
    service.notification(OID); service.reconcile()
    assert record(store) == ('failed', 0) and check_row(store)['alert'] is None
    assert store.get(oid, token)['refund_state'] == 'confirmed' and events(store)[-1] == 'refund_confirmed'


@pytest.mark.parametrize('states,extra', [(('processed', 'partially_refunded') * 2, {'refunds': [{'id': 'R'}]}), (('charged_back', 'in_process') * 2, {})])
def test_automatic_refund_is_not_sent_over_another_movement(setup, states, extra):
    store, oid, token, provider, service = setup
    paid(setup); store.claim(); store.finish(str(oid), False)
    provider.states, provider.extra, provider.paid = states, extra, '2.50'
    service.reconcile_refunds()
    assert store.get(oid, token)['refund_state'] == 'review' and not provider.count('refund')


@pytest.mark.parametrize('code', [401, 429])
def test_refund_denied_without_execution_is_retried_with_the_same_key(setup, code):
    store, oid, token, provider, service = setup
    paid(setup); store.claim(); store.finish(str(oid), False)
    provider.failing = {'refund': (code,)}
    service.reconcile_refunds()
    assert store.get(oid, token)['refund_state'] == 'queued' and 'refund_postponed' in events(store)
    provider.failing = {}; soon(service); service.reconcile_refunds()
    assert store.get(oid, token)['refund_state'] == 'confirmed'
    assert len({key for path, _, key in provider.calls if path.endswith('/refund')}) == 1


def test_refund_always_denied_stops_and_waits_for_a_person(setup):
    store, oid, token, provider, service = setup
    paid(setup); store.claim(); store.finish(str(oid), False)
    provider.failing = {'refund': (403,)}
    for _ in range(12): soon(service); service.reconcile_refunds()
    assert provider.count('refund') == pix.REFUND_ATTEMPTS + 1 and store.get(oid, token)['refund_state'] == 'submitted'
    sql(store, "UPDATE order_events SET created_at=? WHERE event='refund_submitted'", (datetime.now(UTC) - pix.REFUND_ESCALATION).isoformat())
    soon(service); service.reconcile_refunds()
    assert store.get(oid, token)['refund_state'] == 'review'


@pytest.mark.parametrize('code', [None, 409, 500])
def test_uncertain_refund_is_never_sent_twice(setup, code):
    store, oid, token, provider, service = setup
    paid(setup); store.claim(); store.finish(str(oid), False)
    provider.failing = {'refund': (code,)}
    for _ in range(4): soon(service); service.reconcile_refunds()
    assert provider.count('refund') == 1 and store.get(oid, token)['refund_state'] == 'submitted'


# --- continuity --------------------------------------------------------------

def test_restart_after_an_outage_resumes_without_an_administrator(setup):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.failing = {'get': (401,)}; service.reconcile()
    assert health(store) == 'auth'
    provider.failing, provider.state = {}, 'paid'
    again = LivePixService(OrderStore(store.path), provider); again.recover()
    assert health(store) is None
    again.reconcile()
    assert record(store) == ('paid', 0) and provider.count('create') == 1


def test_nothing_private_is_stored_with_the_answers(setup):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL); provider.states = ('processing', 'in_process', 'processing', 'https://private')
    service.reconcile()
    assert check_row(store)['detail'] == 'processing/in_process/processing/?'
    text = str(check_row(store))
    assert not any(secret in text for secret in (EMAIL, str(token), '000201', 'ticket', 'APP_USR'))
