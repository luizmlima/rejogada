from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import os
import subprocess
import time

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.orders import OrderStore
from backend.public_security import (IMAGE_ADMISSION_SLOTS, LIMITS, PREVIEW_TTL_SECONDS, TUNNEL_LIMITS, PublicGuard,
                                     RequestLimits, group_for)
from recorder.catalog import Segment
from recorder.storage_manager import plan
from video_worker.filmstrip import MAX_FILMSTRIP_BYTES

BITS = 8
UNIT = 120


@pytest.fixture(scope='module')
def source(tmp_path_factory):
    """Eight seconds at 30 fps; every frame carries its own number in white bars."""
    path = tmp_path_factory.mktemp('media') / 'numbered.ts'
    marks = ','.join(f"drawbox=x={i * 80}:y=0:w=80:h=100:c=white:t=fill:enable='mod(floor(n/{2 ** i})\\,2)'" for i in range(BITS))
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'color=c=black:s=640x360:r=30,{marks}', '-t', '8', '-c:v', 'libx264',
                    '-preset', 'ultrafast', '-g', '60', '-bf', '0', '-pix_fmt', 'yuv420p', '-f', 'mpegts', str(path)], check=True)
    return path


@pytest.fixture
def arena(tmp_path, source, monkeypatch):
    base = datetime.fromtimestamp((int(time.time()) - 7200) // UNIT * UNIT, UTC)
    segments = []
    for index in range(3):  # 24 s recorded, then nothing
        path = tmp_path / f'{index}.ts'
        path.write_bytes(source.read_bytes())
        segments.append(Segment(path, base + timedelta(seconds=8 * index), base + timedelta(seconds=8 * index + 8)))
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: segments)
    return tmp_path, int(base.timestamp()), segments


def files(root):
    return sorted((root / 'previews' / 'api').glob('*'))


def test_filmstrip_shape_and_missing_recording(arena):
    root, base, _ = arena
    response = TestClient(create_app(root)).get(f'/api/courts/court01/filmstrip/{base}')
    assert response.status_code == 200 and 0 < len(response.content) <= MAX_FILMSTRIP_BYTES
    assert response.headers['content-type'] == 'image/webp' and response.headers['cache-control'] == 'no-store'
    path = root / 'strip.webp'
    path.write_bytes(response.content)
    size = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=width,height', '-of', 'csv=p=0', str(path)], capture_output=True, text=True).stdout.strip()
    assert size == '1920,90'
    means = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-vf', 'scale=12:1:flags=area,format=gray', '-f', 'rawvideo', '-'], capture_output=True).stdout
    assert all(value > 18 for value in means[:2]) and all(value <= 17 for value in means[3:]), list(means)


def test_equal_requests_generate_once_and_survive_a_restart(arena, monkeypatch):
    root, base, _ = arena
    import backend.filmstrips as module
    calls = []
    real = module.generate_filmstrip
    monkeypatch.setattr(module, 'generate_filmstrip', lambda *a: (calls.append(1), time.sleep(.2), real(*a)))
    client = TestClient(create_app(root))
    with ThreadPoolExecutor(6) as pool:
        answers = list(pool.map(lambda _: client.get(f'/api/courts/court01/filmstrip/{base}'), range(6)))
    assert {a.status_code for a in answers} == {200} and len({a.content for a in answers}) == 1
    assert TestClient(create_app(root)).get(f'/api/courts/court01/filmstrip/{base}').content == answers[0].content
    assert len(calls) == 1 and [p.suffix for p in files(root)] == ['.webp']


def test_images_follow_the_recording_and_the_public_window(arena):
    root, base, segments = arena
    client = TestClient(create_app(root, recording_window_hours=48))
    get = lambda path, court='court01': client.get(f'/api/courts/{court}/filmstrip/{path}').status_code
    assert get(base) == 200
    # Nothing outside the recording, off the grid or for an unknown court.
    assert [get(base + 1), get(base + UNIT), get(-UNIT), get(99999999999960), get(base, 'court09')] == [422, 404, 422, 422, 404]
    # The cached image disappears with the 48-hour window…
    narrow = TestClient(create_app(root, recording_window_hours=1))
    assert narrow.get(f'/api/courts/court01/filmstrip/{base}').status_code == 404
    # …and with the original recording.
    segments[0].path.unlink()
    assert get(base) == 404


def test_expired_images_are_replaced_and_collected(arena):
    root, base, _ = arena
    client = TestClient(create_app(root))
    client.get(f'/api/courts/court01/filmstrip/{base}')
    (old,) = files(root)
    past = time.time() - PREVIEW_TTL_SECONDS - 5
    os.utime(old, (past, past))
    client.get(f'/api/courts/court01/filmstrip/{base}')
    assert len(files(root)) == 2
    OrderStore(root / 'database' / 'orders.sqlite3')
    assert [c.path for c in plan(root, datetime.now(UTC)) if c.kind == 'preview'] == [old]


def test_failure_leaves_no_file_and_is_not_retried_by_the_browser(arena):
    root, base, segments = arena
    for segment in segments:
        segment.path.write_bytes(b'broken')
    response = TestClient(create_app(root)).get(f'/api/courts/court01/filmstrip/{base}')
    assert response.status_code == 503 and 'retry-after' not in response.headers
    assert files(root) == []


def test_images_never_spend_the_budget_of_previews_or_checkout():
    assert group_for('/api/courts/court01/filmstrip/1200', 'GET') == 'image'
    for limits in (LIMITS, TUNNEL_LIMITS):
        admission = RequestLimits(clock=lambda: 0, limits=limits)
        while admission.allow('arena', 'image'):
            pass
        assert all(admission.allow('arena', group) for group in ('all', 'preview', 'catalog', 'order'))


def test_a_full_image_queue_does_not_block_the_site(arena):
    root, base, _ = arena
    app = create_app(root)
    client = TestClient(app)
    assert client.get('/api/health').status_code == 200
    guard = app.middleware_stack
    while not isinstance(guard, PublicGuard):
        guard = guard.app
    for _ in range(IMAGE_ADMISSION_SLOTS):
        assert guard.image_slots.acquire(blocking=False)
    busy = client.get(f'/api/courts/court01/filmstrip/{base}')
    assert busy.status_code == 503 and busy.headers['retry-after'] == '5'
    assert client.get('/api/courts/court01/recordings').status_code == 200


def test_filmstrips_use_low_priority_and_no_video_slot(arena, monkeypatch):
    root, base, _ = arena
    import video_worker.filmstrip as worker
    commands = []
    real = subprocess.run
    monkeypatch.setattr(worker.subprocess, 'run', lambda cmd, **k: (commands.append(cmd), real(cmd, **k))[1])
    monkeypatch.setattr('video_worker.encoding.video_slot', lambda: pytest.fail('video slot used'))
    TestClient(create_app(root)).get(f'/api/courts/court01/filmstrip/{base}')
    encodes = [c for c in commands if 'libwebp' in c]
    assert [c[:3] for c in encodes] == [['nice', '-n', '19']]
    assert not any('vaapi' in str(part) for c in encodes for part in c)
