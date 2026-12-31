"""Pairs are made only in advance, step aside for people, and end in the same cache."""
from datetime import timedelta
from threading import Event, Thread
import time

from fastapi.testclient import TestClient

from backend.preview_warm import PairTimes, pair_of
from test_preview_backlog import application
from video_worker import encoding
from video_worker.exceptions import VideoProcessingError


def test_a_block_is_paired_with_the_one_that_shares_its_file():
    from datetime import datetime, UTC
    start = datetime(2026, 1, 1, tzinfo=UTC)
    blocks = [(start + timedelta(seconds=30 * i), start + timedelta(seconds=30 * i + 30)) for i in range(4)]
    assert pair_of(blocks[0], 0, blocks) == blocks[1] and pair_of(blocks[1], 30, blocks) == blocks[0]
    assert pair_of(blocks[1], 12.5, blocks) == blocks[2]
    assert pair_of(blocks[3], 3, blocks) is None  # the neighbour is not recorded yet


def test_nobody_waits_for_the_second_block_when_starting_over_is_faster():
    times = PairTimes()
    assert times.stop(1, True, False) and not times.stop(3, True, False)
    times.add(1, 4)
    times.add(2, 7)
    assert times.stop(2, True, False) and not times.stop(4, True, False)
    assert times.stop(6.9, False, True) and times.stop(6.9, True, True) and not times.stop(0, False, False)


def paired(tmp_path, monkeypatch, generate):
    monkeypatch.setenv('ARENA_PREVIEW_PAIR', '1')
    start, alone, done, app = application(tmp_path, monkeypatch)
    monkeypatch.setattr('backend.main.generate_preview_pair', generate)
    return start, alone, done, app


def ask(client, start, n):
    at = start + timedelta(seconds=30 * n)
    return client.post('/api/courts/court01/preview', json={'start': at.isoformat(), 'end': (at + timedelta(seconds=30)).isoformat()})


def test_idle_preparation_reads_each_minute_once_and_both_blocks_are_reused(tmp_path, monkeypatch):
    calls, ready = [], Event()

    def pair(pieces, outputs):
        calls.append([p[0].start for p in pieces])
        for output in outputs:
            output.write_bytes(b'watermarked')
        if len(calls) == 2:
            ready.set()
    start, alone, _, app = paired(tmp_path, monkeypatch, pair)
    with TestClient(app) as client:
        assert ready.wait(15)
        time.sleep(.3)
        answers = [ask(client, start, n).json() for n in range(4)]
    assert all(a['cache_hit'] for a in answers) and len({a['id'] for a in answers}) == 4
    assert len(calls) == 2 and not alone


def test_a_visitor_gets_only_the_block_asked_for_and_stops_a_pair_for_other_blocks(tmp_path, monkeypatch):
    begun, stopped = Event(), []

    def pair(pieces, outputs):
        outputs[0].write_bytes(b'half done')
        begun.set()
        needed = encoding._give_way.get()
        limit = time.monotonic() + 10
        while time.monotonic() < limit:
            if needed():
                stopped.append(time.monotonic())
                outputs[0].unlink()
                raise encoding.VideoPreempted('x')
            time.sleep(.01)
    start, alone, _, app = paired(tmp_path, monkeypatch, pair)
    with TestClient(app) as client:
        assert begun.wait(15)
        asked = time.monotonic()
        answer = ask(client, start, 0)  # the pair under way is of the newest minute
        assert answer.status_code == 200 and time.monotonic() - asked < 2
    assert stopped and alone == [0]


def test_a_pair_that_fails_leaves_the_blocks_to_be_made_alone(tmp_path, monkeypatch):
    def pair(pieces, outputs):
        outputs[0].write_bytes(b'broken')
        raise VideoProcessingError('x')
    start, alone, done, app = paired(tmp_path, monkeypatch, pair)
    with TestClient(app):
        assert done.wait(15)
        time.sleep(.2)
    assert sorted(alone) == [0, 0, 30, 30]
    assert len(list((tmp_path / 'previews' / 'api').glob('*.mp4'))) == 4


def test_a_purchase_waiting_for_a_slot_is_noticed(monkeypatch):
    monkeypatch.setattr(encoding, '_slots', None)
    monkeypatch.setenv('ARENA_VIDEO_CONCURRENCY', '1')
    with encoding.video_slot():
        assert not encoding.video_wanted()
        thread = Thread(target=lambda: encoding.video_slot().__enter__())
        thread.start()
        limit = time.monotonic() + 2
        while not encoding.video_wanted() and time.monotonic() < limit:
            time.sleep(.01)
        assert encoding.video_wanted()
    thread.join(2)
    assert not encoding.video_wanted()
    monkeypatch.setattr(encoding, '_running', 0)
