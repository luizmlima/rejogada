"""Recordings between 24 and 48 hours: reuse, R2 on demand, and leaving the public window."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.public_security import PREVIEW_LINK_SECONDS, PREVIEW_TTL_SECONDS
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


def test_a_block_finished_for_who_left_is_kept_here_and_sent_for_the_next(old, monkeypatch):
    from threading import Event
    root, now, _, sdk, cloud = old
    visits, encoded = [], []

    def visit():
        visits.append(Event())
        return visits[-1]

    def encode(_, output, **kwargs):
        encoded.append(kwargs)
        output.write_bytes(b'preview')
        visits[-1].set()  # the page closes while the block is being encoded
    monkeypatch.setattr('backend.public_security.Event', visit)
    monkeypatch.setattr('backend.main.generate_preview', encode)
    client = TestClient(create_app(root, recording_window_hours=48, cloud=cloud), follow_redirects=False)
    request = body(now - timedelta(hours=30))
    client.post(PREFIX + '/preview', json=request)
    assert len(encoded) == 1 and sdk.writes == 0
    assert client.post(PREFIX + '/preview', json=request).status_code == 200
    assert len(encoded) == 1 and sdk.writes == 1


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


def test_local_preview_is_reused_for_two_days_after_it_was_made(old):
    """The local file expires by its own age, not by the age of the recording."""
    import os
    root, now, encoded, *_ = old
    client = TestClient(create_app(root, recording_window_hours=48))
    start = now - timedelta(hours=26)
    for _ in range(3):
        client.post(PREFIX + '/preview', json=body(start))
    assert len(encoded) == 1
    (made,) = Path(root / 'previews' / 'api').glob('*.mp4')
    past = time.time() - 47 * 3600
    os.utime(made, (past, past))
    answer = client.post(PREFIX + '/preview', json=body(start)).json()
    assert len(encoded) == 1
    # A longer life on this disk does not make the signed address last longer.
    assert int(answer['url'].split('expires=')[1].split('&')[0]) <= time.time() + PREVIEW_LINK_SECONDS + 1
    past = time.time() - PREVIEW_TTL_SECONDS - 5
    os.utime(made, (past, past))
    client.post(PREFIX + '/preview', json=body(start))
    assert len(encoded) == 2


# --- fifteen more minutes for who was already editing --------------------------

class Clock:
    """Moves the 48-hour limit without waiting: the recordings stay where they are."""

    def __init__(self, monkeypatch):
        import backend.main as main
        self.now = time.time()
        clock = self

        class Moved(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.fromtimestamp(clock.now, tz)
        monkeypatch.setattr(main, 'datetime', Moved)
        monkeypatch.setattr(main.time, 'time', lambda: clock.now)


@pytest.fixture
def editing(old, monkeypatch):
    root, now, encoded, sdk, cloud = old
    clock = Clock(monkeypatch)
    cloud.clock = lambda: clock.now
    client = TestClient(create_app(root, test_payments=True, recording_window_hours=48, cloud=cloud), follow_redirects=False)
    # A cut in the middle of a clock hour, five minutes before leaving the site.
    start = now.replace(minute=30, second=0) - timedelta(hours=60)
    limit = (start + timedelta(hours=48)).timestamp()
    clock.now = limit - 300
    return client, clock, start, limit, sdk


def ask(client, path, data, *passes, court='court01'):
    headers = {'X-Order-Token': str(uuid4())} | ({'X-Edit-Pass': ','.join(passes)} if passes else {})
    return client.post(f'/api/courts/{court}/{path}', json=data, headers=headers)


def everything(client, start, *passes, **kwargs):
    return {ask(client, 'preview', body(start), *passes, **kwargs).status_code,
            ask(client, 'quote', {'ranges': [body(start)]}, *passes, **kwargs).status_code,
            ask(client, 'orders', {'ranges': [body(start)]}, *passes, **kwargs).status_code}


def test_editing_that_began_in_time_has_fifteen_more_minutes(editing):
    client, clock, start, limit, sdk = editing
    mine = ask(client, 'preview', body(start)).json()['edit_pass']
    clock.now = limit + 899
    assert everything(client, start) == {422}  # a new visitor
    answer = ask(client, 'preview', body(start), mine)
    assert answer.status_code == 200 and client.get(answer.json()['url']).status_code == 200
    assert ask(client, 'quote', {'ranges': [body(start)]}, mine).json()['price_cents'] == 250
    order = ask(client, 'orders', {'ranges': [body(start)]}, mine)
    assert order.status_code == 201
    # The listing does not open again, and nothing expired returns to R2.
    listed = client.get(PREFIX + '/recordings').json()['segments']
    assert min(datetime.fromisoformat(s['start']).timestamp() for s in listed) > clock.now - 48 * 3600
    assert sdk.writes == 1
    clock.now = limit + 901
    assert everything(client, start, mine) == {422}
    assert client.get(answer.json()['url']).status_code == 404
    # The order keeps its own validity.
    path = '/api/orders/' + order.json()['id']
    token = {'X-Order-Token': order.request.headers['X-Order-Token']}
    assert client.post(path + '/simulate-payment', headers=token).json()['status'] == 'paid'


def test_the_extra_time_cannot_be_renewed(editing):
    client, clock, start, limit, _ = editing
    passes = [ask(client, 'preview', body(start)).json()['edit_pass']]
    # Reopening again and again, also during the extra time itself.
    for moment in (limit - 60, limit + 60, limit + 600, limit + 890):
        clock.now = moment
        passes.append(ask(client, 'preview', body(start), *passes[:1]).json()['edit_pass'])
    # What was obtained after the limit does not even work alone…
    clock.now = limit + 895
    assert [ask(client, 'quote', {'ranges': [body(start)]}, p).status_code for p in passes] == [200, 200, 422, 422, 422]
    # …and nothing works later.
    clock.now = limit + 901
    for attempt in (passes[:4], passes[1:], passes[-1:]):
        assert everything(client, start, *attempt) == {422}


def test_an_edit_pass_only_covers_its_court_hour_and_moment(editing):
    client, clock, start, limit, _ = editing
    mine = ask(client, 'preview', body(start)).json()['edit_pass']
    clock.now = limit + 60
    assert everything(client, start, mine) == {200, 201}
    assert everything(client, start, mine, court='court02') == {422}
    assert everything(client, start - timedelta(hours=1), mine) == {422}
    # Same hour, but that moment had already left the site when the editing began.
    assert everything(client, start - timedelta(minutes=6), mine) == {422}
    # One expired cut without proof refuses the whole purchase.
    both = {'ranges': [body(start - timedelta(hours=1)), body(start)]}
    assert ask(client, 'orders', both, mine).status_code == 422


def test_forged_and_damaged_passes_are_refused(editing, tmp_path):
    client, clock, start, limit, _ = editing
    mine = ask(client, 'preview', body(start)).json()['edit_pass']
    hour, issued, signature = mine.split('.')
    clock.now = limit + 60
    forged = [f'{hour}.{int(issued) - 1}.{signature}', f'{int(hour) + 1}.{issued}.{signature}', f'{hour}.{issued}.{"0" * 64}', f'{hour}.{issued}', mine + '0',
              mine.upper(), '', '..', ',,,,', 'a' * 500, f'-{mine}', f'{hour}.{issued}.' + 'é'.encode().decode('latin-1') * 64]
    for value in forged:
        headers = {'X-Edit-Pass': value.encode('latin-1'), 'X-Order-Token': str(uuid4())}
        assert client.post(PREFIX + '/quote', json={'ranges': [body(start)]}, headers=headers).status_code == 422, value
    assert everything(client, start, 'x' * 600) == {422}
    # No long list of guesses: only the first four are read.
    assert ask(client, 'quote', {'ranges': [body(start)]}, 'a', 'b', 'c', 'd', mine).status_code == 422
    # Another server (or this one restarted) does not recognize it.
    other = TestClient(create_app(tmp_path / 'other', recording_window_hours=48))
    assert ask(other, 'quote', {'ranges': [body(start)]}, mine).status_code == 422
