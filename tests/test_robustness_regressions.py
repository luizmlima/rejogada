"""One regression per defect found in the independent review. Synthetic data only."""
from datetime import UTC, datetime, timedelta
import http.client
import os
from threading import Event, Thread
import time
import urllib.request
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

import backend.pix_sandbox as pix
import backend.public_security as guard
from backend.admin import snapshot
from backend.main import create_app
from backend.orders import MAX_PENDING_ORDERS, UNPAID_WINDOW, OrderCapacity, OrderStore
from backend.pix_live import LivePixService
from backend.pix_sandbox import PixError
from backend.preview_cache import EVICTION_GRACE_SECONDS, PreviewCache
from backend.public_security import OrderQuota, PREVIEW_SPARE_SECONDS, PREVIEW_TTL_SECONDS
from recorder.catalog import CatalogError, damaged_sessions, load_catalog, select_range
from recorder.storage_manager import protected, run
from test_admin import AUTH, admin, login
from test_pix_live import EMAIL, OID, PID, Fake, order  # noqa: F401 (fixture)
from test_storage_manager import NOW, session, storage  # noqa: F401 (fixture)

BASE = datetime(2026, 11, 26, 3, tzinfo=UTC)


# --- C1: one damaged session must not take the whole court down -------------

def recorded(root, start, manifest, segments=2, court='court01'):
    folder = root / court / start.date().isoformat() / f'{start:%Y%m%dT%H%M%S.%fZ}-{uuid4().hex[:8]}'
    folder.mkdir(parents=True)
    for index in range(segments):
        (folder / f'{index:06}.ts').write_bytes(b'segment')
    if manifest is not None:
        (folder / 'segments.csv').write_bytes(manifest)
    return folder


@pytest.fixture
def timing(monkeypatch):
    monkeypatch.setattr('recorder.catalog._video_timing', lambda path: (1.4, 10.0))


GOOD = b'000000.ts,0,10\n000001.ts,10,20\n'


@pytest.mark.parametrize('damage', [
    b'../outside.ts,0,10\n', b'000000.ts,0\n', b'000000.ts,nan,10\n', b'000000.ts,10,0\n',
    b'\x00\x00\x00\x00\n', b'\xff\xfe\n', b'000000.ts,0,1e300\n',
])
def test_damaged_session_never_hides_valid_ones(tmp_path, timing, damage):
    good = recorded(tmp_path, BASE, GOOD)
    recorded(tmp_path, BASE + timedelta(hours=1), damage)
    found = load_catalog(tmp_path, 'court01')
    assert {s.path.parent for s in found} == {good} and len(found) == 2
    assert select_range(found, BASE, BASE + timedelta(seconds=20))
    assert damaged_sessions(tmp_path, 'court01') == 1
    with pytest.raises(CatalogError):
        load_catalog(tmp_path, 'court01', strict=True)


def test_power_loss_tail_keeps_finalized_rows_and_never_trusts_the_cut_one(tmp_path, timing):
    # "10,2" parses, but was "10,20" before the power went out.
    folder = recorded(tmp_path, BASE, b'000000.ts,0,10\n000001.ts,10,2')
    assert [(s.start, s.end) for s in load_catalog(tmp_path, 'court01')] == [(BASE, BASE + timedelta(seconds=10))]
    (folder / 'segments.csv').write_bytes(b'000000.ts,0,10\n000001.ts,10,20')
    assert len(load_catalog(tmp_path, 'court01')) == 1
    # A row being written right now is normal; an old one is reported.
    assert damaged_sessions(tmp_path, 'court01') == 0
    stamp = time.time() - 3600
    os.utime(folder / 'segments.csv', (stamp, stamp))
    assert damaged_sessions(tmp_path, 'court01') == 1


def test_camera_reconnection_does_not_interrupt_sales(tmp_path, monkeypatch):
    good = recorded(tmp_path, BASE, GOOD)
    recorded(tmp_path, BASE + timedelta(minutes=5), b'000000.ts,0,10.633\n', segments=1)
    monkeypatch.setattr('recorder.catalog._video_timing',
                        lambda path: (1.4, 10.0) if path.parent == good else (2.033, 10.0))
    assert len(load_catalog(tmp_path, 'court01')) == 2


def test_unreadable_storage_is_an_error_not_an_empty_court(tmp_path, timing, monkeypatch):
    folder = recorded(tmp_path, BASE, GOOD)
    (folder / 'segments.csv').unlink()
    (folder / 'segments.csv').mkdir()  # every read fails with OSError
    with pytest.raises(CatalogError):
        load_catalog(tmp_path, 'court01')


def test_api_sells_valid_recordings_beside_a_damaged_session(tmp_path, timing):
    start = datetime.now(UTC).replace(microsecond=0) - timedelta(hours=2)
    recorded(tmp_path / 'recordings', start, GOOD)
    recorded(tmp_path / 'recordings', start + timedelta(minutes=5), b'broken\n')
    client = TestClient(create_app(tmp_path, test_payments=False, public_mode=False))
    body = {'ranges': [{'start': start.isoformat(), 'end': (start + timedelta(seconds=20)).isoformat()}]}
    assert client.post('/api/courts/court01/quote', json=body).status_code == 200


# --- C2: damaged and empty sessions must respect, and end with, retention ----

def age(folder, moment):
    for path in [*folder.iterdir(), folder]:
        os.utime(path, (moment.timestamp(), moment.timestamp()))


def damaged(root, days, content, court='court01', segments=1):
    start = NOW - timedelta(days=days)
    folder = recorded(root / 'recordings', start, content, segments, court)
    age(folder, start)
    return folder, start


@pytest.mark.parametrize('content,segments', [(None, 0), (b'', 0), (None, 1), (b'', 2), (b'broken\n', 1), (b'000000.ts,0,10\n0000', 2)])
def test_damaged_or_empty_session_deleted_only_after_retention(storage, content, segments):
    old, _ = damaged(storage, 8, content, segments=segments)
    young, _ = damaged(storage, 6, content, segments=segments)
    assert [item.path for item in run(storage, now=NOW)] == [old] and old.exists()
    run(storage, now=NOW, apply=True)
    assert not old.exists() and young.exists()


def test_damaged_session_kept_while_any_file_is_recent(storage):
    # Started 8 days ago, but still written to 6 days ago: retention not over.
    folder, start = damaged(storage, 8, b'broken\n')
    age(folder, start + timedelta(days=2))
    assert run(storage, now=NOW, apply=True) == [] and folder.exists()
    age(folder, NOW - timedelta(minutes=5))
    assert run(storage, now=NOW, apply=True) == [] and folder.exists()


@pytest.mark.parametrize('status', ['paid', 'processing', 'failed'])
def test_damaged_session_needed_by_an_order_is_kept(storage, status):
    folder, start = damaged(storage, 8, b'broken\n')
    age(folder, start + timedelta(minutes=30))
    store = OrderStore(storage / 'database' / 'orders.sqlite3')
    inside = start + timedelta(minutes=10)
    item = store.create(uuid4(), {'court': 'court01', 'mode': 'replay', 'delivery': 'combined', 'ranges': [
        {'start': inside.isoformat(), 'end': (inside + timedelta(seconds=30)).isoformat()}]},
        {'duration_seconds': 30, 'price_cents': 250, 'currency': 'BRL'})
    with store.connection() as db:
        db.execute('UPDATE orders SET status=? WHERE id=?', (status, item['id']))
    assert run(storage, now=NOW, apply=True) == [] and folder.exists()


def test_unknown_content_is_never_deleted(storage):
    folder, start = damaged(storage, 30, b'broken\n')
    (folder / 'notes.txt').write_text('operator')
    age(folder, start)
    linked, start = damaged(storage, 30, None)
    (linked / '000009.ts').symlink_to(folder / '000000.ts')
    age(folder, start)
    os.utime(linked, (start.timestamp(), start.timestamp()))
    assert run(storage, now=NOW, apply=True) == []
    assert (folder / 'notes.txt').exists() and linked.exists()


def test_damaged_substream_uses_its_own_48h_policy(storage):
    old, _ = damaged(storage, 3, None, court='substreams/court01')
    young, _ = damaged(storage, 1, None, court='substreams/court01')
    main, _ = damaged(storage, 3, None)
    run(storage, now=NOW, apply=True)
    assert not old.exists() and young.exists() and main.exists()


# --- A2 / decision 1: abandoned orders cannot block real buyers --------------

PRICE = {'duration_seconds': 30, 'price_cents': 250, 'currency': 'BRL'}


def pick(index=0):
    start = BASE + timedelta(minutes=index)
    return {'court': 'court01', 'mode': 'replay', 'delivery': 'combined',
            'ranges': [{'start': start.isoformat(), 'end': (start + timedelta(seconds=30)).isoformat()}]}


def test_abandoned_orders_free_capacity_after_thirty_minutes(tmp_path):
    store = OrderStore(tmp_path / 'database' / 'orders.sqlite3')
    first = store.create(uuid4(), pick(), PRICE)
    with store.connection() as db:
        row = tuple(db.execute('SELECT * FROM orders').fetchone())
        db.executemany('INSERT INTO orders VALUES (' + ','.join('?' * len(row)) + ')',
                       [tuple(str(uuid4()) if v == first['id'] else uuid4().hex if v == row[1] else v for v in row)
                        for _ in range(MAX_PENDING_ORDERS - 1)])
        columns = [r['name'] for r in db.execute('PRAGMA table_info(orders)')]
        assert columns[1] == 'token_hash'
    with pytest.raises(OrderCapacity):
        store.create(uuid4(), pick(1), PRICE)
    past = (datetime.now(UTC) - UNPAID_WINDOW).isoformat()
    with store.connection() as db:
        db.execute('UPDATE orders SET created_at=?', (past,))
        db.execute('UPDATE orders SET payment_hold=1 WHERE id=?', (first['id'],))
    assert store.create(uuid4(), pick(2), PRICE)['status'] == 'pending_payment'
    with store.connection() as db:
        # A possible charge is never closed by the clock.
        assert db.execute('SELECT status FROM orders WHERE id=?', (first['id'],)).fetchone()[0] == 'pending_payment'


def test_one_origin_cannot_fill_the_store(tmp_path):
    store = OrderStore(tmp_path / 'database' / 'orders.sqlite3')
    quota = OrderQuota(limit=3)
    made = [quota.create('203.0.113.1', store.unpaid, lambda i=i: store.create(uuid4(), pick(i), PRICE)) for i in range(3)]
    blocked = lambda: pytest.fail('must not reach the store')
    assert quota.create('203.0.113.1', store.unpaid, blocked) is None
    assert quota.create('203.0.113.2', store.unpaid, lambda: store.create(uuid4(), pick(9), PRICE))
    with store.connection() as db:
        db.execute("UPDATE orders SET status='paid' WHERE id=?", (made[0]['id'],))
        db.execute('UPDATE orders SET created_at=? WHERE id=?', ((datetime.now(UTC) - UNPAID_WINDOW).isoformat(), made[1]['id']))
    for index in (10, 11):
        assert quota.create('203.0.113.1', store.unpaid, lambda i=index: store.create(uuid4(), pick(i), PRICE))
    assert quota.create('203.0.113.1', store.unpaid, blocked) is None


def test_retry_of_an_existing_order_is_never_blocked_by_the_quota(tmp_path, monkeypatch):
    from recorder.catalog import Segment
    (tmp_path / 'a.ts').write_bytes(b'mocked')
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(tmp_path / 'a.ts', BASE, BASE + timedelta(hours=1))])
    monkeypatch.setattr('backend.main.OrderQuota', lambda: OrderQuota(limit=1))
    client = TestClient(create_app(tmp_path, test_payments=False, public_mode=False), client=('203.0.113.5', 1))
    def send(token, index=0):
        return client.post('/api/courts/court01/orders', json={'ranges': pick(index)['ranges']}, headers={'X-Order-Token': str(token)})
    token = uuid4()
    first = send(token)
    assert first.status_code == 201
    assert send(uuid4(), 1).status_code in (429, 503)
    assert send(token).json()['id'] == first.json()['id']


def test_quota_origin_needs_a_real_address():
    def origin(peer, header=None, trust=True):
        headers = [(b'cf-connecting-ip', header)] if header else []
        return OrderQuota.origin({'client': (peer, 1), 'headers': headers}, trust)
    assert origin('127.0.0.1') is None
    assert origin('127.0.0.1', b'203.0.113.7') == '203.0.113.7'
    assert origin('127.0.0.1', b'2001:db8:1:2::1') == origin('127.0.0.1', b'2001:db8:1:2:ffff::9')
    assert origin('127.0.0.1', b'203.0.113.7', trust=False) is None


# --- A3 / M1: no lost payment, no second charge, confirmed buyers first ------

def test_truncated_provider_response_is_a_payment_error(monkeypatch):
    class Cut:
        status = 200
        headers = {}
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def read(self, *_): raise http.client.IncompleteRead(b'{"id":')
    provider = pix.MercadoPagoSandbox('APP_USR' + 'x' * 20)
    monkeypatch.setattr(urllib.request, 'urlopen', lambda *a, **kw: Cut())
    monkeypatch.setattr(urllib.request.OpenerDirector, 'open', lambda *a, **kw: Cut())
    with pytest.raises(PixError):
        provider.get('ORDTSTabc')


@pytest.mark.parametrize('failure', [http.client.IncompleteRead(b''), RuntimeError('bug'), KeyError('id')])
def test_unexpected_create_failure_is_reconciled_without_second_charge(order, failure):
    store, oid, token = order
    provider = Fake(str(oid), accept_new=True)
    original = provider._request
    def broken(path, body=None, key=None):
        result = original(path, body, key)
        if path == '/v1/orders':
            raise failure
        return result
    provider._request = broken
    service = LivePixService(store, provider)
    with pytest.raises(PixError):
        service.start(oid, token, EMAIL)
    assert service.public(str(oid))['state'] == 'review'
    service.start(oid, token, EMAIL)
    provider.state = 'paid'
    service.reconcile()  # same process: no restart, no webhook
    assert store.get(oid, token)['status'] == 'paid'
    assert len([c for c in provider.calls if c[0] == '/v1/orders']) == 1


def test_interrupted_create_recovers_but_an_active_one_is_left_alone(order):
    store, oid, token = order
    provider = Fake(str(oid), accept_new=True)
    service = LivePixService(store, provider)
    entered, release = Event(), Event()
    original = provider._request
    def slow(path, body=None, key=None):
        if path == '/v1/orders':
            entered.set(); assert release.wait(5)
        return original(path, body, key)
    provider._request = slow
    thread = Thread(target=lambda: service.start(oid, token, EMAIL)); thread.start()
    assert entered.wait(5)
    service.settle_interrupted()
    assert service.public(str(oid))['state'] == 'creating'
    release.set(); thread.join(5)
    assert service.public(str(oid))['state'] == 'pending'
    with store.connection() as db:  # as left behind by a request that died
        db.execute("UPDATE pix_live SET state='creating',provider_id=NULL,payment_id=NULL")
    provider._request = original; provider.state = 'paid'
    service.reconcile()
    assert store.get(oid, token)['status'] == 'paid'
    assert len([c for c in provider.calls if c[0] == '/v1/orders']) == 1


def test_pix_starts_until_the_window_ends_and_then_keeps_the_provider_validity(order, monkeypatch):
    store, oid, token = order
    monkeypatch.undo()  # the real 30-minute rule, not the fixture clock
    provider = Fake(str(oid), accept_new=True)
    service = LivePixService(store, provider)
    def created(minutes):
        with store.connection() as db:
            db.execute('UPDATE orders SET created_at=?', ((datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(),))
    created(31)
    with pytest.raises(PixError):
        service.start(oid, token, EMAIL)
    assert not provider.calls
    created(29)
    service.start(oid, token, EMAIL)
    created(45)  # order window over, charge still valid at the provider
    assert store.get(oid, token)['status'] == 'pending_payment' and service.public(str(oid))['qr_code']
    provider.state = 'paid'; service.reconcile()
    assert store.get(oid, token)['status'] == 'paid'


class Many:
    """Live-shaped reads for several charges; records the order of the checks."""
    def __init__(self): self.seen = []; self.hook = None
    def get(self, provider_id):
        self.seen.append(provider_id)
        if self.hook: self.hook(provider_id)
        raise PixError('synthetic')


def charges(store, count, minutes=1, state='pending'):
    ids = []
    for index in range(count):
        item = store.create(uuid4(), pick(index), PRICE)
        provider_id = f'ORD{index:04}{state}'
        with store.connection() as db:
            db.execute('UPDATE orders SET payment_hold=1 WHERE id=?', (item['id'],))
            db.execute('INSERT INTO pix_live(order_id,provider_id,payment_id,state,started_at) VALUES (?,?,?,?,?)',
                       (item['id'], provider_id, f'PAY{index}{state}', state,
                        (datetime.now(UTC) - timedelta(minutes=minutes, seconds=count - index)).isoformat()))
        ids.append(provider_id)
    return ids


@pytest.fixture
def live(tmp_path):
    store = OrderStore(tmp_path / 'database' / 'orders.sqlite3')
    service = LivePixService(store, Fake('unused', accept_new=True))
    service.provider = Many()
    return store, service


def test_notified_payment_is_checked_before_the_backlog(live):
    store, service = live
    ids = charges(store, 20)
    service.notification(ids[-1])
    service.reconcile()
    assert service.provider.seen[0] == ids[-1]
    assert sorted(service.provider.seen) == sorted(ids)  # everyone once, nobody skipped


def test_notification_during_a_pass_jumps_the_queue(live):
    store, service = live
    ids = charges(store, 20)
    service.provider.hook = lambda pid: service.notification(ids[-1]) if pid == ids[0] else None
    service.reconcile()
    assert service.provider.seen[:2] == [ids[0], ids[-1]]


def test_slow_pass_is_bounded_and_resumes_with_the_least_recent(live, monkeypatch):
    store, service = live
    ids = charges(store, 6)
    monkeypatch.setattr(pix, 'SWEEP_SECONDS', .05)
    service.provider.hook = lambda _: time.sleep(.02)
    service.reconcile()
    first = list(service.provider.seen)
    assert 1 <= len(first) < 6
    for _ in range(8): service.reconcile()
    assert service.provider.seen[len(first)] == ids[len(first)]
    assert set(service.provider.seen) == set(ids)


def test_old_and_reviewed_charges_are_polled_less_but_never_abandoned(live):
    store, service = live
    reviewed = charges(store, 1, minutes=300, state='review')[0]
    service.reconcile(); service.reconcile()
    assert service.provider.seen == [reviewed]
    service.notification(reviewed); service.reconcile()
    assert service.provider.seen == [reviewed] * 2
    service._polled = {k: v - pix.POLL_REVIEW_SECONDS for k, v in service._polled.items()}
    service.reconcile()
    assert service.provider.seen == [reviewed] * 3


# --- M2: pending refunds are escalated, visible and never sent twice ---------

def failed_paid(order):
    store, oid, token = order
    provider = Fake(str(oid), accept_new=True)
    service = LivePixService(store, provider)
    service.start(oid, token, EMAIL); provider.state = 'paid'; service.reconcile()
    store.claim(); store.finish(str(oid), False)
    assert store.get(oid, token)['refund_state'] == 'queued'
    return store, oid, token, provider, service


def uncool(store):
    with store.connection() as db:
        db.execute('UPDATE orders SET refund_checked_at=NULL')


def refunds(provider):
    return len([c for c in provider.calls if c[0].endswith('/refund')])


def test_refund_done_in_the_provider_panel_is_escalated_then_recognized(order, tmp_path):
    store, oid, token, provider, service = failed_paid(order)
    provider.state = 'pending'  # provider no longer reports an approved payment
    service.reconcile_refunds()
    assert store.get(oid, token)['refund_state'] == 'review' and refunds(provider) == 0
    pending = snapshot(tmp_path, store, 10)['attention']
    assert pending['action_required'] == 1
    assert pending['items'][0] | {'since': ''} == {'id': str(oid), 'kind': 'refund', 'court': 'court01', 'price_cents': 250,
        'payment_source': 'pix_live', 'state': 'review', 'since': '', 'action_required': True}
    assert protected(tmp_path, datetime.now(UTC))['court01']  # source kept for a retry
    provider.state = 'refund'; uncool(store); service.reconcile_refunds()
    assert store.get(oid, token)['refund_state'] == 'confirmed' and refunds(provider) == 0
    assert snapshot(tmp_path, store, 10)['attention']['total'] == 0


def test_unconfirmed_refund_escalates_once_and_is_never_resubmitted(order, tmp_path):
    store, oid, token, provider, service = failed_paid(order)
    provider.ambiguous = True
    original = provider._request
    def lost(path, body=None, key=None):
        try: return original(path, body, key)
        finally: provider.state = 'paid' if path.endswith('/refund') else provider.state
    provider._request = lost
    service.reconcile_refunds()
    assert store.get(oid, token)['refund_state'] == 'submitted'
    data = snapshot(tmp_path, store, 10)['attention']
    assert data['total'] == 1 and data['action_required'] == 0  # automatic so far
    with store.connection() as db:
        db.execute("UPDATE order_events SET created_at=? WHERE event='refund_submitted'",
                   ((datetime.now(UTC) - pix.REFUND_ESCALATION).isoformat(),))
    for _ in range(3):
        uncool(store); service.reconcile_refunds()
    assert store.get(oid, token)['refund_state'] == 'review' and refunds(provider) == 1
    with store.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM order_events WHERE event='refund_review'").fetchone()[0] == 1


def test_uncertain_charge_is_visible_without_private_data(order, tmp_path):
    store, oid, token = order
    provider = Fake(str(oid), accept_new=True); provider.creation_ambiguous = True
    with pytest.raises(PixError):
        LivePixService(store, provider).start(oid, token, EMAIL)
    data = snapshot(tmp_path, store, 10)
    assert data['attention']['items'][0]['state'] == 'unbound'
    text = str(data)
    for secret in (EMAIL, str(token), OID, PID, '000201'):
        assert secret not in text


# --- M6: a full preview cache makes room instead of refusing for hours -------

@pytest.fixture
def cache(tmp_path):
    folder = tmp_path / 'previews' / 'api'
    folder.mkdir(parents=True)
    return PreviewCache(tmp_path, folder)


def preview(cache, seconds, size=100, name=None, suffix='.mp4'):
    path = cache.directory / f'{name or uuid4()}{suffix}'
    path.write_bytes(b'x' * size)
    os.utime(path, (time.time() - seconds,) * 2)
    return path


def test_reclaim_order_grace_and_unknown_files(cache):
    idle = EVICTION_GRACE_SECONDS + 60
    expired = preview(cache, PREVIEW_TTL_SECONDS + 1)
    oldest = preview(cache, idle + 300)
    watched = preview(cache, idle + 600)
    newer = preview(cache, idle)
    playing = preview(cache, 5)
    unknown = preview(cache, idle + 900, name='keep-me')
    cache.touch(UUID(watched.stem))
    assert cache.reclaim(500) == 2  # 600 bytes, low watermark at 450
    assert not expired.exists() and not oldest.exists()
    assert all(p.exists() for p in (watched, newer, playing, unknown))
    cache.reclaim(1)
    assert not newer.exists()
    assert all(p.exists() for p in (watched, playing, unknown))


def test_background_reclaim_never_drops_recent_previews(cache):
    expired, idle = preview(cache, PREVIEW_TTL_SECONDS + 1), preview(cache, EVICTION_GRACE_SECONDS * 4)
    assert cache.reclaim(1, background=True) == 1
    assert not expired.exists() and idle.exists()


def test_the_second_day_gives_way_to_the_first(cache, monkeypatch):
    monkeypatch.setattr('backend.preview_cache.preview_shortage', lambda _: 0)
    yesterday, watched = preview(cache, PREVIEW_SPARE_SECONDS + 600), preview(cache, PREVIEW_SPARE_SECONDS + 900)
    playing = preview(cache, PREVIEW_SPARE_SECONDS + 1200)
    today = preview(cache, EVICTION_GRACE_SECONDS * 4)
    cache.used[UUID(watched.stem)] = time.time() - EVICTION_GRACE_SECONDS - 60  # used after today's
    cache.touch(UUID(playing.stem))
    assert cache.reclaim(1000, background=True) == 0  # everything fits: 48 hours are kept
    assert cache.reclaim(380) == 1 and not yesterday.exists()
    assert cache.reclaim(1, background=True) == 1 and not watched.exists()
    assert playing.exists() and today.exists()


def test_a_disk_below_its_reserve_gives_up_the_second_day_only(cache, monkeypatch):
    yesterday, today = preview(cache, PREVIEW_SPARE_SECONDS + 600), preview(cache, EVICTION_GRACE_SECONDS * 4)
    monkeypatch.setattr('backend.preview_cache.preview_shortage', lambda _: 1000)
    assert cache.reclaim(10**9) == 1
    assert not yesterday.exists() and today.exists()


def test_buyer_gets_a_preview_when_the_cache_is_full(tmp_path, monkeypatch):
    from recorder.catalog import Segment
    (tmp_path / 'a.ts').write_bytes(b'mocked')
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(tmp_path / 'a.ts', BASE, BASE + timedelta(hours=1))])
    monkeypatch.setattr(guard, 'PREVIEW_CACHE_MAX_BYTES', 1000)
    monkeypatch.setattr(guard, 'PREVIEW_FREE_RESERVE_BYTES', 0)
    monkeypatch.setattr('backend.main.export_ranges', lambda *a, **kw: a[-1])
    monkeypatch.setattr('backend.main.generate_preview', lambda raw, dest, **kw: dest.write_bytes(b'new') and dest)
    client = TestClient(create_app(tmp_path, test_payments=False, public_mode=False), raise_server_exceptions=False)
    (tmp_path / 'previews' / 'api').mkdir(parents=True, exist_ok=True)
    folder = PreviewCache(tmp_path, tmp_path / 'previews' / 'api')
    body = {'start': BASE.isoformat(), 'end': (BASE + timedelta(seconds=30)).isoformat()}
    recent = preview(folder, 5, size=1000)
    assert client.post('/api/courts/court01/preview', json=body).status_code == 503
    assert recent.exists()  # possibly playing: refuse rather than break it
    os.utime(recent, (time.time() - EVICTION_GRACE_SECONDS - 60,) * 2)
    assert client.post('/api/courts/court01/preview', json=body).status_code == 200
    assert not recent.exists()


# --- M7: the panel names the real payment environment ------------------------

def test_environment_follows_the_ledger(tmp_path):
    store = OrderStore(tmp_path / 'database' / 'orders.sqlite3')
    assert snapshot(tmp_path, store, 10)['payment_environment'] == 'test'
    LivePixService(store, Fake('unused'))
    assert snapshot(tmp_path, store, 10)['payment_environment'] == 'production'
    client = admin(tmp_path)
    page, script = client.get('/admin').text, client.get('/admin/app.js').text
    assert 'Ambiente de teste' not in page and 'id="environment"' in page
    assert "value==='production'" in script and 'innerHTML' not in script
    assert client.get('/api/admin/overview').status_code == 401
    assert login(client).status_code == 200
    assert client.get('/api/admin/overview', headers=AUTH).json()['payment_environment'] == 'production'
