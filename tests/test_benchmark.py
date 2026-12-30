import os
from pathlib import Path
import subprocess
from datetime import datetime, timedelta, UTC

import pytest

from recorder.benchmark import (estimated_bytes, source_command, publisher_command,
                                host_stats, process_snapshot, tree_ticks, manifest_stats, complete_hour, loopback_bytes)
from video_worker import probe_video


def test_estimate_four_streams_includes_margin():
    assert estimated_bytes(4, 3600) == 9_000_000_000
    assert estimated_bytes(.5, 72*3600) == 81_000_000_000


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
    assert all(n >= 0 for n in loopback_bytes())


def test_manifest_only_counts_finalized_files(tmp_path):
    session=tmp_path/'recordings'/'court01'/'2026-11-30'/'test'
    session.mkdir(parents=True)
    (session/'000000.ts').write_bytes(b'test')
    (session/'000001.ts').write_bytes(b'test')
    (session/'segments.csv').write_text('000000.ts,0,10\n000001.ts,10,20\n000002.ts,20,30\npartial,')
    assert manifest_stats(tmp_path)['court01'] == (2,20)
    assert manifest_stats(tmp_path)['court02'] == (0,0)


def test_clock_hour_detection_preserves_gaps():
    base=datetime(2026,11,30,21,tzinfo=UTC)
    rows=[{'start':(base+timedelta(minutes=i)).isoformat(),'end':(base+timedelta(minutes=i+1)).isoformat()} for i in range(60)]
    assert complete_hour(rows)=={'start':base.isoformat(),'end':(base+timedelta(hours=1)).isoformat()}
    assert complete_hour(rows[:20]+rows[21:]) is None
    assert complete_hour(rows[1:]) is None


def test_api_jobs_concurrently_with_real_recorded_segments(tmp_path):
    import socket
    import sys
    import time
    from concurrent.futures import ThreadPoolExecutor
    from recorder.benchmark import api, preview_job, order_job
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
            preview = pool.submit(preview_job,base,'court01',2)
            order = pool.submit(order_job,base,'court02',2)
            assert preview.result(timeout=30)['bytes'] > 0
            assert order.result(timeout=30)['bytes'] > 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill(); server.wait()


def test_editor_ranges_clock_alignment_and_gap():
    from recorder.benchmark import editor_ranges
    start=datetime(2026,12,1,21,0,1,tzinfo=UTC)
    row=lambda a,b: {'start':(start+timedelta(seconds=a)).isoformat(),'end':(start+timedelta(seconds=b)).isoformat()}
    assert not editor_ranges([row(0,60),row(61,120)])
    ranges=editor_ranges([row(0,180)])
    assert [datetime.fromisoformat(r['start']).second for r in ranges]==[30,0,30]
    assert all(datetime.fromisoformat(r['end'])-datetime.fromisoformat(r['start'])==timedelta(seconds=30) for r in ranges)
    assert datetime.fromisoformat(ranges[-1]['start'])==start+timedelta(seconds=149)


def test_editor_job_reuses_ranges_and_retries(monkeypatch):
    import recorder.benchmark as b
    from urllib.error import HTTPError
    from email.message import Message
    headers=Message();headers['Retry-After']='5'
    calls=[]
    def api(base,path,body=None,**kwargs):
        calls.append((path,body))
        if len(calls)==1:raise HTTPError(base+path,429,'busy',headers,None)
        if kwargs.get('download'):return 100
        return {'url':'/api/previews/test','id':'test'}
    monkeypatch.setattr(b,'api',api);monkeypatch.setattr(b.time,'sleep',lambda _:None)
    ranges=[{'start':'a','end':'b'},{'start':'c','end':'d'},{'start':'e','end':'f'}]
    result=b.editor_job('http://localhost','court01',ranges)
    assert result['bytes']==300 and result['requests'][0]['admission_retries']==1
    assert [r['range'] for r in result['requests']]==ranges
    assert calls[0]==calls[1]


def test_reserved_api_socket_avoids_occupied_port():
    import socket
    from recorder.benchmark import reserve_api_socket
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
    from recorder.benchmark import reserve_api_socket, api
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


def test_preview_failure_diagnostic_is_allowlisted(monkeypatch):
    import recorder.benchmark as b
    from io import BytesIO
    from email.message import Message
    from urllib.error import HTTPError
    import json
    for detail, expected in [('Preview queue busy. Please retry.', 'preview_queue'),
                             ('Could not generate preview', 'preview_generation'),
                             ('https://example.invalid/?secret=private', 'unknown')]:
        def rejected(*args, **kwargs):
            raise HTTPError('http://localhost/secret', 503, 'busy', Message(),
                            BytesIO(json.dumps({'detail': detail}).encode()))
        monkeypatch.setattr(b, 'api', rejected)
        with pytest.raises(RuntimeError, match=f'Preview API HTTP 503; reason={expected}; retries=0') as error:
            b.editor_job('http://localhost', 'court01', [{'start': 'a', 'end': 'b'}])
        assert 'secret' not in str(error.value)


def test_preview_admission_exhaustion_keeps_reason(monkeypatch):
    import recorder.benchmark as b
    from io import BytesIO
    from email.message import Message
    from urllib.error import HTTPError
    headers = Message(); headers['Retry-After'] = '5'
    def rejected(*args, **kwargs):
        raise HTTPError('http://localhost', 503, 'busy', headers,
                        BytesIO(b'{"detail":"Preview queue busy. Please retry."}'))
    monkeypatch.setattr(b, 'api', rejected)
    monkeypatch.setattr(b.time, 'sleep', lambda _: None)
    with pytest.raises(RuntimeError, match='reason=preview_queue; retries=4'):
        b.editor_job('http://localhost', 'court01', [{'start': 'a', 'end': 'b'}])
