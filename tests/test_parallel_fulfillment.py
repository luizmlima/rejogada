from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event, Lock, Thread
import sys
import time
from uuid import UUID, uuid4

from backend.fulfillment import worker
from backend.order_upload import candidates, upload_loop
from backend.orders import OrderStore
from backend.r2_cache import Config, R2Cache
from backend.speculative import Speculative
from test_r2_speculative import FakeS3, create_order
from video_worker.encoding import VideoBusy

sys.path.insert(0, str(Path(__file__).parents[1] / 'infrastructure' / 'benchmarks'))
from sintetico import stage_metrics


def until(condition, timeout=5):
    end = time.monotonic()+timeout
    while time.monotonic()<end:
        if condition():
            return
        time.sleep(.02)
    assert condition(), 'Timed out waiting for operation'


def render_file(storage, order):
    path=storage/'exports'/'orders'/order['id']/'melhores-momentos.mp4'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(b'watermarked output')
    return path


def test_two_paid_lanes_are_independent(tmp_path, monkeypatch):
    monkeypatch.setenv('ARENA_EXPORT_WORKERS','2')
    store=OrderStore(tmp_path/'orders.sqlite3')
    orders=[create_order(store) for _ in range(3)]
    for order, token in orders:
        store.mark_test_paid(UUID(order['id']),token)
    entered=[]; release=Event(); stop=Event(); guard=Lock()
    def render(storage, order):
        with guard:
            entered.append(order['id'])
        assert release.wait(5)
        render_file(storage,order)
    monkeypatch.setattr('backend.fulfillment.fulfill',render)
    thread=Thread(target=worker,args=(tmp_path,store,stop));thread.start()
    try:
        until(lambda:len(entered)==2)
        assert len(set(entered))==2
        time.sleep(.15)
        assert len(entered)==2
        release.set()
        until(lambda:all(store.get(UUID(o['id']),t)['status']=='ready' for o,t in orders))
        assert len(entered)==3 and len(set(entered))==3
    finally:
        release.set();stop.set();thread.join(6)
    assert not thread.is_alive()


def test_payment_during_speculative_render_is_not_claimed_twice(tmp_path, monkeypatch):
    monkeypatch.setenv('ARENA_EXPORT_WORKERS','2')
    store=OrderStore(tmp_path/'orders.sqlite3');spec=Speculative(store)
    a,at=create_order(store); b,bt=create_order(store)
    assert spec.schedule(a)
    entered=Event();release=Event();stop=Event();calls=[]
    def render(storage,order):
        calls.append(order['id'])
        if order['id']==a['id']:
            entered.set();assert release.wait(5)
        render_file(storage,order)
    monkeypatch.setattr('backend.fulfillment.fulfill',render)
    thread=Thread(target=worker,args=(tmp_path,store,stop,spec));thread.start()
    try:
        assert entered.wait(5)
        store.mark_test_paid(UUID(a['id']),at);store.mark_test_paid(UUID(b['id']),bt)
        until(lambda:store.get(UUID(b['id']),bt)['status']=='ready')
        assert store.get(UUID(a['id']),at)['status']=='paid'
        assert calls.count(a['id'])==1
        release.set()
        until(lambda:store.get(UUID(a['id']),at)['status']=='ready')
        assert calls.count(a['id'])==1
    finally:
        release.set();stop.set();thread.join(6)
    assert not thread.is_alive()


def test_busy_speculation_retries_without_duplicate(tmp_path,monkeypatch):
    store=OrderStore(tmp_path/'orders.sqlite3');spec=Speculative(store)
    order,_=create_order(store);assert spec.schedule(order)
    calls=[];stop=Event()
    def render(storage,order):
        calls.append(order['id'])
        if len(calls)==1:
            raise VideoBusy('slots occupied')
        render_file(storage,order)
        stop.set()
    monkeypatch.setattr('backend.fulfillment.fulfill',render)
    worker(tmp_path,store,stop,spec)
    assert len(calls)==2
    assert spec.reusable(tmp_path,order,['melhores-momentos.mp4'])


def test_paid_upload_priority_and_render_not_blocked_by_upload(tmp_path,monkeypatch):
    store=OrderStore(tmp_path/'orders.sqlite3');spec=Speculative(store)
    pending,_=create_order(store);assert spec.schedule(pending);spec.claim();spec.done(pending['id']);render_file(tmp_path,pending)
    paid,token=create_order(store);store.mark_test_paid(UUID(paid['id']),token);store.claim();render_file(tmp_path,paid);store.finish(paid['id'],True)
    assert [o['id'] for o in candidates(store,datetime.now(UTC))]==[paid['id'],pending['id']]
    started=Event();release=Event();stop=Event();sent=[]
    class SlowS3(FakeS3):
        def upload_file(self,path,bucket,key,**kw):
            sent.append(key)
            if '/orders/' in key:
                started.set();assert release.wait(5)
            super().upload_file(path,bucket,key,**kw)
    cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test'),SlowS3())
    monkeypatch.setattr('backend.fulfillment.fulfill',render_file)
    uploader=Thread(target=upload_loop,args=(tmp_path,store,cloud,stop));uploader.start()
    renderer=Thread(target=worker,args=(tmp_path,store,stop,spec,cloud));renderer.start()
    try:
        assert started.wait(5);assert paid['id'] in sent[0]
        other,ot=create_order(store);store.mark_test_paid(UUID(other['id']),ot)
        until(lambda:store.get(UUID(other['id']),ot)['status']=='ready')
        assert not release.is_set()
        assert len(sent)==1
        assert cloud.publish_preview(uuid4(),render_file(tmp_path,other),datetime.now(UTC)-timedelta(seconds=1))
        assert not release.is_set()
        release.set()
        until(lambda:any(other['id'] in k for k in sent))
        assert other['id'] in [k for k in sent if '/orders/' in k][1]
    finally:
        release.set();stop.set();renderer.join(6);uploader.join(6)
    assert not renderer.is_alive() and not uploader.is_alive()


def test_speculative_budget_is_bounded(tmp_path,monkeypatch):
    monkeypatch.setenv('ARENA_SPECULATIVE_MAX_RECENT','32')
    store=OrderStore(tmp_path/'orders.sqlite3');spec=Speculative(store)
    for _ in range(8):
        order,_=create_order(store,duration=120);assert spec.schedule(order)
    order,_=create_order(store);assert not spec.schedule(order)


def test_metrics_parser_ignores_unrelated_lines():
    assert stage_metrics('INFO Render metric: {"reused":true}\nINFO Upload metric: invalid\nINFO Upload metric: {"ok":true}')=={'render':[{'reused':True}],'upload':[{'ok':True}]}


def test_preview_can_publish_while_order_waits_for_its_lane(tmp_path):
    store=OrderStore(tmp_path/'orders.sqlite3');order,_=create_order(store)
    path=render_file(tmp_path,order)
    cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test'),FakeS3())
    result=[];metrics={}
    cloud.lanes['orders'].acquire()
    thread=Thread(target=lambda:result.append(cloud.publish_order(order,[path],priority=True,metrics=metrics)))
    thread.start()
    try:
        assert cloud.publish_preview(uuid4(),path,datetime.now(UTC)-timedelta(seconds=1))
        assert thread.is_alive()
    finally:
        cloud.lanes['orders'].release();thread.join(5)
    assert result==[True]
    assert metrics['lock_wait_s']>=0 and metrics['r2_io_s']>=0


def test_active_speculation_excluded_after_deferral(tmp_path):
    store=OrderStore(tmp_path/'orders.sqlite3');spec=Speculative(store)
    a,_=create_order(store);b,_=create_order(store)
    assert spec.schedule(a) and spec.schedule(b)
    assert spec.claim()['id']==a['id']
    spec.defer_busy(a['id'])
    assert spec.claim(exclude={a['id']})['id']==b['id']


def test_upload_queue_survives_restart_and_excludes_expired(tmp_path):
    store=OrderStore(tmp_path/'orders.sqlite3');spec=Speculative(store)
    a,_=create_order(store);assert spec.schedule(a);spec.claim();spec.done(a['id']);render_file(tmp_path,a)
    assert [o['id'] for o in candidates(OrderStore(store.path),datetime.now(UTC))]==[a['id']]
    assert candidates(OrderStore(store.path),datetime.now(UTC)+timedelta(minutes=16))==[]
