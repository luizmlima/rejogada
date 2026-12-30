from datetime import UTC, datetime, timedelta
import os
import subprocess
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.public_security import PREVIEW_TTL_SECONDS
from recorder.catalog import Segment
from video_worker.thumbnail import generate_thumbnail, MAX_THUMBNAIL_BYTES

BASE = datetime(2026, 12, 27, 21, tzinfo=UTC)


def payload(start=0, duration=1, kind='still'):
    return {'start': (BASE+timedelta(seconds=start)).isoformat(),
            'end': (BASE+timedelta(seconds=start+duration)).isoformat(), 'kind': kind}


@pytest.fixture
def recording(tmp_path, monkeypatch):
    source = tmp_path / 'source.ts'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=640x480:rate=30',
                    '-t', '3', '-c:v', 'libx264', '-preset', 'ultrafast', '-g', '30', '-f', 'mpegts', str(source)], check=True)
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(source, BASE, BASE+timedelta(seconds=3))])
    return source


def test_real_thumbnail_and_reuse(tmp_path, recording):
    client = TestClient(create_app(tmp_path, public_mode=True))
    route = '/api/courts/court01/preview'
    first = client.post(route, json=payload(1))
    assert first.status_code == 200, first.text
    assert first.json()['watermarked'] is True
    path = tmp_path/'previews'/'api'/f"{first.json()['id']}.jpg"
    assert 0 < path.stat().st_size <= MAX_THUMBNAIL_BYTES
    result = client.get(first.json()['url'])
    assert result.status_code == 200
    assert result.headers['content-type'] == 'image/jpeg'
    assert result.headers['cache-control'] == 'no-store'
    assert result.content == path.read_bytes()
    assert client.post(route, json=payload(1)).json() == first.json()
    assert client.post(route, json=payload(1, kind='video')).json()['id'] != first.json()['id']
    old = time.time()-PREVIEW_TTL_SECONDS-1
    os.utime(path, (old, old))
    assert client.get(first.json()['url']).status_code == 404
    assert client.post(route, json=payload(1)).json()['id'] != first.json()['id']


def test_thumbnail_request_validates_interval(tmp_path, recording):
    client = TestClient(create_app(tmp_path))
    for args in [(0,2,'still'),(-1,1,'still'),(3,1,'still'),(0,1,'original')]:
        assert client.post('/api/courts/court01/preview', json=payload(*args)).status_code == 422
    assert not (tmp_path/'previews').exists()


def test_thumbnail_symlink_source_rejected(tmp_path, recording, monkeypatch):
    link = tmp_path/'linked.ts'
    link.symlink_to(recording)
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(link, BASE, BASE+timedelta(seconds=3))])
    client = TestClient(create_app(tmp_path))
    assert client.post('/api/courts/court01/preview', json=payload()).status_code == 404
