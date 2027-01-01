"""A second preview at once: only by option, without purchases, and while it pays off."""
from threading import Event, Lock, Thread
import time

from fastapi.testclient import TestClient
import pytest

from backend.preview_capacity import CLOSED_SECONDS, HOT_C, MIN_AVAILABLE_KB, SAMPLES, SecondLane
from backend.preview_turn import PreviewTurn
from test_preview_backlog import application
from test_preview_pair_service import ask
from video_worker import encoding


def lane(clock, free=lambda: True, heat=lambda: 60, memory=lambda: 4 * MIN_AVAILABLE_KB, limit=2):
    return SecondLane(limit, free, lambda: clock[0], heat, memory)


def test_it_closes_for_purchases_heat_and_memory():
    clock, free, heat, memory = [0.0], [True], [60], [4 * MIN_AVAILABLE_KB]
    second = lane(clock, lambda: free[0], lambda: heat[0], lambda: memory[0])
    assert second.lanes() == 2
    free[0] = False
    assert second.lanes() == 1
    free[0], heat[0] = True, HOT_C
    clock[0] += 5
    assert second.lanes() == 1
    heat[0], memory[0] = None, MIN_AVAILABLE_KB - 1
    clock[0] += 5
    assert second.lanes() == 1
    memory[0] = None  # nothing known: the measured gain decides
    clock[0] += 5
    assert second.lanes() == 2
    assert lane(clock, limit=1).lanes() == 1
    with pytest.raises(ValueError):
        lane(clock, limit=3)


def test_it_closes_when_two_at_once_are_not_faster_and_tries_again_later():
    clock = [0.0]
    good, bad = lane(clock), lane(clock)
    for _ in range(SAMPLES):
        for second, seconds in ((good, 6), (bad, 7.5)):
            second.record(4, False)
            second.record(seconds, True)
    assert good.lanes() == 2 and bad.lanes() == 1 and bad.status()['closed_times'] == 1
    clock[0] += CLOSED_SECONDS
    assert bad.lanes() == 2


def test_two_places_never_encode_the_same_block_and_nothing_runs_beside_work_in_advance():
    allowed, order = [2], []
    turn = PreviewTurn(lanes=lambda: allowed[0])
    assert turn.acquire(0, key='a') and turn.acquire(0, key='b') and turn.together()
    assert not turn.acquire(0, key='c')
    turn.release('b', held='b')
    # The free place is not for somebody else asking for what is already being encoded.
    thread = Thread(target=lambda: order.append(turn.acquire(5, key='a')))
    thread.start()
    time.sleep(.1)
    assert not order and not turn.together()
    turn.release('a', held='a')
    thread.join(2)
    assert order == [None] and not turn.busy
    assert turn.try_acquire('x')
    assert not turn.acquire(0, key='y')
    turn.release(held='x')


def test_the_place_opens_for_who_already_waits_when_the_purchase_ends():
    allowed, got = [1], Event()
    turn = PreviewTurn(lanes=lambda: allowed[0])
    assert turn.acquire(0, key='a')
    thread = Thread(target=lambda: turn.acquire(10, key='b') and got.set())
    thread.start()
    assert not got.wait(.3)
    allowed[0] = 2
    assert got.wait(2)
    thread.join()


@pytest.mark.parametrize('option, purchase, most', [('2', False, 2), ('2', True, 1), ('1', False, 1)])
def test_visitors_share_the_machine_only_without_purchases(tmp_path, monkeypatch, option, purchase, most):
    monkeypatch.setenv('ARENA_PREVIEW_LANES', option)
    monkeypatch.setattr('backend.preview_capacity.SecondLane.host', lambda self: True)
    start, _, _, app = application(tmp_path, monkeypatch, option='0')
    guard, now, peak, answers = Lock(), [0], [0], []

    def generate(source, output, clip):
        with guard:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(.3)
        output.write_bytes(b'watermarked')
        with guard:
            now[0] -= 1
    monkeypatch.setattr('backend.main.generate_preview', generate)
    with TestClient(app) as client:
        paying = encoding.purchase()
        if purchase:
            paying.__enter__()
        threads = [Thread(target=lambda n=n: answers.append(ask(client, start, n).status_code)) for n in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        if purchase:
            paying.__exit__(None, None, None)
    assert answers == [200] * 4 and peak[0] == most


def test_the_newest_of_two_previews_gives_its_slot_to_a_waiting_purchase(tmp_path, monkeypatch):
    monkeypatch.setenv('ARENA_PREVIEW_LANES', '2')
    monkeypatch.setenv('ARENA_VIDEO_CONCURRENCY', '2')
    monkeypatch.setattr('video_worker.encoding._slots', None)
    monkeypatch.setattr('backend.preview_capacity.SecondLane.host', lambda self: True)
    start, _, _, app = application(tmp_path, monkeypatch, option='0')
    begun, answers, waited = [], [], []

    def generate(source, output, clip):
        with encoding.video_slot():
            begun.append(clip.start)
            encoding.run_process(['sleep', '1.5'], timeout=5)
            output.write_bytes(b'watermarked')
    monkeypatch.setattr('backend.main.generate_preview', generate)
    with TestClient(app) as client:
        threads = [Thread(target=lambda n=n: answers.append(ask(client, start, n).status_code)) for n in range(2)]
        for n, thread in enumerate(threads):
            thread.start()
            deadline = time.monotonic() + 2
            while len(begun) <= n and time.monotonic() < deadline:
                time.sleep(.01)
            assert len(begun) == n + 1
        with encoding.purchase():
            asked = time.monotonic()
            with encoding.video_slot():
                waited.append(time.monotonic() - asked)
                time.sleep(.3)
        for thread in threads:
            thread.join(10)
    assert waited[0] < .8  # not the end of a whole preview
    # Nobody is refused: the first was never stopped and the newest began again, once.
    assert answers == [200] * 2 and len(begun) == 3 and begun[1] == begun[2] != begun[0]
