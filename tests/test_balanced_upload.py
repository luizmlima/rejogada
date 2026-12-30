from datetime import UTC, datetime, timedelta
from threading import Event, Thread
import time
from uuid import uuid4, UUID

from backend.preview_upload import PreviewUploads
from backend.r2_cache import Config, R2Cache, make_cache
from backend.order_upload import upload_loop
from backend.orders import OrderStore
from test_r2_speculative import FakeS3, create_order
from test_parallel_fulfillment import render_file, until


def test_transfer_configs_sum_to_original_budget(tmp_path, monkeypatch):
    for mbps in (1, 8, 100):
        config = Config('a'*32, 'rejogada-test', upload_mbps=mbps)
        assert sum(config.bandwidth_bytes.values()) == mbps*1_000_000//8
        assert all(n > 0 for n in config.bandwidth_bytes.values())
    for name, value in {'ARENA_R2_ENABLED':'1', 'ARENA_R2_ACCOUNT':'a'*32,
                        'ARENA_R2_BUCKET':'rejogada-test', 'ARENA_R2_ACCESS_KEY':'fake',
                        'ARENA_R2_SECRET_KEY':'fake', 'ARENA_R2_UPLOAD_MBPS':'8'}.items():
        monkeypatch.setenv(name, value)
    cloud = make_cache(tmp_path)
    assert {k:v.max_bandwidth for k,v in cloud.transfers.items()} == {'previews':375000,'orders':625000}
    assert all(t.max_concurrency==1 and t.preferred_transfer_client=='classic' for t in cloud.transfers.values())


def test_concurrent_group_uploads_and_inventory_cleanup(tmp_path):
    now=[time.time()]; started=Event(); release=Event()
    class SlowOrder(FakeS3):
        def upload_file(self,path,bucket,key,**kwargs):
            if '/orders/' in key:
                started.set(); assert release.wait(5)
            super().upload_file(path,bucket,key,**kwargs)
    sdk=SlowOrder(); cloud=R2Cache(tmp_path, Config('a'*32,'rejogada-test',preview_limit=7,order_limit=40),sdk,clock=lambda:now[0])
    store=OrderStore(tmp_path/'orders.sqlite3'); order,token=create_order(store)
    store.mark_test_paid(UUID(order['id']),token);store.claim(); path=render_file(tmp_path,order);store.finish(order['id'],True)
    p=tmp_path/'preview.mp4';p.write_bytes(b'1234567')
    identifier=uuid4(); result=[]
    thread=Thread(target=lambda:result.append(cloud.publish_order(order,[path],priority=True)));thread.start()
    try:
        assert started.wait(5)
        assert cloud.publish_preview(identifier,p,datetime.fromtimestamp(now[0]-86399,UTC))
        assert cloud.has_preview(identifier)
        assert not cloud.publish_preview(uuid4(),p,datetime.fromtimestamp(now[0]-1,UTC))
        assert not release.is_set()
        # Cleanup can proceed while an unrelated upload is in flight.
        now[0]+=2
        assert cloud.cleanup(store) is not None
        assert not cloud.has_preview(identifier)
        assert not cloud.order_url(order['id'],path,now[0]+600)
    finally:
        release.set();thread.join(5)
    assert result==[True] and not cloud.inflight
    assert cloud.order_url(order['id'],path,now[0]+600)


def test_preview_upload_deduplicated_during_order_and_budget(tmp_path):
    sdk=FakeS3();cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test',preview_limit=4),sdk)
    identifier=uuid4();p=tmp_path/'preview.mp4';p.write_bytes(b'1234')
    start=datetime.now(UTC)-timedelta(seconds=10)
    assert cloud.publish_preview(identifier,p,start)
    cloud.lanes['previews'].acquire()
    try:
        assert cloud.publish_preview(identifier,p,start,demand=True)
        assert sdk.writes==1
    finally:
        cloud.lanes['previews'].release()


def test_order_budget_preflight_and_no_repeated_puts(tmp_path):
    store=OrderStore(tmp_path/'orders.sqlite3'); a,at=create_order(store);b,bt=create_order(store)
    for order,token in [(a,at),(b,bt)]:
        store.mark_test_paid(UUID(order['id']),token);store.claim();render_file(tmp_path,order);store.finish(order['id'],True)
    sdk=FakeS3();cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test',order_limit=18),sdk)
    stop=Event();t=Thread(target=upload_loop,args=(tmp_path,store,cloud,stop));t.start()
    try:
        until(lambda:sdk.writes==1)
        time.sleep(.7)
        assert sdk.writes==1
        missing=next(o for o in (a,b) if not cloud.order_url(o['id'],render_file_path(tmp_path,o),time.time()+60))
        assert not cloud.order_capacity(missing,[render_file_path(tmp_path,missing)])
        assert cloud.errors==0
    finally:
        stop.set();t.join(5)
    assert not t.is_alive()


def render_file_path(storage,order):
    return storage/'exports'/'orders'/order['id']/'melhores-momentos.mp4'


def test_order_capacity_is_all_files_or_none(tmp_path):
    order,_=create_order(OrderStore(tmp_path/'orders.sqlite3'))
    p=render_file(tmp_path,order); q=p.parent/'second.mp4';q.write_bytes(b'12345')
    sdk=FakeS3();cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test',order_limit=20),sdk)
    metrics={}
    assert not cloud.publish_order(order,[p,q],metrics=metrics)
    assert metrics['outcome']=='capacity' and sdk.writes==0 and cloud.errors==0
    assert not cloud.order_capacity(order,[p,q])


def test_preview_queue_bounds_priority_and_deduplication(tmp_path):
    cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test'),FakeS3());queue=PreviewUploads(cloud,limit=2)
    p=tmp_path/'preview.mp4';p.write_bytes(b'1234');start=datetime.now(UTC)-timedelta(seconds=5)
    a,b,c,d=[uuid4() for _ in range(4)]
    assert queue.offer(a,p,start) and queue.offer(b,p,start)
    assert not queue.offer(c,p,start)
    assert queue.offer(b,p,start,demand=True)
    assert queue.offer(c,p,start,demand=True)
    assert not queue.offer(d,p,start,demand=True)
    assert queue.take()==(b,(p,start,True))
    assert not queue.offer(b,p,start,demand=True)
    queue.done(); assert queue.take()==(c,(p,start,True))
    queue.done(); assert queue.take() is None


def test_cold_demand_queue_fills_cloud_and_refuses_stale_media(tmp_path):
    sdk=FakeS3();cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-test'),sdk)
    queue=PreviewUploads(cloud);p=tmp_path/'preview.mp4';p.write_bytes(b'1234')
    cold,expired=uuid4(),uuid4();now=datetime.now(UTC)
    assert queue.offer(expired,p,now-timedelta(hours=49),demand=True)
    assert queue.offer(cold,p,now-timedelta(hours=25),demand=True)
    stop=Event();thread=Thread(target=queue.run,args=(tmp_path,stop));thread.start()
    try:
        until(lambda:cloud.has_preview(cold))
        assert not cloud.has_preview(expired) and sdk.writes==1
        assert not queue.offer(cold,p,now-timedelta(hours=25),demand=True)
    finally:
        stop.set();thread.join(5)
    assert not thread.is_alive()
