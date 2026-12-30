from datetime import UTC, datetime, timedelta
from uuid import uuid4
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from backend.main import create_app
from backend.pilot_server import create_pilot_app
from recorder.catalog import Segment


def setup(tmp_path, monkeypatch):
    now = datetime.now(UTC).replace(microsecond=0)
    source = tmp_path / 'a.ts'
    source.write_bytes(b'recording')
    old = now - timedelta(hours=49)
    cutoff = now - timedelta(hours=48)
    end = now - timedelta(hours=47)
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(source, old, end)])
    monkeypatch.setattr('backend.main.generate_preview', lambda source, output, **kw: output.write_bytes(b'preview'))
    def ranges(start, duration=30):
        return {'start': start.isoformat(), 'end': (start + timedelta(seconds=duration)).isoformat()}
    return source, old, cutoff, end, ranges


def test_window_filters_catalog_and_new_requests(tmp_path, monkeypatch):
    source, old, cutoff, end, ranges = setup(tmp_path, monkeypatch)
    client = TestClient(create_app(tmp_path, recording_window_hours=48))
    prefix = '/api/courts/court01'
    result = client.get(prefix + '/recordings?compact=true').json()['segments']
    assert len(result) == 1
    assert datetime.fromisoformat(result[0]['start']) >= cutoff
    assert datetime.fromisoformat(result[0]['end']) == end
    order_headers = {'X-Order-Token': str(uuid4())}
    for path, body in [('/quote', {'ranges': [ranges(old)]}), ('/orders', {'ranges': [ranges(old)]}), ('/preview', ranges(old))]:
        assert client.post(prefix + path, json=body, headers=order_headers).status_code == 422
    recent = ranges(cutoff + timedelta(minutes=1))
    assert client.post(prefix + '/quote', json={'ranges': [recent]}).json()['price_cents'] == 250
    order = client.post(prefix + '/orders', json={'ranges': [recent]}, headers=order_headers)
    assert order.status_code == 201 and order.json()['price_cents'] == 250
    assert source.exists()
    # Existing purchase can still be recovered after the public window moves.
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [])
    assert client.post(prefix + '/orders', json={'ranges': [recent]}, headers=order_headers).json() == order.json()
    assert client.get('/api/orders/' + order.json()['id'], headers=order_headers).status_code == 200


def test_preview_link_expires_with_window_and_requires_signature(tmp_path, monkeypatch):
    source, _, cutoff, _, ranges = setup(tmp_path, monkeypatch)
    app = create_app(tmp_path, recording_window_hours=48)
    client = TestClient(app)
    start = cutoff + timedelta(minutes=2)
    result = client.post('/api/courts/court01/preview', json=ranges(start)).json()
    url = urlsplit(result['url'])
    params = parse_qs(url.query)
    assert int(params['expires'][0]) == int((start + timedelta(hours=48)).timestamp())
    assert client.get(result['url']).content == b'preview'
    assert client.get(url.path).status_code == 404
    assert client.get(result['url'] + 'bad').status_code == 404
    monkeypatch.setattr('backend.fulfillment.time.time', lambda: int(params['expires'][0]) + 1)
    assert client.get(result['url']).status_code == 404


def test_pilot_enforces_window_by_default(tmp_path, monkeypatch):
    _, old, _, _, ranges = setup(tmp_path, monkeypatch)
    dist = tmp_path / 'dist'; dist.mkdir(); (dist / 'assets').mkdir(); (dist / 'index.html').write_text('site')
    client = TestClient(create_pilot_app(dist, tmp_path))
    assert client.post('/api/courts/court01/quote', json={'ranges': [ranges(old)]}).status_code == 422
