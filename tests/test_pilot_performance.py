from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from backend.catalog_cache import CatalogCache
from backend.main import create_app
from backend.pilot_server import create_pilot_app
from backend.public_security import client_identity, RequestLimits, TUNNEL_LIMITS, group_for
from recorder.catalog import CatalogError, Segment, _video_timing
from video_worker.exceptions import VideoProcessingError


def scope(peer='127.0.0.1', values=()):
    return {'client': (peer, 123), 'headers': [(b'cf-connecting-ip', v) for v in values]}


@pytest.mark.parametrize('peer,values,expected', [
    ('127.0.0.1', [b'203.0.113.5'], '203.0.113.5'),
    ('::1', [b'2001:0db8::1'], '2001:db8::1'),
    ('127.0.0.1', [b'::ffff:203.0.113.5'], '203.0.113.5'),
    ('127.0.0.1', [b'1.2.3.4,5.6.7.8'], '127.0.0.1'),
    ('127.0.0.1', [b'1.2.3.4', b'5.6.7.8'], '127.0.0.1'),
    ('127.0.0.1', [b'fe80::1%eth0'], '127.0.0.1'),
    ('127.0.0.1', [b'\xff'], '127.0.0.1'),
    ('192.168.1.5', [b'203.0.113.5'], '192.168.1.5'),
    ('127.0.0.1', [], '127.0.0.1'),
])
def test_cloudflare_identity_requires_trusted_peer(peer, values, expected):
    assert client_identity(scope(peer, values), True) == expected
    assert client_identity(scope(peer, values), False) == peer


def test_tunnel_rate_budget_preserves_per_ip_and_global_caps():
    limits = RequestLimits(clock=lambda: 0, limits=TUNNEL_LIMITS)
    # 30 clients on one NAT, two preview blocks each per minute.
    for _ in range(60):
        assert limits.allow('203.0.113.1', 'preview')
    for _ in range(30):
        assert limits.allow('203.0.113.1', 'preview')
    assert not limits.allow('203.0.113.1', 'preview')
    for _ in range(90):
        assert limits.allow('203.0.113.2', 'preview')
    assert not limits.allow('203.0.113.3', 'preview')
    assert group_for('/api/orders/recover', 'POST') == 'order'


def test_tunnel_headers_in_middleware(tmp_path):
    client = TestClient(create_app(tmp_path, trust_cloudflare=True), client=('127.0.0.1', 123))
    path = '/api/courts/court01/preview'
    for _ in range(90):
        assert client.post(path, json={}, headers={'CF-Connecting-IP':'203.0.113.1'}).status_code == 422
    assert client.post(path, json={}, headers={'CF-Connecting-IP':'203.0.113.1', 'X-Forwarded-For':'203.0.113.9'}).status_code == 429
    assert client.post(path, json={}, headers={'CF-Connecting-IP':'203.0.113.2'}).status_code == 422


def test_catalog_cache_coalesces_refresh_and_expires():
    now = [0]
    cache = CatalogCache(['court01', 'court02'], ttl=5, clock=lambda: now[0])
    calls = []
    lock = Lock()
    def load():
        with lock:
            calls.append(1)
        time.sleep(.01)
        return ['segment']
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(lambda _: cache.get('court01', load), range(20)))
    assert calls == [1] and values == [['segment']] * 20
    values[0].clear()
    assert cache.get('court01', load) == ['segment']
    assert cache.get('court02', load) == ['segment']
    now[0] = 5
    def fail():
        raise CatalogError('unavailable')
    with pytest.raises(CatalogError): cache.get('court01', fail)
    assert cache.get('court01', load) == ['segment'] and len(calls) == 3


def test_catalog_listing_cache_does_not_authorize_stale_quote(tmp_path, monkeypatch):
    start = datetime.now(UTC) - timedelta(minutes=5)
    segment = Segment(tmp_path/'a.ts', start, start + timedelta(minutes=1))
    data = [segment]
    calls = []
    def load(*_):
        calls.append(1)
        return list(data)
    monkeypatch.setattr('backend.main.load_catalog', load)
    client = TestClient(create_app(tmp_path, catalog_cache_seconds=5))
    base = '/api/courts/court01'
    assert client.get(base+'/recordings').json()['segments']
    data.clear()
    assert client.get(base+'/recordings').json()['segments']
    assert len(calls) == 1
    quote = {'ranges':[{'start':start.isoformat(), 'end':(start+timedelta(seconds=30)).isoformat()}]}
    assert client.post(base+'/quote', json=quote).status_code == 422
    assert len(calls) == 2


def test_probe_cache_invalidates_on_file_change(tmp_path, monkeypatch):
    path = tmp_path/'segment.ts'
    path.write_bytes(b'a')
    calls = []
    def run(*args, **kwargs):
        assert kwargs['timeout'] == 15
        calls.append(1)
        return subprocess.CompletedProcess(args, 0, stdout='{"streams":[{"start_time":"0","duration":"1"}]}')
    monkeypatch.setattr('recorder.catalog.subprocess.run', run)
    assert _video_timing(path) == _video_timing(path) == (0, 1)
    assert len(calls) == 1
    path.write_bytes(b'changed')
    assert _video_timing(path) == (0, 1) and len(calls) == 2


def test_timeout_translated_into_domain_errors(tmp_path, monkeypatch):
    from recorder.catalog import _run as catalog_run
    from recorder.fast_export import _exec, FastExportError
    from video_worker.processor import _run as video_run
    def run(*args, **kwargs):
        assert kwargs['timeout'] > 0
        raise subprocess.TimeoutExpired(args[0], kwargs['timeout'])
    monkeypatch.setattr('subprocess.run', run)
    with pytest.raises(CatalogError): catalog_run('ffmpeg', '-version')
    with pytest.raises(FastExportError): _exec('ffprobe', '-version')
    with pytest.raises(VideoProcessingError): video_run('ffmpeg', '-version')
    path = tmp_path/'file.ts'; path.write_bytes(b'x')
    with pytest.raises(CatalogError): _video_timing(path)


def test_only_versioned_successful_assets_cache(tmp_path):
    dist = tmp_path/'dist'; assets = dist/'assets'; assets.mkdir(parents=True)
    (dist/'index.html').write_text('site')
    (assets/'index-aBcDeF12.js').write_text('script')
    (assets/'plain.js').write_text('script')
    client = TestClient(create_pilot_app(dist, tmp_path/'storage'))
    response = client.get('/assets/index-aBcDeF12.js')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'private, max-age=31536000, immutable'
    for path in ('/', '/assets/plain.js', '/assets/missing-aBcDeF12.js', '/api/health'):
        assert client.get(path).headers['cache-control'] == 'no-store'


def test_low_recording_reserve_blocks_new_previews(tmp_path, monkeypatch):
    from recorder.deployment import StorageUnavailable
    start = datetime.now(UTC) - timedelta(minutes=1)
    path = tmp_path/'a.ts'; path.write_bytes(b'x')
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(path, start, start+timedelta(seconds=30))])
    def refuse(*_): raise StorageUnavailable('low disk')
    monkeypatch.setattr('backend.main.require_recording_capacity', refuse)
    monkeypatch.setattr('backend.main.generate_preview', lambda *a, **kw: pytest.fail('must not encode'))
    client = TestClient(create_app(tmp_path))
    assert client.post('/api/courts/court01/preview', json={'start':start.isoformat(), 'end':(start+timedelta(seconds=15)).isoformat()}).status_code == 503
