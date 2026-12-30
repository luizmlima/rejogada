from datetime import UTC, datetime, timedelta
import os
import time

from fastapi.testclient import TestClient
from backend.main import create_app
from backend.public_security import PREVIEW_TTL_SECONDS
from recorder.catalog import Segment


def setup_preview(tmp_path, monkeypatch):
    source = tmp_path / 'source.ts'
    source.write_bytes(b'closed-source')
    start = datetime(2026, 12, 27, 21, tzinfo=UTC)
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(source, start, start+timedelta(seconds=60))])
    calls = []
    def generate(source, dest, **kwargs):
        calls.append(kwargs)
        dest.write_bytes(b'watermarked')
    monkeypatch.setattr('backend.main.generate_preview', generate)
    def request(client, a=0, b=20, court='court01'):
        result = client.post(f'/api/courts/{court}/preview', json={
            'start': (start+timedelta(seconds=a)).isoformat(),
            'end': (start+timedelta(seconds=b)).isoformat()})
        assert result.status_code == 200, result.text
        return result.json()
    return source, calls, request


def test_reuse_is_exact_and_keeps_original_ttl(tmp_path, monkeypatch):
    source, calls, request = setup_preview(tmp_path, monkeypatch)
    client = TestClient(create_app(tmp_path))
    first = request(client)
    path = tmp_path/'previews'/'api'/f"{first['id']}.mp4"
    stamp = path.stat().st_mtime_ns
    assert request(client) == first
    assert len(calls) == 1 and path.stat().st_mtime_ns == stamp
    assert client.get(first['url']).content == b'watermarked'
    assert request(client, 1, 20) != first
    assert request(client, court='court02') != first
    source.write_bytes(b'new-source')
    assert request(client) != first
    assert len(calls) == 4


def test_expired_or_missing_preview_regenerates(tmp_path, monkeypatch):
    _, calls, request = setup_preview(tmp_path, monkeypatch)
    client = TestClient(create_app(tmp_path))
    first = request(client)
    path = tmp_path/'previews'/'api'/f"{first['id']}.mp4"
    old = time.time() - PREVIEW_TTL_SECONDS - 1
    os.utime(path, (old, old))
    assert client.get(first['url']).status_code == 404
    second = request(client)
    assert first != second
    (path.parent/f"{second['id']}.mp4").unlink()
    assert request(client) != second
    assert len(calls) == 3


def test_reuse_can_be_disabled(tmp_path, monkeypatch):
    _, calls, request = setup_preview(tmp_path, monkeypatch)
    monkeypatch.setenv('ARENA_PREVIEW_REUSE','0')
    client = TestClient(create_app(tmp_path))
    assert request(client) != request(client)
    assert len(calls) == 2


def test_reuse_survives_api_restart_and_profile_changes(tmp_path, monkeypatch):
    _, calls, request = setup_preview(tmp_path, monkeypatch)
    first = request(TestClient(create_app(tmp_path)))
    path = tmp_path/'previews'/'api'/f"{first['id']}.mp4"
    stamp = path.stat().st_mtime_ns
    assert request(TestClient(create_app(tmp_path))) == first
    assert len(calls) == 1 and path.stat().st_mtime_ns == stamp
    monkeypatch.setenv('ARENA_PREVIEW_BITRATE_KBPS', '350')
    second = request(TestClient(create_app(tmp_path)))
    assert second != first and len(calls) == 2
    assert request(TestClient(create_app(tmp_path))) == second


def test_restart_does_not_revive_expired_preview(tmp_path, monkeypatch):
    _, calls, request = setup_preview(tmp_path, monkeypatch)
    first = request(TestClient(create_app(tmp_path)))
    path = tmp_path/'previews'/'api'/f"{first['id']}.mp4"
    old = time.time()-PREVIEW_TTL_SECONDS-1
    os.utime(path, (old, old))
    client = TestClient(create_app(tmp_path))
    assert client.get(first['url']).status_code == 404
    assert request(client) != first and len(calls) == 2


def test_corrupted_index_is_optional(tmp_path, monkeypatch):
    _, calls, request = setup_preview(tmp_path, monkeypatch)
    parent = tmp_path/'previews'
    parent.mkdir()
    (parent/'reuse.sqlite3').write_bytes(b'not a database')
    client = TestClient(create_app(tmp_path))
    first = request(client)
    assert request(client) == first and len(calls) == 1
    assert client.get(first['url']).status_code == 200


def test_index_symlink_not_followed(tmp_path, monkeypatch):
    _, calls, request = setup_preview(tmp_path, monkeypatch)
    parent = tmp_path/'previews'
    parent.mkdir()
    target = tmp_path/'external-index'
    (parent/'reuse.sqlite3').symlink_to(target)
    client = TestClient(create_app(tmp_path))
    assert request(client) == request(client) and len(calls) == 1
    assert not target.exists()


def test_persistent_index_is_bounded(tmp_path):
    import sqlite3
    from uuid import uuid4
    from backend.preview_cache import PreviewCache
    directory = tmp_path/'previews'/'api'
    directory.mkdir(parents=True)
    cache = PreviewCache(tmp_path, directory, max_entries=2)
    for i in range(5):
        cache.remember(('test', i), uuid4())
    assert len(cache.entries) == 2
    with sqlite3.connect(cache.index) as db:
        assert db.execute('SELECT count(*) FROM preview_reuse').fetchone()[0] == 2


def test_video_preview_rejects_symlink_source(tmp_path, monkeypatch):
    source, calls, _ = setup_preview(tmp_path, monkeypatch)
    link = tmp_path/'linked.ts'
    link.symlink_to(source)
    start = datetime(2026, 12, 27, 21, tzinfo=UTC)
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(link, start, start+timedelta(seconds=60))])
    response = TestClient(create_app(tmp_path)).post('/api/courts/court01/preview', json={
        'start': start.isoformat(), 'end': (start+timedelta(seconds=20)).isoformat()})
    assert response.status_code == 404 and not calls
