"""Integrated protected-pilot release checks, without financial credentials."""
from datetime import UTC, datetime, timedelta
import subprocess
import time
from uuid import uuid4
from fastapi.testclient import TestClient
from aceite import ACCEPTED
from backend.legal import Legal
from backend.pilot_server import create_pilot_app
from recorder.catalog import Segment
from video_worker import probe_video


def build_stub(tmp_path):
    dist = tmp_path / 'dist'
    (dist / 'assets').mkdir(parents=True)
    (dist / 'index.html').write_text('<html>Rejogada</html>')
    return dist


def test_pilot_hides_developer_docs_and_limits_browser_capabilities(tmp_path):
    client = TestClient(create_pilot_app(build_stub(tmp_path), tmp_path / 'storage', test_payments=False))
    for path in ('/docs', '/redoc', '/openapi.json', '/admin', '/api/admin/overview'):
        assert client.get(path).status_code == 404
    response = client.get('/')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    policy = response.headers['content-security-policy']
    for directive in ("default-src 'none'", "script-src 'self'", "media-src 'self' blob:", "frame-ancestors 'none'"):
        assert directive in policy
    assert 'camera=()' in response.headers['permissions-policy']
    assert client.get('/api/checkout/config').json() == {'test_payments': False, 'documents': Legal().current()}


def test_pilot_anonymous_purchase_recovery_and_delivery(tmp_path, monkeypatch):
    dist = build_stub(tmp_path)
    storage = tmp_path / 'storage'
    storage.mkdir()
    source = tmp_path / 'synthetic.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=320x180:rate=15',
                    '-t', '32', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', str(source)], check=True)
    start = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=10)
    segments = [Segment(source, start, start + timedelta(seconds=32))]
    for module in ('backend.main', 'backend.fulfillment'):
        monkeypatch.setattr(module + '.load_catalog', lambda *_: segments)
    token = str(uuid4())
    headers = {'X-Order-Token': token}
    selected = {'start': start.isoformat(), 'end': (start + timedelta(seconds=30)).isoformat()}
    body = {'mode': 'replay', 'delivery': 'combined', 'quality': 'social', 'ranges': [selected]}
    with TestClient(create_pilot_app(dist, storage, test_payments=True)) as client:
        assert len(client.get('/api/courts').json()) == 4
        assert client.get('/api/courts/court01/recordings?compact=true').json()['segments']
        assert client.post('/api/courts/court01/quote', json={'ranges': [selected]}).json()['price_cents'] == 250
        created = client.post('/api/courts/court01/orders', headers=headers, json=body)
        assert created.status_code == 201, created.text
        order = created.json()
        assert order['price_cents'] == 250
        url = '/api/orders/' + order['id']
        assert client.get(url + '/files', headers=headers).status_code == 409
        assert client.post(url + '/simulate-payment', headers=headers, json=ACCEPTED).status_code == 200
        assert client.post('/api/courts/court01/orders', headers=headers, json=body).json()['id'] == order['id']
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            current = client.get(url, headers=headers).json()
            if current['status'] in ('ready', 'failed'):
                break
            time.sleep(.25)
        assert current['status'] == 'ready', current
        client.cookies.clear()
        assert client.post('/api/orders/recover', headers={'X-Order-Token': str(uuid4())}).status_code == 404
        recovered = client.post('/api/orders/recover', headers=headers)
        assert recovered.status_code == 200 and recovered.json()['id'] == order['id']
        assert recovered.json()['quality'] == 'social'
        assert token not in recovered.text
        assert recovered.headers['cache-control'] == 'no-store'
        assert client.get(url + '/files', headers={'X-Order-Token': str(uuid4())}).status_code == 404
        file = client.get(url + '/files', headers=headers).json()[0]
        partial = client.get(file['url'], headers={'Range': 'bytes=0-127'})
        assert partial.status_code == 206 and len(partial.content) == 128
        video = client.get(file['url'])
        assert video.status_code == 200 and len(video.content) == file['size_bytes']
        assert video.content[:128] == partial.content
        assert client.get(file['url'] + 'x').status_code == 404
        path = tmp_path / 'download.mp4'
        path.write_bytes(video.content)
        assert abs(probe_video(path).duration - 30) < .3
        assert 7100 < (datetime.fromisoformat(current['download_expires_at']) - datetime.now(UTC)).total_seconds() <= 7200
