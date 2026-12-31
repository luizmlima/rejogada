"""The panel asks; only the API, with the credential, consults and decides."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from backend.admin import snapshot
from backend.pix_sandbox import PixError
from tests.test_admin import AUTH, admin, login
from tests.test_pix_live import EMAIL, OID, order  # noqa: F401
from tests.test_pix_states import FAILED, check_row, events, paid, record, setup, soon, sql  # noqa: F401


@pytest.fixture
def panel(setup, tmp_path):
    client = admin(tmp_path)
    assert login(client).status_code == 200
    return client


def ask(client, oid):
    return client.post(f'/api/admin/orders/{oid}/check-payment', headers=AUTH)


def view(client, oid):
    return client.get(f'/api/admin/orders/{oid}').json()


def held(setup):
    store, oid, token, provider, service = setup
    service.start(oid, token, EMAIL)
    sql(store, "UPDATE pix_live SET state='review'")
    return store, oid, provider, service


@pytest.mark.parametrize('states,state,answer,result', [
    ((*FAILED, 'processing_error'), None, 'refused', ('expired', 0)), (None, 'paid', 'approved', ('paid', 0)),
    (None, 'closed', 'expired', ('expired', 0)), (('processing', 'in_process') * 2, None, 'analysis', ('pending_payment', 1)),
    (None, 'pending', 'pending', ('pending_payment', 1)), (None, 'refund', 'refunded', ('expired', 0))])
def test_the_answer_comes_from_one_verified_get(setup, panel, states, state, answer, result):
    store, oid, provider, service = held(setup)
    provider.states, provider.state = states, state or 'pending'
    provider.calls.clear()
    assert view(panel, oid)['payment']['can_check']
    assert ask(panel, oid).status_code == 202
    assert view(panel, oid)['payment']['waiting'] and not provider.calls  # the panel never calls the provider
    service.answer_requests()
    assert [body for _, body, _ in provider.calls] == [None] and record(store) == result
    seen = view(panel, oid)
    assert (seen['payment']['answer'], seen['payment']['waiting']) == (answer, False)
    assert events(store)[0] == 'admin_payment_check' and events(store)[-1] == 'payment_check_' + answer
    assert not any(secret in str(seen) for secret in (EMAIL, '000201', 'ticket', 'APP_USR'))


@pytest.mark.parametrize('code,answer', [(401, 'auth'), (404, 'missing'), (429, 'limited'), (500, 'unavailable'), (None, 'unavailable')])
def test_failures_are_explained_and_change_nothing(setup, panel, code, answer):
    store, oid, provider, service = held(setup)
    provider.failing = {'get': (code,)}
    ask(panel, oid); service.answer_requests()
    assert view(panel, oid)['payment']['answer'] == answer and record(store) == ('pending_payment', 1)


def test_the_request_respects_a_rate_limit_but_may_probe_a_credential(setup, panel):
    store, oid, provider, service = held(setup)
    provider.failing = {'get': (429,)}; service.reconcile(); seen = len(provider.calls)
    ask(panel, oid); service.reconcile()
    assert len(provider.calls) == seen and view(panel, oid)['payment']['answer'] == 'limited'
    provider.failing = {'get': (401,)}; soon(service); service._polled.clear(); service.reconcile()
    assert service.paused() == 'auth'
    provider.failing, provider.state = {}, 'paid'
    sql(store, 'UPDATE payment_checks SET requested_at=?,answered_at=NULL', datetime.now(UTC).isoformat())
    service.reconcile()
    assert record(store) == ('paid', 0) and service.paused() is None


def test_one_request_at_a_time_and_a_minimum_interval(setup, panel):
    store, oid, provider, service = held(setup)
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: ask(panel, oid), range(4)))
    assert codes == [202, 409, 409, 409] and events(store) == ['admin_payment_check']
    service.answer_requests(); service.answer_requests()
    assert events(store).count('payment_check_pending') == 1
    refused = ask(panel, oid)
    assert refused.status_code == 429 and 1 <= int(refused.headers['Retry-After']) <= 30 and 'Aguarde' in refused.json()['detail']
    old = (datetime.now(UTC) - timedelta(seconds=31)).isoformat()
    sql(store, 'UPDATE payment_checks SET requested_at=?,answered_at=?', old, old)
    assert ask(panel, oid).status_code == 202
    # Not answered: the API was off. Two minutes later it may be asked again.
    sql(store, 'UPDATE payment_checks SET requested_at=?,answered_at=NULL', (datetime.now(UTC) - timedelta(minutes=3)).isoformat())
    assert not view(panel, oid)['payment']['waiting'] and ask(panel, oid).status_code == 202


def test_requests_are_limited_across_orders(setup, panel):
    store, oid, provider, service = held(setup)
    with store.connection() as db:
        db.executemany('INSERT INTO payment_checks(order_id,requested_at) VALUES (?,?)', [(str(uuid4()), datetime.now(UTC).isoformat()) for _ in range(10)])
    assert ask(panel, oid).status_code == 429 and events(store) == []


def test_the_route_needs_session_origin_and_an_unsettled_order(setup, panel):
    store, oid, token, provider, service = setup
    panel.post('/api/admin/logout', headers=AUTH)
    assert ask(panel, oid).status_code == 401
    login(panel)
    assert panel.post(f'/api/admin/orders/{oid}/check-payment').status_code == 403
    assert ask(panel, uuid4()).status_code == 404
    assert ask(panel, oid).status_code == 409  # no charge yet
    paid(setup)
    assert ask(panel, oid).status_code == 409 and not view(panel, oid)['payment']['can_check']
    # The administrator cannot send a state, and no such route exists.
    assert panel.post(f'/api/admin/orders/{oid}/mark-paid', headers=AUTH).status_code == 404


def test_a_lost_creation_is_closed_only_by_the_administrator_after_a_day(setup, panel):
    store, oid, token, provider, service = setup
    provider.failing, provider.found = {'create': (None,)}, 0
    with pytest.raises(PixError): service.start(oid, token, EMAIL)
    provider.failing = {}
    soon(service); service.reconcile(); soon(service); service.reconcile()
    ask(panel, oid); service.answer_requests()
    assert view(panel, oid)['payment']['answer'] == 'not_found' and record(store) == ('pending_payment', 1)
    old = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    sql(store, 'UPDATE pix_live SET started_at=?', old)
    soon(service); service.reconcile()
    assert record(store) == ('pending_payment', 1)
    sql(store, 'UPDATE payment_checks SET requested_at=?,answered_at=?', old, old)
    ask(panel, oid); service.answer_requests()
    assert view(panel, oid)['payment']['answer'] == 'not_created' and record(store) == ('expired', 0)
    assert provider.count('create') == 1


def test_consulting_a_failed_order_never_refunds(setup, panel):
    store, oid, token, provider, service = setup
    paid(setup); store.claim(); store.finish(str(oid), False)
    ask(panel, oid); service.answer_requests()
    assert view(panel, oid)['payment']['answer'] == 'approved' and not provider.count('refund')
    provider.state = 'refund'
    old = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    sql(store, 'UPDATE payment_checks SET requested_at=?,answered_at=?', old, old)
    ask(panel, oid); service.answer_requests()
    seen = view(panel, oid)
    assert seen['refund_state'] == 'confirmed' and seen['payment']['label'] == 'refunded' and not provider.count('refund')


def test_provider_and_dispute_alerts_reach_the_first_screen(setup, panel, tmp_path):
    store, oid, token, provider, service = setup
    paid(setup); store.claim(); store.finish(str(oid), True)
    provider.states, provider.paid = ('charged_back', 'in_process') * 2, '2.50'
    soon(service); service.reconcile()
    data = snapshot(tmp_path, store, 10)
    assert data['payment_provider'] is None and data['attention']['action_required'] == 1
    assert data['attention']['items'][0]['state'] == 'disputed'
    listed = panel.get('/api/admin/orders').json()['orders'][0]
    assert listed['payment_label'] == 'disputed' and listed['status'] == 'ready'
    assert view(panel, oid)['payment']['can_check']
    provider.failing = {'get': (401,)}; soon(service); service.reconcile()
    data = snapshot(tmp_path, store, 10)
    assert data['payment_provider']['kind'] == 'auth' and set(data['payment_provider']) == {'kind', 'since', 'last_at'}
    assert data['attention']['total'] == 1  # an alert outlives a later failure


@pytest.mark.parametrize('states,state,label', [((*FAILED, 'high_risk'), None, 'refused'), (None, 'closed', 'closed'),
    (('processing', 'in_process') * 2, None, 'analysis'), (('something_new',) * 4, None, 'reconcile'), (None, 'refund', 'refunded')])
def test_each_payment_situation_has_its_own_label(setup, panel, states, state, label):
    store, oid, provider, service = held(setup)
    provider.states, provider.state = states, state or 'pending'
    service.reconcile()
    assert panel.get('/api/admin/orders').json()['orders'][0]['payment_label'] == label
