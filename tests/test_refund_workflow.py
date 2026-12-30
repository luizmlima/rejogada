from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from backend.orders import OrderStore
from backend.admin_server import create_admin_app
from backend.admin_auth import provision
from backend.pix_sandbox import PixService, PixError, verified_full_refund, MARKER, MARKER_TEXT
from recorder.storage_manager import protected


def new_order(store):
    now = datetime.now(UTC)
    token = uuid4()
    data = {'court':'court01','mode':'replay','delivery':'combined',
            'ranges':[{'start':(now-timedelta(days=1)).isoformat(), 'end':(now-timedelta(days=1)+timedelta(minutes=10)).isoformat()}]}
    order = store.create(token, data, {'duration_seconds':600,'price_cents':5000,'currency':'BRL'})
    return UUID(order['id']), token


def fail_three(store):
    for i in range(3):
        row = store.claim()
        assert row is not None
        store.retry_export(row['id'])
        with store.connection() as db:
            db.execute('UPDATE orders SET export_retry_at=NULL WHERE id=?', (row['id'],))


def test_simulated_refund_after_three_failures(tmp_path):
    store = OrderStore(tmp_path/'database'/'orders.sqlite3')
    oid, token = new_order(store)
    store.mark_test_paid(oid,token)
    fail_three(store)
    order = store.get(oid, token)
    assert order['status']=='failed' and order['refund_state']=='simulated' and order['refund_at']
    assert not protected(tmp_path, datetime.now(UTC))['court01']
    assert store.ready(oid) is None
    assert store.mark_test_paid(oid,token)['status']=='failed'
    with store.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM order_events WHERE event='refund_simulated'").fetchone()[0]==1


class Provider:
    def __init__(self, oid, ambiguous=False):
        self.oid = str(oid)
        self.calls = 0
        self.refunded = False
        self.ambiguous = ambiguous

    def get(self, provider_id):
        assert provider_id=='ORDTST123'
        status, detail = ('refunded','refunded') if self.refunded else ('processed','accredited')
        data = {'id':provider_id,'external_reference':self.oid,'type':'online','country_code':'BRA','total_amount':'50.00',
                'status':status,'status_detail':detail,'transactions':{'payments':[{'id':'PAY123','amount':'50.00',
                'status':status,'status_detail':detail,'payment_method':{'id':'pix','type':'bank_transfer'}}]}}
        if self.refunded:
            data['transactions']['refunds']=[{'id':'REF123','transaction_id':'PAY123','amount':'50.00','status':'processed'}]
        return data

    def refund(self, provider_id, reference):
        assert provider_id=='ORDTST123' and reference==self.oid
        self.calls += 1
        self.refunded = True
        if self.ambiguous:
            raise PixError('timeout after submission')
        return self.get(provider_id)


def pix_setup(tmp_path, ambiguous=False):
    storage=tmp_path/'.arena-pix-test-refund';storage.mkdir(mode=0o700);(storage/MARKER).write_text(MARKER_TEXT)
    store=OrderStore(storage/'database'/'orders.sqlite3')
    oid, token=new_order(store)
    provider=Provider(oid, ambiguous)
    service=PixService(store,provider)
    with store.connection() as db:
        db.execute("INSERT INTO pix_sandbox(order_id,provider_id,payment_id,state,started_at) VALUES (?,?,?,'approved',?)", (str(oid),'ORDTST123','PAY123',datetime.now(UTC).isoformat()))
        db.execute("UPDATE orders SET status='paid',payment_source='pix_sandbox' WHERE id=?", (str(oid),))
    fail_three(store)
    return storage,store,oid,token,provider,service


@pytest.mark.parametrize('ambiguous',[False,True])
def test_refund_confirmed_only_by_get_and_no_duplicate(tmp_path, ambiguous):
    storage,store,oid,token,provider,service=pix_setup(tmp_path, ambiguous)
    assert store.get(oid,token)['refund_state']=='queued'
    assert protected(storage,datetime.now(UTC))['court01']
    service.reconcile_refunds()
    if ambiguous:
        assert store.get(oid,token)['refund_state']=='submitted'
        assert protected(storage,datetime.now(UTC))['court01']
        # Simulate restart and elapsed cooldown.
        with store.connection() as db: db.execute('UPDATE orders SET refund_checked_at=NULL')
        PixService(store,provider).reconcile_refunds()
    assert store.get(oid,token)['refund_state']=='confirmed'
    assert not protected(storage,datetime.now(UTC))['court01']
    service.reconcile_refunds()
    assert provider.calls==1


@pytest.mark.parametrize('change',[
    lambda d:d.update(external_reference='wrong'),
    lambda d:d.update(live_mode=True),
    lambda d:d['transactions']['refunds'][0].update(amount='49.99'),
    lambda d:d['transactions']['refunds'][0].update(transaction_id='PAYwrong'),
    lambda d:d['transactions']['refunds'][0].update(status='pending'),
    lambda d:d['transactions']['refunds'].append(d['transactions']['refunds'][0].copy()),
])
def test_invalid_refund_proof(change):
    oid=uuid4();provider=Provider(oid);provider.refunded=True
    data=provider.get('ORDTST123');change(data)
    assert not verified_full_refund(data,str(oid),5000,'ORDTST123','PAY123')


def test_admin_requeue_only_legacy_and_authenticated(tmp_path):
    store=OrderStore(tmp_path/'database'/'orders.sqlite3')
    oid, token=new_order(store)
    with store.connection() as db:
        db.execute("UPDATE orders SET status='failed' WHERE id=?",(str(oid),))
    provision(tmp_path,'test-local-password-1234')
    client=TestClient(create_admin_app(tmp_path, testing=True))
    origin={'Origin':'http://testserver'}
    path=f'/api/admin/orders/{oid}'
    assert client.post(path+'/requeue',headers=origin).status_code==401
    assert client.post('/api/admin/login',headers=origin,json={'password':'test-local-password-1234'}).status_code==200
    assert client.post(path+'/requeue').status_code==403
    detail=client.get(path).json()
    assert detail['can_requeue'] and str(token) not in str(detail)
    assert client.post(path+'/requeue',headers=origin).status_code==200
    assert client.post(path+'/requeue',headers=origin).status_code==409
    assert client.get(path).json()['events'][0]['event']=='admin_requeue'
    assert store.get(oid,token)['status']=='paid'
    fail_three(store)
    assert client.post(path+'/requeue',headers=origin).status_code==409
    assert client.get('/api/admin/overview').json()['refunds']['pending_review']==1


def test_refunded_order_cannot_be_requeued(tmp_path):
    store=OrderStore(tmp_path/'database'/'orders.sqlite3')
    oid, token=new_order(store)
    store.mark_test_paid(oid,token);fail_three(store)
    from backend.orders import OrderConflict
    with pytest.raises(OrderConflict):store.admin_requeue(oid)
