from datetime import UTC, datetime, timedelta
import subprocess

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from recorder.catalog import Segment
from video_worker import probe_video

BASE = datetime(2026, 11, 26, 2, 59, 55, tzinfo=UTC)


def rng(a, b):
    return {'start': (BASE + timedelta(seconds=a)).isoformat(), 'end': (BASE + timedelta(seconds=b)).isoformat()}


@pytest.fixture
def client(tmp_path, monkeypatch):
    def catalog(root, court):
        if court == 'court01':
            return [Segment(tmp_path / 'a.ts', BASE, BASE + timedelta(hours=2))]
        return []
    monkeypatch.setattr('backend.main.load_catalog', catalog)
    return TestClient(create_app(tmp_path))


def test_courts_and_health(client):
    assert client.get('/api/health').json() == {'status': 'ok'}
    assert [c['id'] for c in client.get('/api/courts').json()] == ['court01', 'court02', 'court03', 'court04']


def test_recordings_midnight(client):
    response = client.get('/api/courts/court01/recordings?day=2026-11-26')
    assert response.status_code == 200
    assert response.json()['segments'][0]['start'] == '2026-11-26T00:00:00-03:00'
    assert client.get('/api/courts/court09/recordings').status_code == 404
    assert client.get('/api/courts/court02/recordings').json()['segments'] == []


@pytest.mark.parametrize('ranges,cents', [([rng(0, 30)], 250), ([rng(0, 1)], 8), ([rng(0, 15)], 125), ([rng(0, 60)], 500), ([rng(0, 60), rng(65, 95)], 750), ([rng(0, 61)], 508)])
def test_replay_price(client, ranges, cents):
    response = client.post('/api/courts/court01/quote', json={'ranges': ranges})
    assert response.status_code == 200
    assert response.json()['price_cents'] == cents


def test_full_hour(client):
    result = client.post('/api/courts/court01/quote', json={'mode': 'full_hour', 'ranges': [rng(5, 3605)]})
    assert result.json()['price_cents'] == 5000
    assert client.post('/api/courts/court01/quote', json={'mode': 'full_hour', 'ranges': [rng(0, 3600)]}).status_code == 422


@pytest.mark.parametrize('ranges', [[rng(0, 30), rng(29, 40)], [rng(-1, 2)], [rng(4, 2)], [{'start': '2026-11-26T00:00:00', 'end': '2026-11-26T00:00:10'}]])
def test_bad_ranges(client, ranges):
    assert client.post('/api/courts/court01/quote', json={'ranges': ranges}).status_code == 422


def test_preview_limits(client):
    assert client.post('/api/courts/court01/preview', json=rng(0, 61)).status_code == 422
    assert client.get('/api/previews/00000000-0000-0000-0000-000000000000').status_code == 404
    assert client.get('/storage/recordings/a.ts').status_code == 404


def test_real_preview(tmp_path):
    root = tmp_path / 'recordings' / 'court01' / '2026-11-25' / '20261126T025955.000000Z-12345678'
    root.mkdir(parents=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=640x480:rate=30', '-t', '3', '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30', '-f', 'mpegts', str(root / '000000.ts')], check=True)
    (root / 'segments.csv').write_text('000000.ts,0,3\n')
    client = TestClient(create_app(tmp_path))
    result = client.post('/api/courts/court01/preview', json=rng(0, 2))
    assert result.status_code == 200, result.text
    response = client.get(result.json()['url'])
    assert response.status_code == 200 and response.headers['content-type'] == 'video/mp4'
    path = tmp_path / 'previews' / 'api' / (result.json()['id'] + '.mp4')
    assert probe_video(path).duration == pytest.approx(2, abs=0.12)
    assert probe_video(path).height <= 480
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize('switch,split,fast', [('1',False,True),('1',True,False),('0',False,False)])
def test_preview_selects_safe_pipeline(tmp_path, monkeypatch, switch, split, fast):
    monkeypatch.setenv('ARENA_PREVIEW_SINGLE_PASS',switch)
    segments = [Segment(tmp_path/'a.ts',BASE,BASE+timedelta(seconds=10 if split else 60))]
    if split:
        segments.append(Segment(tmp_path/'b.ts',BASE+timedelta(seconds=10),BASE+timedelta(seconds=60)))
    for segment in segments:
        segment.path.write_bytes(b'mocked-recording')
    monkeypatch.setattr('backend.main.load_catalog',lambda *_: segments)
    exports, previews = [], []
    def export(*args):
        exports.append(args)
        return args[-1]
    def preview(source,dest,**kw):
        previews.append((source,kw))
        dest.write_bytes(b'watermarked')
    monkeypatch.setattr('backend.main.export_ranges',export)
    monkeypatch.setattr('backend.main.generate_preview',preview)
    client = TestClient(create_app(tmp_path))
    response = client.post('/api/courts/court01/preview',json=rng(2,22))
    assert response.status_code == 200
    assert response.json()['watermarked'] is True
    assert len(previews) == 1
    assert len(exports) == (0 if fast else 1)
    if fast:
        assert previews[0][0] == segments[0].path
        assert (previews[0][1]['clip'].start,previews[0][1]['clip'].end) == (2,22)
    else:
        assert previews[0][0].name == 'raw.mp4' and previews[0][1] == {}


def test_compact_recordings_preserve_gaps_and_legacy_response(tmp_path, monkeypatch):
    starts_ends = [(0, 5), (5, 10), (10, 15), (17, 20), (20, 30)]
    segments = [Segment(tmp_path/f'{a}.ts', BASE+timedelta(seconds=a), BASE+timedelta(seconds=b)) for a,b in starts_ends]
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: segments)
    client = TestClient(create_app(tmp_path))
    path = '/api/courts/court01/recordings'
    legacy = client.get(path).json()['segments']
    compact = client.get(path+'?compact=true').json()['segments']
    assert len(legacy) == 5
    assert compact == [{'start': legacy[0]['start'], 'end': legacy[2]['end']},
                       {'start': legacy[3]['start'], 'end': legacy[4]['end']}]
    midnight = client.get(path+'?compact=true&day=2026-11-26').json()['segments']
    assert midnight[0]['start'] == '2026-11-26T00:00:00-03:00'
    assert midnight[0]['end'] == compact[0]['end']
    assert midnight[1] == compact[1]
    # Actual purchases remain validated against original source segments.
    assert client.post('/api/courts/court01/quote', json={'ranges':[rng(0,15)]}).status_code == 200
    assert client.post('/api/courts/court01/quote', json={'ranges':[rng(0,30)]}).status_code == 422


def test_compact_recordings_does_not_hide_overlapping_source_intervals(tmp_path, monkeypatch):
    segments = [Segment(tmp_path/f'{a}.ts', BASE+timedelta(seconds=a), BASE+timedelta(seconds=b)) for a,b in [(0,10),(5,15)]]
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: segments)
    client=TestClient(create_app(tmp_path))
    assert len(client.get('/api/courts/court01/recordings?compact=true').json()['segments']) == 2
    assert client.post('/api/courts/court01/quote',json={'ranges':[rng(0,15)]}).status_code == 422
