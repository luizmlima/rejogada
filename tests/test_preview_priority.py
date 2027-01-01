"""With ARENA_PREVIEW_PRIORITY=1, people first: over optional work and over filling memory."""
from datetime import UTC, datetime, timedelta
from threading import Event, Thread
import time

from fastapi.testclient import TestClient

from backend.preview_turn import AHEAD_DELAY, PreviewTurn
from test_preview_backlog import application
from test_preview_pair_service import ask
from video_worker import encoding


def queue(turn, name, delay, order, threads):
    def visitor():
        mine = turn.acquire(5, key=name, delay=delay)
        order.append(name)
        if mine:  # None: somebody has just prepared the same block
            turn.release(name)
    size = len(turn.queue)
    threads.append(Thread(target=visitor))
    threads[-1].start()
    while len(turn.queue) == size:
        time.sleep(.001)


def test_who_needs_the_block_now_goes_before_who_fills_the_memory_but_not_forever():
    clock = [0.0]
    turn, order, threads = PreviewTurn(lambda: clock[0]), [], []
    assert turn.try_acquire()
    queue(turn, 'memory', AHEAD_DELAY, order, threads)
    queue(turn, 'shared', AHEAD_DELAY, order, threads)
    clock[0] = 5
    queue(turn, 'now', 0, order, threads)
    clock[0] = 6
    queue(turn, 'shared', 0, order, threads)  # somebody else needs the same block already
    clock[0] = AHEAD_DELAY + 1
    queue(turn, 'late', 0, order, threads)
    turn.release()
    for thread in threads:
        thread.join(5)
    assert [name for n, name in enumerate(order) if name not in order[:n]] == ['now', 'shared', 'memory', 'late']


def test_optional_block_stops_for_a_visitor_once_and_is_finished_the_next_time(tmp_path, monkeypatch):
    monkeypatch.setenv('ARENA_PREVIEW_PRIORITY', '1')
    # Recent blocks: the older ones stop always, as nobody is around when they run.
    recent = (datetime.now(UTC) - timedelta(minutes=4)).replace(second=0, microsecond=0)
    if recent.minute >= 58:
        recent -= timedelta(minutes=2)  # both minutes inside one clock hour
    start, alone, _, app = application(tmp_path, monkeypatch, option='0', start=recent)
    begun, runs = Event(), []

    def generate(source, output, clip):
        needed = encoding._give_way.get()
        optional = encoding._background.get()
        runs.append((clip.start, optional, needed is not None and (optional or needed())))
        if optional and needed is not None:
            begun.set()
            limit = time.monotonic() + 3
            while time.monotonic() < limit:
                if needed():
                    raise encoding.VideoPreempted('x')
                time.sleep(.01)
        output.write_bytes(b'watermarked')
    monkeypatch.setattr('backend.main.generate_preview', generate)
    with TestClient(app) as client:
        assert begun.wait(15)
        asked = time.monotonic()
        assert ask(client, start, 0).status_code == 200
        assert time.monotonic() - asked < 1.5
        limit = time.monotonic() + 15
        while (30.0, True, False) not in runs and time.monotonic() < limit:
            time.sleep(.05)
    assert runs[:2] == [(30, True, True), (0, False, False)]
    assert (30, True, False) in runs  # not stopped a second time


def test_optional_export_stops_once_for_who_waits_and_never_after_being_paid(tmp_path, monkeypatch):
    from uuid import UUID
    from backend import fulfillment
    from backend.orders import OrderStore
    from backend.speculative import Speculative
    from test_r2_speculative import create_order
    monkeypatch.setenv('ARENA_PREVIEW_PRIORITY', '1')
    monkeypatch.setattr(fulfillment, 'video_wanted', lambda: True)
    store, stop, attempts = OrderStore(tmp_path / 'orders.sqlite3'), Event(), []
    optional = Speculative(store)
    orders = [create_order(store) for _ in range(2)]
    paid = orders[1][0]['id']

    def fulfill(storage, order):
        needed = encoding._give_way.get()
        if order['id'] == paid:
            store.mark_test_paid(UUID(paid), orders[1][1])
        attempts.append((order['id'] == paid, needed is not None and needed()))
        if attempts[-1][1]:
            raise encoding.VideoPreempted('x')
        if len(attempts) >= 3:
            stop.set()
    monkeypatch.setattr(fulfillment, 'fulfill', fulfill)
    for order, _ in orders:
        assert optional.schedule(order)
    thread = Thread(target=fulfillment.worker, args=(tmp_path, store, stop, optional))
    thread.start()
    thread.join(10)
    stop.set()
    # The first one stops, is finished in the next try, and the paid one never stops.
    assert attempts == [(False, True), (False, False), (True, False)]


def test_a_command_that_gives_way_is_killed_and_others_keep_their_errors():
    import subprocess
    begun = time.monotonic()
    with encoding.give_way(lambda: time.monotonic() - begun > .3):
        try:
            encoding.run_process(['sleep', '20'], timeout=30)
            raise AssertionError
        except encoding.VideoPreempted:
            assert time.monotonic() - begun < 3
    with encoding.give_way(lambda: False):
        assert encoding.run_process(['echo', 'ok'], timeout=5).stdout == 'ok\n'
        for command, error in ((['false'], subprocess.CalledProcessError), (['sleep', '5'], subprocess.TimeoutExpired)):
            try:
                encoding.run_process(command, timeout=.2)
                raise AssertionError
            except error:
                pass
