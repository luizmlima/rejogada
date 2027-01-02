from datetime import UTC, datetime, timedelta
from pathlib import Path
import time
from uuid import uuid4, UUID
from threading import Event

from aceite import ACCEPTED
import pytest
from fastapi.testclient import TestClient
from backend.r2_cache import Config, R2Cache
from backend.speculative import Speculative, MAX_RECENT
from backend.orders import OrderStore
from backend.main import create_app
from recorder.catalog import Segment


class FakeS3:
    def __init__(self):
        self.files = {}
        self.writes = 0
        self.fail = False
        self.signs = []
    def get_paginator(self, operation):
        assert operation == 'list_objects_v2'
        return self
    def paginate(self, **kwargs):
        if self.fail:
            raise OSError('offline')
        yield {'Contents':[{'Key':k,'Size':len(v)} for k,v in self.files.items() if k.startswith(kwargs['Prefix'])]}
    def upload_file(self, path, bucket, key, *, ExtraArgs, Config):
        if self.fail:
            raise OSError('offline')
        assert ExtraArgs['CacheControl'] == 'private, no-store'
        assert 'ACL' not in ExtraArgs
        self.files[key] = Path(path).read_bytes()
        self.writes += 1
    def delete_object(self, *, Bucket, Key):
        if self.fail:
            raise OSError('offline')
        self.files.pop(Key,None)
    def generate_presigned_url(self, operation, *, Params, ExpiresIn):
        assert operation=='get_object' and 0 < ExpiresIn <= 600
        self.signs.append((Params['Key'],ExpiresIn))
        return 'https://'+('a'*32)+'.r2.cloudflarestorage.com/test/'+Params['Key']+'?signed=1'


@pytest.fixture
def setup(tmp_path):
    sdk=FakeS3()
    now=[time.time()]
    cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test',preview_limit=20,order_limit=30),sdk,clock=lambda:now[0])
    store=OrderStore(tmp_path/'orders.sqlite3')
    return cloud,sdk,now,store


def create_order(store, duration=30, mode='replay', delivery='combined'):
    token=uuid4()
    order=store.create(token,{'court':'court01','mode':mode,'delivery':delivery,'ranges':[]},
                       {'duration_seconds':duration,'price_cents':250,'currency':'BRL'})
    return order,token


def test_hot_cold_reuse_and_cap(tmp_path,setup):
    cloud,sdk,now,store=setup
    p=tmp_path/'preview.mp4';p.write_bytes(b'1234567890')
    id=uuid4();start=datetime.fromtimestamp(now[0]-86390,UTC)
    assert cloud.publish_preview(id,p,start)
    assert cloud.publish_preview(id,p,start,demand=True) and sdk.writes==1
    assert cloud.preview_url(id,now[0]+1000)
    assert sdk.signs[-1][1]<=10
    cold=uuid4();older=datetime.fromtimestamp(now[0]-90000,UTC)
    assert not cloud.publish_preview(cold,p,older)
    assert cloud.publish_preview(cold,p,older,demand=True)
    assert not cloud.publish_preview(uuid4(),p,start)
    now[0]+=11;cloud.cleanup(store)
    assert cloud.preview_url(id,now[0]+1000) is None
    assert cloud.publish_preview(id,p,start,demand=True)
    now[0]+=901;cloud.cleanup(store)
    assert not sdk.files
    assert not cloud.publish_preview(uuid4(),p,datetime.fromtimestamp(now[0]-172801,UTC),demand=True)


def test_private_orders_expiry_and_restart(tmp_path,setup):
    cloud,sdk,now,store=setup
    order,token=create_order(store);spec=Speculative(store)
    assert spec.schedule(order);assert spec.claim()['id']==order['id'];spec.done(order['id'])
    root=tmp_path/'exports'/'orders'/order['id'];root.mkdir(parents=True)
    p=root/'melhores-momentos.mp4';p.write_bytes(b'1234')
    assert cloud.publish_order(order,[p]);assert sdk.writes==1
    assert cloud.publish_order(order,[p]) and sdk.writes==1
    fresh=R2Cache(tmp_path,cloud.config,sdk,clock=lambda:now[0]);fresh.cleanup(store)
    assert len(sdk.files)==1
    now[0]+=901;fresh.cleanup(store);assert not sdk.files
    spec.cleanup(tmp_path,datetime.fromtimestamp(now[0],UTC));assert not root.exists()
    assert not spec.schedule(order,datetime.fromtimestamp(now[0],UTC))  # same checkout never re-arms
    store.mark_test_paid(UUID(order['id']),token);store.claim()
    root.mkdir();p.write_bytes(b'new')
    assert fresh.publish_order(order,[p]);store.finish(order['id'],True)
    assert fresh.order_url(order['id'],p,now[0]+20)
    assert sdk.signs[-1][1]<=20
    now[0]+=7201;fresh.cleanup(store);assert not sdk.files


def test_cloud_failure_no_admission_until_reconciled(tmp_path,setup):
    cloud,sdk,now,store=setup
    p=tmp_path/'p.mp4';p.write_bytes(b'abc')
    start=datetime.fromtimestamp(now[0]-1,UTC)
    sdk.fail=True
    assert not cloud.publish_preview(uuid4(),p,start,demand=True)
    assert not cloud.synced and p.exists()
    sdk.fail=False;now[0]+=16
    assert cloud.publish_preview(uuid4(),p,start,demand=True)
    assert cloud.synced and sdk.writes==1


def test_speculation_admission_and_paid_priority(setup):
    _,_,_,store=setup;spec=Speculative(store)
    for kwargs in ({'duration':121},{'mode':'full_hour'},{'delivery':'both'}):
        order,_=create_order(store,**kwargs);assert not spec.schedule(order)
    for i in range(MAX_RECENT):
        order,_=create_order(store);assert spec.schedule(order);assert not spec.schedule(order)
    order,token=create_order(store);assert not spec.schedule(order)
    store.mark_test_paid(UUID(order['id']),token)
    assert spec.claim() is None
    store.claim();store.finish(order['id'],True)
    assert spec.claim() is not None


def test_http_preexport_private_then_reused(tmp_path,monkeypatch):
    monkeypatch.setenv('ARENA_SPECULATIVE_EXPORT','1')
    t=datetime.now(UTC)-timedelta(minutes=2)
    src=tmp_path/'source.ts';src.write_bytes(b'source')
    monkeypatch.setattr('backend.main.load_catalog',lambda *_:[Segment(src,t,t+timedelta(seconds=40))])
    calls=[];done=Event()
    def render(storage,order):
        calls.append(order['id'])
        target=storage/'exports'/'orders'/order['id'];target.mkdir(parents=True,exist_ok=True)
        (target/'melhores-momentos.mp4').write_bytes(b'watermarked-video');done.set()
    monkeypatch.setattr('backend.fulfillment.fulfill',render)
    sdk=FakeS3();cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test'),sdk)
    with TestClient(create_app(tmp_path,test_payments=True,recording_window_hours=48,cloud=cloud),follow_redirects=False) as c:
        hdr={'X-Order-Token':str(uuid4())}
        r=c.post('/api/courts/court01/orders',headers=hdr,json={'ranges':[{'start':t.isoformat(),'end':(t+timedelta(seconds=30)).isoformat()}]})
        assert r.status_code==201,r.text
        order=r.json();path='/api/orders/'+order['id'];assert done.wait(5)
        until=time.monotonic()+5
        while not sdk.files and time.monotonic()<until:time.sleep(.05)
        assert sdk.files and not sdk.signs
        assert c.get(path+'/files',headers=hdr).status_code==409
        guessed='/api/downloads/'+order['id']+'/melhores-momentos.mp4?expires=9999999999&signature=x'
        assert c.get(guessed).status_code==404
        assert c.post(path+'/simulate-payment',headers=hdr, json=ACCEPTED).status_code==200
        until=time.monotonic()+5
        while time.monotonic()<until and c.get(path,headers=hdr).json()['status']!='ready':time.sleep(.1)
        f=c.get(path+'/files',headers=hdr).json()[0]
        assert len(calls)==1 and sdk.writes==1
        assert c.get(f['url']).status_code==307
        assert c.get(f['local_url']).content==b'watermarked-video'
        assert c.get(path+'/files',headers={'X-Order-Token':str(uuid4())}).status_code==404


def test_http_preview_redirect_and_local_fallback(tmp_path,monkeypatch):
    t=datetime.now(UTC)-timedelta(minutes=2);src=tmp_path/'source.ts';src.write_bytes(b'x')
    monkeypatch.setattr('backend.main.load_catalog',lambda *_:[Segment(src,t,t+timedelta(seconds=40))])
    monkeypatch.setattr('backend.main.generate_preview',lambda source,output,**kw:output.write_bytes(b'preview'))
    sdk=FakeS3();cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test'),sdk)
    with TestClient(create_app(tmp_path,recording_window_hours=48,cloud=cloud),follow_redirects=False) as c:
        r=c.post('/api/courts/court01/preview',json={'start':t.isoformat(),'end':(t+timedelta(seconds=30)).isoformat()})
        assert r.status_code==200,r.text
        body=r.json();assert c.get(body['url']).status_code==307
        assert c.get(body['local_url']).content==b'preview'
        assert c.get(body['url'].split('?')[0]).status_code==404
        assert sdk.writes==1
