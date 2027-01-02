"""An hour still being recorded: what is closed can be seen and bought, nothing else.

The files follow the recorder's layout and grow one finished minute at a time.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import threading
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.preview_warm import warm_ranges
from recorder.catalog import load_catalog
from recorder.continuous import COURTS

H18 = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)


def at(minutes, seconds=0):
    return H18 + timedelta(minutes=minutes, seconds=seconds)


class Camera:
    def __init__(self, root, court='court01', minute=0):
        begun = at(minute)
        self.folder = root / 'recordings' / court / begun.date().isoformat() / f'{begun:%Y%m%dT%H%M%S.%fZ}-{uuid4().hex[:8]}'
        self.folder.mkdir(parents=True)
        self.minutes = 0

    def record(self, minutes, *, open_file=True):
        for i in range(self.minutes, self.minutes + minutes):
            (self.folder / f'{i:06d}.ts').write_bytes(b'video')
            with (self.folder / 'segments.csv').open('a') as rows:
                rows.write(f'{i:06d}.ts,{i * 60:.6f},{(i + 1) * 60:.6f}\n')
        self.minutes += minutes
        if open_file:  # the recorder is always writing the next one
            (self.folder / f'{self.minutes:06d}.ts').write_bytes(b'unfinished')
        return self


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr('recorder.catalog._video_timing', lambda path: (0, 60))
    monkeypatch.setattr('backend.main.generate_preview', lambda source, output, **kw: output.write_bytes(b'preview'))
    client = TestClient(create_app(tmp_path, recording_window_hours=48))

    class Site:
        root = tmp_path

        def hours(self, court='court01'):
            found = client.get(f'/api/courts/{court}/recordings?compact=true').json()['segments']
            return [tuple((datetime.fromisoformat(s[k]) - H18).total_seconds() / 60 for k in ('start', 'end')) for s in found]

        def ask(self, path, start, end, court='court01', **extra):
            body = {'start': start.isoformat(), 'end': end.isoformat()}
            return client.post(f'/api/courts/{court}/{path}', json=body if path == 'preview' else {'ranges': [body], **extra},
                               headers={'X-Order-Token': str(uuid4())})
    return Site()


def test_play_at_1815_is_seen_and_bought_before_the_hour_ends(site):
    camera = Camera(site.root).record(15)
    assert site.hours() == [(0, 15)]
    play = at(14, 20), at(14, 50)
    assert site.ask('preview', *play).status_code == 200
    assert site.ask('quote', *play).json()['price_cents'] == 250
    order = site.ask('orders', *play)
    assert order.status_code == 201 and order.json()['price_cents'] == 250
    camera.record(1)
    assert site.hours() == [(0, 16)]


def test_future_and_the_minute_being_written_are_refused(site):
    Camera(site.root).record(15)
    for start, end in [(at(14, 50), at(15, 20)), (at(15), at(15, 30)), (at(40), at(41)), (at(0), at(60))]:
        for path in ('preview', 'quote', 'orders'):
            assert site.ask(path, start, end).status_code == 422, (path, start)


def test_whole_hour_only_after_it_ends_and_without_gaps(site):
    camera = Camera(site.root).record(59)
    whole = at(0), at(60)
    for path in ('quote', 'orders'):
        assert site.ask(path, *whole, mode='full_hour').status_code == 422
        # Nor can what exists so far be taken as the whole hour.
        assert site.ask(path, at(0), at(59), mode='full_hour').status_code == 422
    camera.record(1)
    assert site.ask('quote', *whole, mode='full_hour').json()['price_cents'] == 5000
    assert site.ask('orders', *whole, mode='full_hour').status_code == 201
    interrupted = Camera(site.root, 'court02').record(20, open_file=False)
    assert interrupted.minutes == 20
    Camera(site.root, 'court02', 22).record(40)
    assert site.hours('court02') == [(0, 20), (22, 62)]
    assert site.ask('quote', *whole, court='court02', mode='full_hour').status_code == 422
    assert site.ask('quote', at(30), at(31), court='court02').json()['price_cents'] == 500


def test_hour_change_does_not_cut_the_recording(site):
    camera = Camera(site.root).record(60)
    assert site.hours() == [(0, 60)]
    camera.record(2)
    assert site.hours() == [(0, 62)]
    across = at(59, 45), at(60, 15)
    assert site.ask('orders', *across).status_code == 201 and site.ask('quote', *across).json()['price_cents'] == 250


def test_camera_interruption_keeps_what_was_closed(site):
    Camera(site.root).record(15)  # power loss: the last file never closed
    assert site.hours() == [(0, 15)]
    assert site.ask('quote', at(14), at(15)).status_code == 200
    back = Camera(site.root, minute=18)
    assert site.hours() == [(0, 15)]
    back.record(3)
    assert site.hours() == [(0, 15), (18, 21)]
    assert site.ask('quote', at(14, 50), at(18, 10)).status_code == 422
    assert site.ask('quote', at(18), at(18, 30)).status_code == 200


def test_an_unfinished_row_waits_for_its_end(site):
    camera = Camera(site.root).record(2)
    with (camera.folder / 'segments.csv').open('a') as rows:
        rows.write('000002.ts,120.000000,18')
    assert site.hours() == [(0, 2)]


def test_blocks_are_prepared_from_closed_minutes_only_and_stay_the_same(site):
    camera = Camera(site.root).record(5)
    before = warm_ranges(load_catalog(site.root / 'recordings', 'court01'), at(5))
    camera.record(1)
    after = warm_ranges(load_catalog(site.root / 'recordings', 'court01'), at(6))
    assert before[0] == (at(4, 30), at(5)) and after[0] == (at(5, 30), at(6))
    assert set(before) < set(after)  # nothing already prepared is made again


def test_four_courts_recording_with_twenty_visitors(site, monkeypatch):
    """Visitors looking at the same time read each court's list once every five seconds."""
    reads, lock = [], threading.Lock()

    def counted(root, court, **kw):
        with lock:
            reads.append(court)
        return load_catalog(root, court, **kw)
    monkeypatch.setattr('backend.main.load_catalog', counted)
    cameras = {court: Camera(site.root, court).record(15) for court in COURTS}
    client = TestClient(create_app(site.root, recording_window_hours=48, catalog_cache_seconds=5))
    stop = threading.Event()

    def record():
        while not stop.wait(.02):
            for camera in cameras.values():
                if camera.minutes < 40:
                    camera.record(1)

    def visit(number):
        court, ends = COURTS[number % 4], []
        for _ in range(2):  # two minutes of looks, all behind the same Wi-Fi address
            answer = client.get(f'/api/courts/{court}/recordings?compact=true')
            assert answer.status_code == 200 and len(answer.json()['segments']) == 1
            ends.append(answer.json()['segments'][0]['end'])
            time.sleep(.01)
        assert ends == sorted(ends)
    writer = threading.Thread(target=record)
    writer.start()
    begun = time.monotonic()
    try:
        with ThreadPoolExecutor(10) as visitors:  # the site admits 12 lists at the same instant
            list(visitors.map(visit, range(20)))
    finally:
        stop.set()
        writer.join()
    rounds = int((time.monotonic() - begun) // 5) + 1
    assert all(1 <= reads.count(court) <= rounds for court in COURTS)
