from datetime import datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen
from uuid import uuid4

from aceite import ACCEPTED
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'infrastructure' / 'benchmarks'))
from recorder.host import host_stats
from sintetico import (api, isolated, manifest_stats, process_snapshot, publisher_command, reserve_api_socket,
                       source_command, tree_ticks)
from video_worker import probe_video


def test_publisher_never_encodes():
    cmd = publisher_command(Path('fixture.mp4'), 'rtsp://127.0.0.1:8554/benchmark/court01')
    assert cmd[cmd.index('-c:v') + 1] == 'copy'
    assert '-re' in cmd and '-stream_loop' in cmd


def test_fixture_video_real_h264(tmp_path):
    path = tmp_path / 'fixture.mp4'
    subprocess.run(source_command(path, .5, '320x240', 15), check=True)
    video = probe_video(path)
    assert video.codec == 'h264'
    assert video.width == 320 and video.height == 240
    assert video.duration == pytest.approx(12, abs=.15)


def test_process_tree_and_host_metrics():
    assert tree_ticks({1:(0,5),2:(1,12),3:(2,7),4:(0,90)}, [1]) == 24
    assert tree_ticks({1:(0,5)}, [999]) == 0
    assert tree_ticks(process_snapshot(), [os.getpid()]) >= 0
    total,idle,ram,available,iowait=host_stats()
    assert total >= idle >= iowait >= 0 and ram >= available > 0


def test_manifest_only_counts_finalized_files(tmp_path):
    session=tmp_path/'recordings'/'court01'/'2026-11-30'/'test'
    session.mkdir(parents=True)
    (session/'000000.ts').write_bytes(b'test')
    (session/'000001.ts').write_bytes(b'test')
    (session/'segments.csv').write_text('000000.ts,0,10\n000001.ts,10,20\n000002.ts,20,30\npartial,')
    assert manifest_stats(tmp_path)['court01'] == (2,20)
    assert manifest_stats(tmp_path)['court02'] == (0,0)


def test_api_jobs_concurrently_with_real_recorded_segments(tmp_path):
    import socket
    import sys
    import time
    from concurrent.futures import ThreadPoolExecutor
    from recorder.continuous import ffmpeg_command, new_session
    source = tmp_path / 'source.mp4'
    subprocess.run(source_command(source, .5, '320x240', 30), check=True)
    for court in ['court01', 'court02']:
        session = new_session(tmp_path/'recordings', court)
        cmd = ffmpeg_command('unused', session, 6)
        cmd[cmd.index('-rtsp_transport'):cmd.index('-map')] = ['-i', str(source)]
        subprocess.run(cmd, check=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port = sock.getsockname()[1]
    server = subprocess.Popen([sys.executable, '-c',
        'import sys,uvicorn; from pathlib import Path; from backend.main import create_app; '
        'uvicorn.run(create_app(Path(sys.argv[1]),test_payments=True,public_mode=False),host="127.0.0.1",port=int(sys.argv[2]),proxy_headers=False,access_log=False)',
        str(tmp_path),str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f'http://127.0.0.1:{port}'

    def two_seconds(court):
        start = datetime.fromisoformat(api(base, f'/api/courts/{court}/recordings')['segments'][0]['start'])
        return {'start': start.isoformat(), 'end': (start + timedelta(seconds=2)).isoformat()}

    def size(url):
        with urlopen(base + url, timeout=30) as response:
            return len(response.read())

    def watch(court):
        return size(api(base, f'/api/courts/{court}/preview', two_seconds(court))['url'])

    def buy(court):
        token = str(uuid4())
        order = api(base, f'/api/courts/{court}/orders', {'mode': 'replay', 'delivery': 'combined', 'ranges': [two_seconds(court)]}, token)['id']
        api(base, f'/api/orders/{order}/simulate-payment', ACCEPTED, token)
        deadline = time.monotonic() + 25
        while api(base, f'/api/orders/{order}', token=token)['status'] != 'ready':
            assert time.monotonic() < deadline
            time.sleep(.2)
        return size(api(base, f'/api/orders/{order}/files', token=token)[0]['url'])
    try:
        deadline = time.monotonic()+15
        while True:
            try:
                api(base, '/api/health', timeout=1)
                break
            except OSError:
                if server.poll() is not None or time.monotonic()>deadline:
                    raise
                time.sleep(.1)
        with ThreadPoolExecutor(max_workers=2) as pool:
            preview = pool.submit(watch, 'court01')
            order = pool.submit(buy, 'court02')
            assert preview.result(timeout=30) > 0
            assert order.result(timeout=30) > 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill(); server.wait()


def test_reserved_api_socket_avoids_occupied_port():
    import socket
    with reserve_api_socket(0) as first:
        port = first.getsockname()[1]
        assert first.getsockname()[0] == '127.0.0.1'
        with pytest.raises(OSError):
            reserve_api_socket(port)
        with reserve_api_socket(0) as second:
            assert second.getsockname()[1] != port
            with socket.create_connection(second.getsockname(), timeout=2):
                conn, _ = second.accept()
                conn.close()


def test_uvicorn_inherits_reserved_socket(tmp_path):
    import sys
    import time
    with reserve_api_socket(0) as listener:
        port = listener.getsockname()[1]
        fd = listener.fileno()
        proc = subprocess.Popen([sys.executable, '-c',
            'import socket,sys,uvicorn; from pathlib import Path; from backend.main import create_app; '
            'sock=socket.socket(fileno=int(sys.argv[2])); '
            'app=create_app(Path(sys.argv[1]),test_payments=True,public_mode=False); '
            'uvicorn.Server(uvicorn.Config(app,proxy_headers=False,access_log=False)).run(sockets=[sock])',
            str(tmp_path), str(fd)], pass_fds=(fd,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic()+15
        while True:
            try:
                assert api(f'http://127.0.0.1:{port}', '/api/health', timeout=1) is not None
                break
            except OSError:
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise
                time.sleep(.1)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()


def test_the_service_under_test_never_sees_production_settings(monkeypatch):
    for name in ('ARENA_RECORDINGS_MOUNT_ID', 'ARENA_TEST_PAYMENTS', 'ARENA_R2_SECRET_KEY', 'ARENA_SUBSTREAM_RTSP_BASE', 'MERCADO_PAGO_ACCESS_TOKEN', 'MP_TOKEN'):
        monkeypatch.setenv(name, 'secret')
    found = isolated('vaapi')
    assert found['ARENA_VIDEO_ENCODER'] == 'vaapi' and found['ARENA_PREVIEW_WARM'] == '1'
    assert 'secret' not in found.values()
