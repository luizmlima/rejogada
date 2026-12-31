"""Refused charges must release the order; anything with money must not."""
from datetime import UTC, datetime, timedelta

import pytest

from backend.fulfillment import worker_lease
from backend.pix_live import LivePixService
from backend.pix_live_settle import settle
from backend.pix_sandbox import verified
from tests.test_pix_live import EMAIL, IDENTITY, OID, PID, Fake, order, payload  # noqa: F401


class Refused(Fake):
    states = ('failed', 'failed', 'failed', 'high_risk')

    def get(self, provider_id):
        if self.state != 'refused':
            return super().get(provider_id)
        self.calls.append((self.path(provider_id), None, None))
        return refused(self.ref, self.states)


def refused(ref, states=Refused.states):
    data = payload(ref, 'closed')
    data['status'], data['status_detail'], payment = *states[:2], data['transactions']['payments'][0]
    payment['status'], payment['status_detail'] = states[2:]
    return data


def conclude(data):
    return verified(data, 'ref', 250, OID, PID, live_identity=IDENTITY)[2]


@pytest.mark.parametrize('states', [
    ('failed', 'failed', 'failed', 'high_risk'), ('failed', 'failed', 'failed', 'failed'), ('failed', 'failed', 'failed', 'rejected_by_issuer'),
    ('expired', 'expired', 'expired', 'expired'), ('failed', 'expired', 'expired', 'expired'), ('canceled', 'expired', 'expired', 'expired')])
def test_final_states_without_money_close_the_order(states):
    assert conclude(refused('ref', states)) == 'closed'
    without = refused('ref', states)
    del without['total_paid_amount'], without['transactions']['payments'][0]['paid_amount']
    assert conclude(without) == 'closed'


@pytest.mark.parametrize('mutate', [
    lambda d: d.update(total_paid_amount='2.50'), lambda d: d['transactions']['payments'][0].update(paid_amount='0.01'),
    lambda d: d['transactions'].update(refunds=[{'id': 'x'}]), lambda d: d['transactions'].update(chargebacks=[{'id': 'x'}]),
    lambda d: d.update(status='processing', status_detail='in_process'), lambda d: d.update(status='charged_back'),
    lambda d: d['transactions']['payments'][0].update(status='processed', status_detail='accredited'),
    lambda d: d['transactions']['payments'][0].update(status='processing', status_detail='in_review')])
def test_money_disputes_or_disagreement_stay_in_review(mutate):
    data = refused('ref')
    mutate(data)
    assert conclude(data) == 'review'


def test_the_sandbox_rules_do_not_change():
    from tests.test_pix_sandbox import canceled_payload
    data = canceled_payload('ref')
    for item in (data, data['transactions']['payments'][0]):
        item.update(status='failed', status_detail='failed')
    assert verified(data, 'ref', 5000)[2] == 'review'


@pytest.fixture
def stuck(order):
    """The order as found in production: charge bound, in review, held for two days."""
    store, oid, token = order
    provider = Refused(str(oid), accept_new=True)
    LivePixService(store, provider).start(oid, token, EMAIL)
    provider.state = 'refused'
    with store.connection() as db:
        db.execute("UPDATE pix_live SET state='review',started_at=?", ((datetime.now(UTC) - timedelta(days=2)).isoformat(),))
    provider.calls.clear()
    return store, oid, token, provider


def records(store):
    with store.connection() as db:
        return tuple(db.execute('SELECT o.status,o.payment_hold,o.payment_source,o.refund_state,p.state,p.provider_id FROM orders o JOIN pix_live p ON p.order_id=o.id').fetchone())


def test_the_automatic_reconciliation_releases_a_refused_order_with_one_get(stuck):
    store, _, _, provider = stuck
    LivePixService(store, provider).reconcile()
    assert records(store) == ('expired', 0, 'unknown', 'none', 'review', OID)
    assert provider.calls == [('/v1/orders/' + OID, None, None)]  # no charge, cancellation or refund


def test_a_state_without_a_rule_is_logged_without_private_data(stuck, caplog):
    store, oid, _, provider = stuck
    provider.states = ('processing', 'in_process', 'processing', 'https://private')
    LivePixService(store, provider).reconcile()
    assert records(store)[:2] == ('pending_payment', 1)
    assert f'Pix kept in review for {oid}: processing/in_process/processing/?' in caplog.text and 'private' not in caplog.text


def test_consulting_changes_nothing_and_applying_uses_only_get(stuck, capsys):
    store, oid, _, provider = stuck
    storage, before = store.path.parent.parent, records(store)
    settle(storage, provider, str(oid), OID)
    assert records(store) == before and 'nada foi alterado' in capsys.readouterr().out
    settle(storage, provider, str(oid), OID, apply=True)
    assert records(store)[:2] == ('expired', 0) and all(body is None for _, body, _ in provider.calls)
    output = capsys.readouterr().out
    assert 'failed/high_risk' in output and not any(text in output for text in ('APP_USR', '000201', 'ticket', EMAIL))
    settle(storage, provider, str(oid), OID, apply=True)
    assert 'não está mais aguardando' in capsys.readouterr().out


def test_applying_follows_the_provider_even_when_it_was_paid(stuck):
    store, oid, _, provider = stuck
    provider.state = 'paid'
    settle(store.path.parent.parent, provider, str(oid), OID, apply=True)
    assert records(store)[:3] == ('paid', 0, 'pix_live')


def test_an_unbound_order_is_bound_only_to_its_own_charge(stuck):
    store, oid, _, provider = stuck
    with store.connection() as db:
        db.execute('UPDATE pix_live SET provider_id=NULL,payment_id=NULL')
    provider.ref = 'another-order'
    with pytest.raises(SystemExit):
        settle(store.path.parent.parent, provider, str(oid), OID, apply=True)
    assert records(store)[:2] == ('pending_payment', 1)
    provider.ref = str(oid)
    settle(store.path.parent.parent, provider, str(oid), OID, apply=True)
    assert records(store)[:2] == ('expired', 0)


def test_nothing_is_applied_with_the_api_running_or_to_another_charge(stuck):
    store, oid, _, provider = stuck
    storage, before = store.path.parent.parent, records(store)
    with worker_lease(storage), pytest.raises(SystemExit, match='Pare a arena-api'):
        settle(storage, provider, str(oid), OID, apply=True)
    with pytest.raises(SystemExit, match='outra cobrança'):
        settle(storage, provider, str(oid), 'ORD01OTHER', apply=True)
    assert records(store) == before
