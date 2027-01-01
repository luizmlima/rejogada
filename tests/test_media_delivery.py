import asyncio
from uuid import uuid4

from fastapi.testclient import TestClient
from starlette.responses import Response
from backend.main import create_app
from backend.media_delivery import FairSlots, MediaDelivery, Pacer, read_metrics, write_metrics
from backend.public_security import VISIT_COOKIE, PublicGuard


def test_pacer_aggregate_reservations_without_idle_burst():
    now = [10.0]
    p = Pacer(8, lambda: now[0])
    assert p.reserve(1_000_000) == 11
    assert p.reserve(1_000_000) == 12
    now[0] = 100
    assert p.reserve(1_000_000) == 101


def test_video_ranges_keep_exact_bytes_and_private_headers(tmp_path):
    folder = tmp_path/'previews'/'api'; folder.mkdir(parents=True)
    identifier = uuid4(); data = b'0123456789'*1000
    (folder/f'{identifier}.mp4').write_bytes(data)
    with TestClient(create_app(tmp_path)) as client:
        path = f'/api/previews/{identifier}'
        full = client.get(path)
        assert full.status_code == 200 and full.content == data
        partial = client.get(path, headers={'Range':'bytes=10-29'})
        assert partial.status_code == 206 and partial.content == data[10:30]
        assert partial.headers['content-range'] == f'bytes 10-29/{len(data)}'
        assert partial.headers['cache-control'] == 'no-store'
        assert client.get(path, headers={'Range':'bytes=999999-'}).status_code == 416


def test_disconnect_stops_pacing_and_releases_transfer(monkeypatch):
    monkeypatch.setenv('ARENA_MEDIA_PREVIEW_STREAM_MBPS','1')
    async def run():
        media = MediaDelivery()
        incoming = asyncio.Queue()
        incoming.put_nowait({'type':'http.request'})
        sent = []
        async def send(message):
            sent.append(message)
            if message['type'] == 'http.response.start':
                incoming.put_nowait({'type':'http.disconnect'})
        async def app(scope, receive, send):
            assert 'http.response.pathsend' not in scope['extensions']
            await Response(b'x'*200000, media_type='video/mp4')(scope,receive,send)
        await asyncio.wait_for(media.serve(app,{'type':'http','method':'GET','extensions':{'http.response.pathsend':{}}},incoming.get,send,'preview'),1)
        assert media.active['preview'] == 0
        assert media.interrupted['preview'] == 1
        assert media.bytes['preview'] == 0
    asyncio.run(run())


def test_pacing_preserves_body_and_counts_only_media():
    async def run():
        media = MediaDelivery()
        queue = asyncio.Queue(); sent = []
        async def send(msg): sent.append(msg)
        async def app(scope, receive, send):
            await Response(b'X'*10000,media_type='video/mp4')(scope,receive,send)
        await media.serve(app,{'type':'http','method':'GET'},queue.get,send,'download')
        assert b''.join(m.get('body',b'') for m in sent) == b'X'*10000
        assert media.completed['download'] == 1 and media.active['download'] == 0
        assert media.bytes['download'] == 10000 and media.bytes['preview'] == 0
        async def error(scope,receive,send):
            await Response(b'error',status_code=404)(scope,receive,send)
        await media.serve(error,{'type':'http','method':'GET'},queue.get,send,'download')
        assert media.bytes['download'] == 10000
    asyncio.run(run())


def test_separate_admission_slots_preserve_preview_and_health(monkeypatch):
    monkeypatch.setattr('backend.media_delivery.SLOT_WAIT_SECONDS', .1)
    async def run():
        async def app(scope,receive,send):
            await Response(b'OK', media_type='video/mp4')(scope,receive,send)
        guard = PublicGuard(app, media=MediaDelivery())
        orders = [[n] for n in range(5)]
        assert all(guard.download_slots.take(t) for t in orders)
        async def call(path):
            sent = []
            incoming = asyncio.Queue()
            async def send(msg): sent.append(msg)
            await guard({'type':'http','method':'GET','path':path,'headers':[],'client':('local',1)},incoming.get,send)
            return sent[0]['status']
        assert await call('/api/downloads/order/file.mp4') == 503
        assert await call('/api/previews/file') == 200
        assert await call('/api/health') == 200
        for t in orders: guard.download_slots.release(t)
    asyncio.run(run())


def test_telemetry_freshness_and_no_identifiers(tmp_path):
    media = MediaDelivery(); media.bytes['preview'] = 125000
    payload = media.sample({'preview':0,'download':0},1)
    assert payload['groups']['preview']['mbps'] == 1
    write_metrics(tmp_path,payload)
    assert read_metrics(tmp_path,payload['updated_at']) == payload
    assert read_metrics(tmp_path,payload['updated_at']+21) is None
    assert set(payload) == {'updated_at','started_at','groups'}


def test_still_preview_counts_toward_preview_bandwidth():
    async def run():
        media = MediaDelivery()
        incoming = asyncio.Queue()
        sent = []
        async def send(message):
            sent.append(message)
        async def app(scope, receive, send):
            await Response(b'j'*4096, media_type='image/jpeg')(scope, receive, send)
        await media.serve(app, {'type':'http','method':'GET'}, incoming.get, send, 'preview')
        assert b''.join(m.get('body',b'') for m in sent) == b'j'*4096
        assert media.bytes['preview'] == 4096 and media.completed['preview'] == 1
    asyncio.run(run())


def test_r2_redirect_not_blocked_by_local_transfer_slots(monkeypatch):
    monkeypatch.setattr('backend.media_delivery.SLOT_WAIT_SECONDS', .1)
    async def run():
        from starlette.responses import RedirectResponse
        media = MediaDelivery()
        async def app(scope,receive,send):
            if scope['path'].endswith('/cloud'):
                await RedirectResponse('https://example.invalid/signed',status_code=307)(scope,receive,send)
            else:
                await Response(b'video',media_type='video/mp4')(scope,receive,send)
        guard=PublicGuard(app,media=media)
        previews = [[n] for n in range(8)]
        assert all(guard.media_slots.take(t) for t in previews)
        orders = [[n] for n in range(5)]
        assert all(guard.download_slots.take(t) for t in orders)
        async def call(path):
            messages=[]; incoming=asyncio.Queue()
            async def send(msg): messages.append(msg)
            await guard({'type':'http','method':'GET','path':path,'headers':[],'client':('127.0.0.1',1)},incoming.get,send)
            return messages
        for prefix in ('/api/previews/', '/api/downloads/'):
            redirect=await call(prefix+'cloud')
            assert redirect[0]['status']==307
            busy=await call(prefix+'local')
            assert busy[0]['status']==503
            assert dict(busy[0]['headers'])[b'retry-after']==b'5'
            assert b'video' not in b''.join(m.get('body',b'') for m in busy)
        for t in previews: guard.media_slots.release(t)
        for t in orders: guard.download_slots.release(t)
        assert (await call('/api/previews/local'))[0]['status']==200
        assert (await call('/api/downloads/local'))[0]['status']==200
        assert media.active=={'preview':0,'download':0}
        previews = [[n] for n in range(8)]
        assert all(guard.media_slots.take(t) for t in previews)
        orders = [[n] for n in range(5)]
        assert all(guard.download_slots.take(t) for t in orders)
    asyncio.run(run())


def test_a_transfer_waits_briefly_for_a_slot_instead_of_being_refused():
    async def run():
        media, slots, other = MediaDelivery(), FairSlots(1, 1), ['other']

        async def app(scope, receive, send):
            await Response(b'x' * 1000, media_type='video/mp4')(scope, receive, send)

        async def call(incoming):
            sent = []

            async def send(message):
                sent.append(message)
            await media.serve(app, {'type': 'http', 'method': 'GET'}, incoming.get, send, 'preview', slots=slots, session='me')
            return sent
        assert slots.take(other)
        waiting = asyncio.create_task(call(asyncio.Queue()))
        await asyncio.sleep(.2)
        assert not waiting.done() and media.active['preview'] == 0
        # Who leaves while waiting takes no slot and counts as no transfer.
        left = asyncio.Queue()
        left.put_nowait({'type': 'http.disconnect'})
        assert await asyncio.wait_for(call(left), 1) == []
        assert media.interrupted['preview'] == 0
        assert len(slots.waiting) == 1  # who left is no longer in the way
        slots.release(other)
        sent = await asyncio.wait_for(waiting, 2)
        assert sent[0]['status'] == 200 and b''.join(m.get('body', b'') for m in sent) == b'x' * 1000
        assert slots.take(other) and media.completed['preview'] == 1
    asyncio.run(run())


def test_optional_total_ceiling_covers_previews_and_downloads_together(monkeypatch):
    import time
    assert MediaDelivery().total is None
    monkeypatch.setenv('ARENA_MEDIA_TOTAL_MBPS', '8')
    monkeypatch.setenv('ARENA_MEDIA_PREVIEW_STREAM_MBPS', '100')
    monkeypatch.setenv('ARENA_MEDIA_PREVIEW_MBPS', '100')
    monkeypatch.setenv('ARENA_MEDIA_DOWNLOAD_STREAM_MBPS', '100')
    monkeypatch.setenv('ARENA_MEDIA_DOWNLOAD_MBPS', '100')

    async def run():
        media = MediaDelivery()

        async def app(scope, receive, send):
            await Response(b'x' * 250_000, media_type='video/mp4')(scope, receive, send)

        async def send(_):
            pass
        begun = time.monotonic()
        await asyncio.gather(*(media.serve(app, {'type': 'http', 'method': 'GET'}, asyncio.Queue().get, send, kind) for kind in ('preview', 'download')))
        # 500 kB at 8 Mbps take 0.5 s; each limit alone would allow 0.02 s.
        assert .45 < time.monotonic() - begun < 1.5
        assert media.completed == {'preview': 1, 'download': 1}
    asyncio.run(run())


def test_bandwidth_idle_in_r2_uploads_is_lent_and_returned(tmp_path, monkeypatch):
    from backend.r2_cache import PREFIX, Config, R2Cache
    cloud = R2Cache(tmp_path, Config('a' * 32, 'rejogada-homologacao'), None)
    assert cloud.idle_mbps() == 8
    cloud.inflight[PREFIX + 'previews/x'] = 1
    assert cloud.idle_mbps() == 5
    cloud.inflight[PREFIX + 'orders/x'] = 1
    assert cloud.idle_mbps() == 0
    cloud.inflight.clear()
    monkeypatch.setenv('ARENA_MEDIA_BORROW_R2', '1')
    assert MediaDelivery(idle_mbps=cloud.idle_mbps).idle_mbps is None  # only with a total
    monkeypatch.setenv('ARENA_MEDIA_TOTAL_MBPS', '28')

    async def rate():
        media = MediaDelivery(idle_mbps=cloud.idle_mbps)
        async def send(message): pass
        async def app(scope, receive, send):
            await Response(b'x' * 1000, media_type='video/mp4')(scope, receive, send)
        await media.serve(app, {'type': 'http', 'method': 'GET'}, asyncio.Queue().get, send, 'preview')
        return media.total.rate * 8 / 1e6
    assert asyncio.run(rate()) == 36
    cloud.inflight[PREFIX + 'orders/x'] = 1
    assert asyncio.run(rate()) == 31
    monkeypatch.delenv('ARENA_MEDIA_BORROW_R2')
    assert asyncio.run(rate()) == 28


def test_transfer_places_are_shared_by_session():
    slots = FairSlots(4, 2)
    greedy = [['greedy'] for _ in range(5)]
    assert [slots.take(t) for t in greedy] == [True, True, False, False, False]
    # Two places are free although greedy has been waiting for longer.
    first, second, third = ['a'], ['b'], ['a']
    assert slots.take(first) and slots.take(second) and not slots.take(third)
    fourth = ['c']
    assert not slots.take(fourth)
    slots.release(greedy[0])
    assert not slots.take(greedy[2]) and not slots.take(third)  # 'c' has nothing yet
    assert slots.take(fourth)
    slots.release(second)
    assert not slots.take(third) and slots.take(greedy[2])  # the same number: who waits longest
    for ticket in (*greedy[3:], third):
        slots.leave(ticket)
    for ticket in (greedy[1], greedy[2], first, fourth):
        slots.release(ticket)
    assert not slots.held and not slots.waiting


def test_one_visitor_cannot_take_the_transfers_of_others_on_the_same_wifi(monkeypatch):
    monkeypatch.setattr('backend.media_delivery.SLOT_WAIT_SECONDS', .2)

    async def run():
        over = asyncio.Event()

        async def app(scope, receive, send):
            await send({'type': 'http.response.start', 'status': 200, 'headers': [(b'content-type', b'video/mp4')]})
            await over.wait()
            await send({'type': 'http.response.body', 'body': b'x', 'more_body': False})
        guard = PublicGuard(app, media=MediaDelivery())

        async def call(path, visit=None):
            sent, incoming = [], asyncio.Queue()
            headers = [(b'cookie', f'a=b; {VISIT_COOKIE}={visit}'.encode())] if visit else []

            async def send(message):
                sent.append(message)
            await guard({'type': 'http', 'method': 'GET', 'path': path, 'headers': headers, 'client': ('10.0.0.1', 1)}, incoming.get, send)
            return sent[0]['status']
        block, order = '/api/previews/x', '/api/downloads/00000000-0000-4000-8000-00000000000{}/f.mp4'
        calls = [asyncio.create_task(call(block, 'g' * 22)) for _ in range(7)]
        calls += [asyncio.create_task(call(block, 'abcdef'[n] * 22)) for n in range(6)]
        calls += [asyncio.create_task(call(order.format(1))) for _ in range(5)] + [asyncio.create_task(call(order.format(n))) for n in (2, 3)]
        await asyncio.sleep(.5)
        over.set()
        answers = await asyncio.gather(*calls)
        assert sorted(answers[:7]) == [200] * 2 + [503] * 5
        assert answers[7:13] == [200] * 6  # six people, one address
        assert sorted(answers[13:18]) == [200] * 3 + [503] * 2 and answers[18:] == [200] * 2
        # Without the cookie (or with an invented format), together they are one visitor.
        over.clear()
        calls = [asyncio.create_task(call(block, v)) for v in (None, None, 'short', None)]
        await asyncio.sleep(.5)
        over.set()
        assert sorted(await asyncio.gather(*calls)) == [200] * 2 + [503] * 2
        assert not guard.media_slots.held and not guard.media_slots.waiting
    asyncio.run(run())


def test_the_session_number_is_given_once_and_only_to_the_api(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        assert 'set-cookie' not in client.get('/api/health').headers
        given = client.get('/api/courts').headers['set-cookie']
        assert given.startswith(VISIT_COOKIE + '=') and 'HttpOnly' in given and 'SameSite=Strict' in given and 'Path=/api' in given
        assert 'expires' not in given.lower() and 'max-age' not in given.lower()
        assert 'set-cookie' not in client.get('/api/courts').headers


def test_limits_do_not_add_up(monkeypatch):
    """10 Mbps for a purchase are 10, even with other ceilings above it."""
    import time
    monkeypatch.setenv('ARENA_MEDIA_TOTAL_MBPS', '28')
    monkeypatch.setenv('ARENA_MEDIA_DOWNLOAD_MBPS', '36')

    async def run():
        media = MediaDelivery()

        async def app(scope, receive, send):
            await Response(b'x' * 1_250_000, media_type='video/mp4')(scope, receive, send)

        async def send(_):
            pass
        begun = time.monotonic()
        await media.serve(app, {'type': 'http', 'method': 'GET'}, asyncio.Queue().get, send, 'download')
        # One after the other, the three waits took 1.63 s.
        assert .95 < time.monotonic() - begun < 1.35
    asyncio.run(run())
