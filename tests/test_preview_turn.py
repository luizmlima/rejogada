"""The preview queue: arrival order, and nobody encodes for who left."""
import asyncio
from threading import Event, Thread
import time

from backend.preview_turn import PreviewTurn
from backend.public_security import ABANDONED, PublicGuard


def test_turns_follow_arrival_and_optional_work_never_passes_ahead():
    turn, order, threads = PreviewTurn(), [], []
    assert turn.try_acquire()

    def visitor(n):
        assert turn.acquire(5)
        order.append(n)
        time.sleep(.01)
        turn.release()
    for n in range(6):
        threads.append(Thread(target=visitor, args=(n,)))
        threads[-1].start()
        while len(turn.queue) <= n:
            time.sleep(.001)
    assert not turn.try_acquire()
    turn.release()
    for thread in threads:
        thread.join()
    assert order == list(range(6))
    assert turn.try_acquire()


def test_who_left_or_waited_too_long_frees_the_place():
    turn, left = PreviewTurn(), Event()
    assert turn.acquire(0) and not turn.acquire(0) and not turn.acquire(.05)
    result = []
    waiting = Thread(target=lambda: result.append(turn.acquire(30, left)))
    waiting.start()
    left.set()
    waiting.join(2)
    assert result == [False] and not turn.queue
    # Leaving at the very moment of the turn passes it on.
    waiting = Thread(target=lambda: result.append(turn.acquire(30, left)))
    waiting.start()
    turn.release()
    waiting.join(2)
    assert turn.try_acquire()


def test_guard_reports_a_disconnected_visitor_and_frees_the_slot(monkeypatch):
    monkeypatch.setenv('ARENA_PREVIEW_PARALLEL_HITS', '1')
    seen = []

    async def app(scope, receive, send):
        assert (await receive())['body'] == b'{}'
        for _ in range(100):
            if scope[ABANDONED].is_set():
                seen.append(True)
                return
            await asyncio.sleep(.01)
    guard = PublicGuard(app)

    async def run():
        messages = [{'type': 'http.request', 'body': b'{}', 'more_body': False}]

        async def receive():
            if messages:
                return messages.pop()
            await asyncio.sleep(.05)
            return {'type': 'http.disconnect'}

        async def send(_):
            pass
        scope = {'type': 'http', 'method': 'POST', 'path': '/api/courts/court01/preview', 'client': ('10.0.0.1', 1),
                 'headers': [(b'content-type', b'application/json')]}
        await guard(scope, receive, send)
    asyncio.run(run())
    assert seen == [True]
    assert guard.preview_slots._value == guard.preview_slots._initial_value


def waiting(turn, results, name, key, timeout=5, abandoned=None):
    before = len(turn.queue)

    def visitor():
        results[name] = turn.acquire(timeout, abandoned, key)
    thread = Thread(target=visitor)
    thread.start()
    limit = time.monotonic() + 2
    while len(turn.queue) <= before and thread.is_alive() and time.monotonic() < limit:
        time.sleep(.001)
    return thread


def test_everybody_waiting_for_the_prepared_block_is_served_at_once():
    turn, results = PreviewTurn(), {}
    assert turn.acquire(0, key='a')
    same = [waiting(turn, results, n, 'a') for n in ('a1', 'a2')]
    other = waiting(turn, results, 'b', 'b')
    turn.release('a')
    for thread in (*same, other):
        thread.join(2)
    assert results == {'a1': None, 'a2': None, 'b': True}
    assert turn.busy and not turn.queue
    turn.release('b')
    assert turn.try_acquire()


def test_a_failed_block_is_tried_by_the_next_one_waiting_for_it():
    turn, results = PreviewTurn(), {}
    assert turn.acquire(0, key='a')
    thread = waiting(turn, results, 'a1', 'a')
    turn.release()
    thread.join(2)
    assert results == {'a1': True} and turn.busy


def test_waiting_too_long_or_a_full_server_keeps_the_place_of_the_block():
    now = [100.0]
    turn, results = PreviewTurn(lambda: now[0]), {}
    assert turn.acquire(0, key='a')
    assert turn.acquire(.01, key='late') is False
    now[0] += 1
    turn.keep('refused')
    now[0] += 1
    new = waiting(turn, results, 'new', 'new')
    back = waiting(turn, results, 'refused', 'refused')
    first = waiting(turn, results, 'late', 'late')
    assert [w.key for w in turn.queue] == ['late', 'refused', 'new']
    for thread, name in ((first, 'late'), (back, 'refused'), (new, 'new')):
        turn.release()
        thread.join(2)
        assert results[name] is True
    assert not turn.kept


def test_a_kept_place_expires_and_leaving_the_page_keeps_nothing():
    now, gone = [100.0], Event()
    turn = PreviewTurn(lambda: now[0])
    assert turn.acquire(0, key='a')
    assert turn.acquire(.01, key='late') is False and turn.kept
    now[0] += 31
    gone.set()
    assert turn.acquire(5, gone, 'left') is False
    assert not turn.kept and not turn.queue


def test_a_full_queue_still_serves_a_block_already_prepared(tmp_path, monkeypatch):
    """Physical run of 31/12/2026: 77% of the refusals with a warm cache were for ready blocks."""
    from datetime import UTC, datetime, timedelta
    import httpx
    from backend.main import create_app
    from backend.public_security import PREVIEW_ADMISSION_SLOTS
    from recorder.catalog import Segment
    start = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=20)
    source = tmp_path / 'main.ts'
    source.write_bytes(b'closed')
    segments = [Segment(source, start + timedelta(minutes=i), start + timedelta(minutes=i + 1)) for i in range(12)]
    monkeypatch.setenv('ARENA_PREVIEW_PARALLEL_HITS', '1')
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: segments)
    started, release, encoded = Event(), Event(), []

    def generate(source, output, clip):
        encoded.append(clip.start)
        if len(encoded) > 1:
            started.set()
            assert release.wait(10)
        output.write_bytes(b'watermarked')
    monkeypatch.setattr('backend.main.generate_preview', generate)

    async def run():
        transport = httpx.ASGITransport(app=create_app(tmp_path))
        async with httpx.AsyncClient(transport=transport, base_url='http://test', timeout=20) as client:
            def ask(minute):
                begin = start + timedelta(minutes=minute)
                return client.post('/api/courts/court01/preview', json={'start': begin.isoformat(), 'end': (begin + timedelta(seconds=30)).isoformat()})
            assert (await ask(0)).status_code == 200
            queue = [asyncio.create_task(ask(minute)) for minute in range(1, PREVIEW_ADMISSION_SLOTS + 1)]
            try:
                assert await asyncio.to_thread(started.wait, 5)
                await asyncio.sleep(.1)
                assert (await ask(0)).status_code == 200
                refused = await ask(11)
                assert refused.status_code == 503 and refused.headers['retry-after'] == '5'
                assert len(encoded) == 2
            finally:
                release.set()
                answers = await asyncio.gather(*queue)
            assert all(a.status_code == 200 for a in answers)
            assert (await ask(11)).status_code == 200
    asyncio.run(run())
    assert len(encoded) == PREVIEW_ADMISSION_SLOTS + 2


def test_visitors_of_the_same_block_do_not_wait_for_the_others(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from recorder.catalog import Segment
    start = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=5)
    source = tmp_path / 'main.ts'
    source.write_bytes(b'closed')
    monkeypatch.setenv('ARENA_PREVIEW_PARALLEL_HITS', '1')
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(source, start, start + timedelta(minutes=2))])
    first, second = Event(), Event()

    def generate(source, output, clip):
        assert (first if clip.start == 0 else second).wait(10)
        output.write_bytes(b'watermarked')
    monkeypatch.setattr('backend.main.generate_preview', generate)
    client = TestClient(create_app(tmp_path))
    done = []

    def ask(name, second_of):
        begin = start + timedelta(seconds=second_of)
        answer = client.post('/api/courts/court01/preview', json={'start': begin.isoformat(), 'end': (begin + timedelta(seconds=30)).isoformat()})
        done.append((name, answer.status_code))
    threads = []
    for name, at in (('a', 0), ('b', 30), ('a again', 0)):
        threads.append(Thread(target=ask, args=(name, at)))
        threads[-1].start()
        time.sleep(.2)
    first.set()
    threads[0].join(5)
    threads[2].join(5)
    assert sorted(done) == [('a', 200), ('a again', 200)]  # while "b" is still being encoded
    second.set()
    threads[1].join(5)
    assert ('b', 200) in done
