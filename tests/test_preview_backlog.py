"""Older blocks are prepared only by option, in idle periods, and never at anybody's expense."""
from datetime import UTC, datetime, timedelta
from threading import Event
import time

from fastapi.testclient import TestClient

from backend.main import create_app
from backend.preview_warm import Backlog, RESCAN_SECONDS
from recorder.catalog import Segment
from video_worker import encoding

HOUR = timedelta(hours=1)


def recorded(tmp_path, start, minutes):
    source = tmp_path / 'main.ts'
    source.write_bytes(b'closed')
    return [Segment(source, start + timedelta(minutes=i), start + timedelta(minutes=i + 1)) for i in range(minutes)]


def test_newest_first_inside_the_window_and_each_block_only_once(tmp_path):
    clock = [0.0]
    now = datetime(2026, 1, 3, 12, tzinfo=UTC)
    backlog = Backlog(['court01', 'court02'], timedelta(hours=48), lambda: clock[0])
    assert backlog.due('court01') and backlog.next() is None
    old = recorded(tmp_path, now - 47 * HOUR - timedelta(minutes=2), 4)
    backlog.refresh('court01', old, now)
    backlog.refresh('court02', recorded(tmp_path, now - 3 * HOUR, 1), now)
    # Blocks leaving the public window within the hour are not worth it.
    assert backlog.left() == 4 + 2
    order = []
    while found := backlog.next():
        backlog.visit(*found)
        order.append((found[0], found[1][0]))
    assert [c for c, _ in order] == ['court02'] * 2 + ['court01'] * 4
    assert all(a[1] > b[1] for a, b in zip(order, order[1:]))
    assert not backlog.due('court01')
    clock[0] += RESCAN_SECONDS
    assert backlog.due('court01')
    backlog.refresh('court01', old, now)
    assert backlog.left() == 0


def application(tmp_path, monkeypatch, *, option='1'):
    start = (datetime.now(UTC) - 3 * HOUR).replace(minute=0, second=0, microsecond=0)
    segments = recorded(tmp_path, start, 2)
    monkeypatch.setenv('ARENA_PREVIEW_WARM', '1')
    monkeypatch.setenv('ARENA_PREVIEW_PARALLEL_HITS', '1')
    monkeypatch.setenv('ARENA_PREVIEW_DIAGNOSTICS', '1')
    monkeypatch.setenv('ARENA_PREVIEW_BACKLOG', option)
    monkeypatch.setattr('backend.main.load_catalog', lambda root, court: segments if court == 'court01' else [])
    done, encoded = Event(), []

    def generate(source, output, clip):
        encoded.append(clip.start)
        output.write_bytes(b'watermarked')
        if len(encoded) == 4:
            done.set()
    monkeypatch.setattr('backend.main.generate_preview', generate)
    return start, encoded, done, create_app(tmp_path, recording_window_hours=48)


def test_idle_server_prepares_the_old_blocks_and_the_visitor_finds_them_ready(tmp_path, monkeypatch):
    start, encoded, done, app = application(tmp_path, monkeypatch)
    with TestClient(app) as client:
        assert done.wait(15)
        time.sleep(.2)
        answer = client.post('/api/courts/court01/preview', json={'start': start.isoformat(), 'end': (start + timedelta(seconds=30)).isoformat()})
        assert answer.status_code == 200 and answer.json()['cache_hit'] is True
    assert len(encoded) == 4


def test_without_the_option_or_with_the_machine_in_use_nothing_old_is_prepared(tmp_path, monkeypatch):
    _, encoded, done, app = application(tmp_path, monkeypatch, option='0')
    with TestClient(app):
        assert not done.wait(6)
    assert not encoded
    busy = tmp_path / 'busy'
    busy.mkdir()
    _, encoded, done, app = application(busy, monkeypatch)
    monkeypatch.setattr('backend.main.video_idle', lambda: False)  # an export is running
    with TestClient(app):
        assert not done.wait(6)
    assert not encoded


def test_video_idle_follows_the_slots():
    assert encoding.video_idle()
    with encoding.video_slot():
        assert not encoding.video_idle()
    assert encoding.video_idle()
