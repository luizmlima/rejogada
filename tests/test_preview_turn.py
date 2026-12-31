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
