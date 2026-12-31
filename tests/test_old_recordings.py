"""Recordings between 24 and 48 hours: reuse, R2 on demand, and leaving the public window."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.public_security import PREVIEW_TTL_SECONDS
from backend.r2_cache import Config, R2Cache
from recorder.catalog import Segment
from recorder.storage_manager import protected
from tests.test_r2_speculative import FakeS3

PREFIX = '/api/courts/court01'


def body(start, seconds=30):
    return {'start': start.isoformat(), 'end': (start + timedelta(seconds=seconds)).isoformat()}


@pytest.fixture
def old(tmp_path, monkeypatch):
    """Four days of recording, so that every age exists; the encoder only counts."""
    now = datetime.now(UTC).replace(microsecond=0)
    source, encoded = tmp_path / 'source.ts', []
    source.write_bytes(b'recording')
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(source, now - timedelta(hours=96), now)])

    def encode(_, output, **kwargs):
        time.sleep(.05)
        encoded.append(kwargs)
        output.write_bytes(b'preview')
    monkeypatch.setattr('backend.main.generate_preview', encode)
    monkeypatch.setenv('ARENA_PREVIEW_PARALLEL_HITS', '1')
    sdk = FakeS3()
    cloud = R2Cache(tmp_path, Config('a' * 32, 'rejogada-test'), sdk)
    return tmp_path, now, encoded, sdk, cloud


def test_many_visitors_of_an_old_block_encode_and_upload_it_once(old):
    root, now, encoded, sdk, cloud = old
    start = now - timedelta(hours=30)
    with TestClient(create_app(root, recording_window_hours=48, cloud=cloud), follow_redirects=False) as client:
        with ThreadPoolExecutor(8) as pool:
            answers = list(pool.map(lambda _: client.post(PREFIX + '/preview', json=body(start)), range(8)))
        assert {a.status_code for a in answers} == {200}
        assert len({a.json()['id'] for a in answers}) == 1 and len(encoded) == 1
        time.sleep(1)  # the optional queue has nothing left to send
        assert sdk.writes == 1
        assert client.get(answers[0].json()['url']).status_code == 307


def test_old_blocks_leave_r2_after_fifteen_minutes_and_reuse_the_local_file(old):
    root, now, encoded, sdk, cloud = old
    clock = [time.time()]
    cloud.clock = lambda: clock[0]
    start = now - timedelta(hours=36)
    client = TestClient(create_app(root, recording_window_hours=48, cloud=cloud), follow_redirects=False)
    from backend.orders import OrderStore
    store = OrderStore(root / 'database' / 'orders.sqlite3')
    for visit in range(3):
        for _ in range(4):
            assert client.post(PREFIX + '/preview', json=body(start)).status_code == 200
        assert len(sdk.files) == 1 and sdk.writes == visit + 1
        clock[0] += 901
        cloud.cleanup(store)
        assert not sdk.files  # the storage never grows with the number of visits
    assert len(encoded) == 1


def test_an_old_block_never_outlives_the_public_window_in_r2(old):
    root, now, _, sdk, cloud = old
    start = now - timedelta(hours=48) + timedelta(minutes=5)
    client = TestClient(create_app(root, recording_window_hours=48, cloud=cloud), follow_redirects=False)
    assert client.post(PREFIX + '/preview', json=body(start)).status_code == 200
    (key,) = sdk.files
    assert int(key.split('/')[2]) == int((start + timedelta(hours=48)).timestamp())


def test_the_edge_of_the_window_is_the_same_for_every_visitor_and_can_be_opened(old, monkeypatch):
    root, now, encoded, *_ = old
    client = TestClient(create_app(root, recording_window_hours=48))
    first = [datetime.fromisoformat(client.get(PREFIX + '/recordings?compact=true').json()['segments'][0]['start']) for _ in range(2) if not time.sleep(1.1)]
    # Visitors arriving at different seconds share the same 30-second blocks.
    assert all(s.timestamp() % 30 == 0 for s in first), first
    # Still valid when the page gets to ask for it.
    assert first[-1] >= datetime.now(UTC) - timedelta(hours=48) + timedelta(seconds=55)
    assert first[-1] <= datetime.now(UTC) - timedelta(hours=48) + timedelta(seconds=95)
    assert client.post(PREFIX + '/preview', json=body(first[-1])).status_code == 200


def test_leaving_the_window_blocks_new_access_but_not_an_existing_purchase(old, monkeypatch):
    root, now, *_ = old
    client = TestClient(create_app(root, test_payments=True, recording_window_hours=48))
    start = now - timedelta(hours=48) + timedelta(minutes=2)
    token = {'X-Order-Token': str(uuid4())}
    order = client.post(PREFIX + '/orders', json={'ranges': [body(start)]}, headers=token)
    assert order.status_code == 201
    preview = client.post(PREFIX + '/preview', json=body(start)).json()

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(minutes=10)
    monkeypatch.setattr('backend.main.datetime', Later)
    monkeypatch.setattr('backend.fulfillment.time.time', lambda: datetime.now(UTC).timestamp() + 600)
    # Nothing public is left…
    for path, data in (('/preview', body(start)), ('/quote', {'ranges': [body(start)]}), ('/orders', {'ranges': [body(start)]})):
        assert client.post(PREFIX + path, json=data, headers={'X-Order-Token': str(uuid4())}).status_code == 422
    assert client.get(preview['url']).status_code == 404
    # …but the order made in time is found, paid and keeps its source recording.
    assert client.post(PREFIX + '/orders', json={'ranges': [body(start)]}, headers=token).json()['id'] == order.json()['id']
    path = '/api/orders/' + order.json()['id']
    assert client.post(path + '/simulate-payment', headers=token).json()['status'] == 'paid'
    assert protected(root, datetime.now(UTC) + timedelta(days=8))['court01'] == [(start, start + timedelta(seconds=30))]


def test_local_preview_is_reused_for_a_day_after_it_was_made(old):
    """The local file expires by its own age, not by the age of the recording."""
    import os
    root, now, encoded, *_ = old
    client = TestClient(create_app(root, recording_window_hours=48))
    start = now - timedelta(hours=26)
    for _ in range(3):
        client.post(PREFIX + '/preview', json=body(start))
    assert len(encoded) == 1
    (made,) = Path(root / 'previews' / 'api').glob('*.mp4')
    past = time.time() - PREVIEW_TTL_SECONDS - 5
    os.utime(made, (past, past))
    client.post(PREFIX + '/preview', json=body(start))
    assert len(encoded) == 2
