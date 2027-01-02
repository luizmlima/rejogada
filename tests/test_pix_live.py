"""Production-shaped fixtures, never calls the real provider or needs credentials."""
from datetime import UTC, datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import hmac
import time
from uuid import UUID, uuid4

from aceite import accepted, approved
import pytest
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.orders import OrderStore
from backend.pix_live import MercadoPagoProduction, LivePixService, environment
from backend.pix_sandbox import PixError, verified, MARKER, MARKER_TEXT
from backend.pix_webhook import valid_signature

IDENTITY = ('12345','67890')
OID = 'ORD01J49MMW3SSBK5PSV3DFR32959'
PID = 'PAY01J67CQQH5904WDBVZEM4JMEP3'
EMAIL = 'buyer@example.com'
SECRET = 'synthetic-signature-secret'


def payload(ref, state='pending'):
    status, detail = {'pending':('action_required','waiting_transfer'), 'paid':('processed','accredited'),
                      'closed':('canceled','canceled'), 'refund':('refunded','refunded')}[state]
    paid = '2.50' if state in ('paid','refund') else '0.00'
    result = {'id':OID,'external_reference':ref,'country_code':'BRA','type':'online','currency_id':'BRL',
              'user_id':IDENTITY[0],'integration_data':{'application_id':IDENTITY[1]},'total_amount':'2.50',
              'total_paid_amount':paid,'status':status,'status_detail':detail,
              'transactions':{'payments':[{'id':PID,'amount':'2.50','paid_amount':paid,'status':status,'status_detail':detail,
                  'payment_method':{'id':'pix','type':'bank_transfer','qr_code':'000201synthetic',
                      'ticket_url':'https://www.mercadopago.com.br/payments/example/ticket'}}]}}
    if state=='refund':
        result['transactions']['refunds']=[{'id':'REF123','transaction_id':PID,'amount':'2.50','status':'processed'}]
    return result


class Fake(MercadoPagoProduction):
    def __init__(self, ref, **kw):
        super().__init__('APP_USR'+'x'*20,*IDENTITY, **kw)
        self.ref=ref
        self.state='pending'
        self.calls=[]
        self.ambiguous=False
        self.creation_ambiguous=False
    def _request(self,path,body=None,key=None):
        self.calls.append((path,body,key))
        if path.startswith('/v1/orders?'):
            return {'data':[{'id':OID,'external_reference':self.ref}], 'paging':{'total':'1'}}
        if path=='/v1/orders':
            assert key==self.ref
            assert body['payer']=={'email':EMAIL}
            assert body['total_amount']=='2.50'
            assert body['transactions']['payments'][0]['expiration_time']=='PT30M'
            if self.creation_ambiguous:
                raise PixError('lost response')
            return {'id':OID}
        if path.endswith('/refund'):
            self.state='refund'
            if self.ambiguous:
                raise PixError('lost response')
        if path.endswith('/cancel'):
            self.state='closed'
        assert path.startswith('/v1/orders/'+OID)
        return payload(self.ref,self.state)


@pytest.fixture
def order(tmp_path, monkeypatch):
    monkeypatch.setattr('backend.pix_sandbox.payment_deadline',lambda _:datetime.now(UTC)+timedelta(hours=1))
    store=OrderStore(tmp_path/'database'/'orders.sqlite3')
    start=datetime.now(UTC)-timedelta(hours=2)
    token=uuid4()
    item=store.create(token,{'court':'court01','mode':'replay','delivery':'combined','ranges':[{'start':start.isoformat(),'end':(start+timedelta(seconds=30)).isoformat()}]}, {'duration_seconds':30,'price_cents':250,'currency':'BRL'})
    # Stable local order age, independently of the actual test time.
    return store, UUID(item['id']), token


def test_production_is_off_by_default(monkeypatch):
    monkeypatch.delenv('ARENA_MP_MODE',raising=False)
    assert environment()==(None,None)
    monkeypatch.setenv('ARENA_MP_MODE','production')
    with pytest.raises(RuntimeError):environment()


def test_live_disabled_and_incompatible_modes(order,tmp_path):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=False)
    service=LivePixService(store,provider)
    with pytest.raises(PixError):service.start(oid,token,EMAIL)
    assert not provider.calls
    for kwargs in ({'test_payments':True},{'public_mode':True},{'pix_webhook_secret':None}):
        args={'test_payments':False,'public_mode':False,'pix_webhook_secret':SECRET}|kwargs
        with pytest.raises(RuntimeError):create_app(tmp_path,pix_provider=provider,**args)
    (tmp_path/MARKER).write_text(MARKER_TEXT)
    with pytest.raises(RuntimeError):create_app(tmp_path,pix_provider=provider,pix_webhook_secret=SECRET)


@pytest.mark.parametrize('mutate',[
    lambda d:d.update(id='ORDTSTabc'), lambda d:d.update(user_id='wrong'),
    lambda d:d.update(integration_data={'application_id':'wrong'}),lambda d:d.update(total_amount='0.01'),
    lambda d:d.update(currency_id='USD'),lambda d:d.update(country_code='USA'),lambda d:d.update(live_mode=False),
    lambda d:d.update(external_reference='other'),lambda d:d.pop('total_paid_amount'),
    lambda d:d.update(total_paid_amount='0.01'),lambda d:d['transactions']['payments'][0].pop('paid_amount'),
    lambda d:d['transactions']['payments'][0].update(paid_amount='0.01'),
    lambda d:d['transactions']['payments'][0].update(id='PAYwrong'),
    lambda d:d['transactions']['payments'][0]['payment_method'].update(id='visa'),
    lambda d:d['transactions']['payments'][0]['payment_method'].update(ticket_url='https://www.mercadopago.com.br/sandbox/123'),
    lambda d:d['transactions']['payments'].append(deepcopy(d['transactions']['payments'][0])),
])
def test_live_verification_fails_closed(mutate):
    d=payload('ref','paid');mutate(d)
    with pytest.raises(PixError):verified(d,'ref',250,OID,PID,live_identity=IDENTITY)


def test_pending_and_refund_are_not_approval():
    assert verified(payload('ref'),'ref',250,OID,PID,live_identity=IDENTITY)[2]=='pending'
    assert verified(payload('ref','refund'),'ref',250,OID,PID,live_identity=IDENTITY)[2]=='review'
    d=payload('ref','paid');d['transactions']['refunds']=[{'id':'partial'}]
    assert verified(d,'ref',250,OID,PID,live_identity=IDENTITY)[2]=='review'


def test_parallel_checkout_uses_one_post_and_get_before_delivery(order):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=True)
    service=LivePixService(store,provider)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(pool.map(lambda _:service.start(oid,token,EMAIL),range(4)))
    assert len([c for c in provider.calls if c[0]=='/v1/orders'])==1
    assert service.public(str(oid))['qr_code']=='000201synthetic'
    assert store.claim() is None
    assert store.mark_test_paid(oid,token)['status']=='pending_payment'
    provider.state='paid'
    service.reconcile()
    assert store.get(oid,token)['status']=='paid'
    assert store.get(oid,token)['payment_source']=='pix_live'
    assert store.claim()['id']==str(oid)
    store.finish(str(oid),True)
    assert store.ready(oid)
    provider.state='refund'
    service.notification(OID)
    service.reconcile()
    assert store.ready(oid) is None
    assert store.get(oid,token)['refund_state']=='confirmed'
    assert not [c for c in provider.calls if c[0].endswith('/refund')]


def test_ambiguous_create_uses_signed_event_and_no_second_charge(order):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=True);provider.creation_ambiguous=True
    service=LivePixService(store,provider)
    with pytest.raises(PixError):service.start(oid,token,EMAIL)
    assert service.public(str(oid))['state']=='review'
    service.start(oid,token,EMAIL)
    assert len(provider.calls)==1
    provider.state='paid';service.notification(OID);service.reconcile()
    assert store.get(oid,token)['status']=='paid'
    assert len([c for c in provider.calls if c[0]=='/v1/orders'])==1


def test_cap_email_and_token_enforced_before_post(order):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=True)
    service=LivePixService(store,provider)
    assert service.start(oid,uuid4(),EMAIL) is None
    for invalid in (None,'bad','a@b','a\n@b.com'):
        with pytest.raises(PixError):service.start(oid,token,invalid)
    with store.connection() as db:db.execute('UPDATE orders SET price_cents=251 WHERE id=?',(str(oid),))
    with pytest.raises(PixError):service.start(oid,token,EMAIL)
    assert not provider.calls


def test_expired_qr_and_cancel_require_get(order):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=True);service=LivePixService(store,provider)
    service.start(oid,token,EMAIL)
    with store.connection() as db:db.execute('UPDATE pix_live SET started_at=?',((datetime.now(UTC)-timedelta(minutes=31)).isoformat(),))
    assert not service.public(str(oid))['qr_code']
    service.reconcile()
    assert store.get(oid,token)['status']=='expired'
    assert any(c[0].endswith('/cancel') for c in provider.calls)
    assert provider.calls[-1][0]=='/v1/orders/'+OID


@pytest.mark.parametrize('ambiguous',[True,False])
def test_automatic_refund_after_failed_delivery(order,ambiguous):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=True);service=LivePixService(store,provider)
    service.start(oid,token,EMAIL);provider.state='paid';service.reconcile()
    store.claim();store.finish(str(oid),False)
    assert store.get(oid,token)['refund_state']=='queued'
    provider.ambiguous=ambiguous
    service.reconcile_refunds()
    if ambiguous:
        assert store.get(oid,token)['refund_state']=='submitted'
        with store.connection() as db:db.execute('UPDATE orders SET refund_checked_at=NULL')
        LivePixService(store,provider).reconcile_refunds()
    assert store.get(oid,token)['refund_state']=='confirmed'
    assert len([c for c in provider.calls if c[0].endswith('/refund')])==1


def signature(oid=OID, normalized=False, age=0):
    ts=str(int(time.time())-age);rid='synthetic-request'
    manifest=f'id:{oid.lower() if normalized else oid};request-id:{rid};ts:{ts};'
    sig=hmac.new(SECRET.encode(),manifest.encode(),hashlib.sha256).hexdigest()
    return {'x-signature':f'ts={ts},v1={sig}','x-request-id':rid}


def test_live_webhook_is_hmac_and_get_only(order,tmp_path,monkeypatch):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=True)
    monkeypatch.setattr('backend.main.worker',lambda storage,store,stop,*args:stop.wait())
    monkeypatch.setattr('backend.pix_live.LivePixService.loop',lambda self,storage,stop:stop.wait())
    path='/api/orders/'+str(oid);headers={'X-Order-Token':str(token)};legal=approved()
    with TestClient(create_app(tmp_path,test_payments=False,public_mode=False,pix_provider=provider,pix_webhook_secret=SECRET,legal=legal)) as client:
        assert client.get('/api/checkout/config').json()=={'test_payments':False,'pix_production':True,'pix_accept_new':True,'pix_max_cents':250,'documents':legal.current()}
        assert client.post(path+'/pix',json={'email':EMAIL,'price_cents':1},headers=headers).status_code==422
        assert client.post(path+'/pix',json={'email':EMAIL,'accepted':accepted(legal)},headers=headers).status_code==200
        assert client.post(path+'/simulate-payment',headers=headers).status_code==404
        assert client.get(path+'/files',headers=headers).status_code!=200
        endpoint='/api/pix/webhook?data.id='+OID+'&type=order'
        assert client.post(endpoint,json={'status':'approved'}).status_code==401
        assert client.post(endpoint,json={},headers=signature(age=360)).status_code==401
        assert client.post(endpoint,json={},headers=signature(normalized=True)).status_code==200
        assert client.post(endpoint,json={'status':'approved'},headers=signature()).status_code==200
        assert client.get(path,headers=headers).json()['status']=='pending_payment'
        assert EMAIL not in client.get(path,headers=headers).text
        assert len([c for c in provider.calls if c[0]=='/v1/orders'])==1
        assert not valid_signature(SECRET,OID,'synthetic-request',signature()['x-signature'])


def test_lost_create_reconciles_by_reference_without_webhook(order):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=True);provider.creation_ambiguous=True
    service=LivePixService(store,provider)
    with pytest.raises(PixError):service.start(oid,token,EMAIL)
    provider.state='paid'
    # Simulate a restart, without receipt of a webhook.
    service=LivePixService(store,provider);service.recover();service.reconcile()
    assert store.get(oid,token)['status']=='paid'
    assert len([c for c in provider.calls if c[0]=='/v1/orders'])==1
    assert any(c[0].startswith('/v1/orders?') for c in provider.calls)


def test_search_ambiguous_results_never_bind(order,monkeypatch):
    store,oid,token=order
    provider=Fake(str(oid),accept_new=True)
    monkeypatch.setattr(provider,'_request',lambda *a: {'paging':{'total':'2'},'data':[{'id':OID,'external_reference':str(oid)}]})
    assert provider.search_reference(str(oid),datetime.now(UTC).isoformat())[1] is None
