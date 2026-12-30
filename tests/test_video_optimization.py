"""Exercise the optional fast path without cameras, real payments or a GPU."""
import asyncio
from datetime import UTC, datetime, timedelta
from threading import Event
import subprocess
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.preview_warm import warm_ranges
from recorder.catalog import Segment, Piece, export_ranges
from recorder.substreams import alternate_pieces, secondary_base
from video_worker.processor import generate_preview_pieces, probe_video
from video_worker.encoding import h264_command, background_video, VideoBusy, video_slot


def fixture(path, color, *, size='320x180', seconds=3):
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i',f'color={color}:size={size}:rate=30',
                    '-t',str(seconds),'-c:v','libx264','-threads','2','-g','30','-pix_fmt','yuv420p',str(path)],check=True)
    return path


def payload(start, end):
    return {'start':start.isoformat(),'end':end.isoformat()}


def test_warm_ranges_preserve_window_anchor_and_gaps(tmp_path):
    t=datetime(2026,12,28,20,0,1,200000,tzinfo=UTC)
    end=t+timedelta(seconds=150)
    segments=[Segment(tmp_path/'a',t,t+timedelta(seconds=70)),
              Segment(tmp_path/'b',t+timedelta(seconds=70),end),
              Segment(tmp_path/'c',end+timedelta(seconds=10),end+timedelta(seconds=60))]
    ranges=warm_ranges(segments,end+timedelta(seconds=60))
    starts={a for a,b in ranges}
    assert t.replace(microsecond=0)+timedelta(seconds=1) in starts
    assert t.replace(second=30,microsecond=0) not in starts
    assert all(b-a==timedelta(seconds=30) for a,b in ranges)
    assert all(b<=end or a>=end+timedelta(seconds=10) for a,b in ranges)
    assert all(a>=end for a,b in warm_ranges(segments,end+timedelta(seconds=60),lookback=60))


def test_single_encode_crosses_two_sources_and_keeps_watermark(tmp_path,monkeypatch):
    monkeypatch.setenv('ARENA_PREVIEW_CANVAS','854x480')
    a=fixture(tmp_path/'a.mp4','red'); b=fixture(tmp_path/'b.mp4','blue')
    t=datetime.now(UTC); sa=Segment(a,t,t+timedelta(seconds=3)); sb=Segment(b,sa.end,sa.end+timedelta(seconds=3))
    dest=generate_preview_pieces([Piece(sa,1,3),Piece(sb,0,1)],tmp_path/'out.mp4')
    info=probe_video(dest)
    assert (info.width,info.height,info.codec)==(854,480,'h264')
    assert info.duration==pytest.approx(3,abs=.12)
    assert b'moof' in dest.read_bytes()
    def pixels(at):
        return subprocess.check_output(['ffmpeg','-v','error','-ss',str(at),'-i',str(dest),'-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
    p1,p2=pixels(.5),pixels(2.5)
    assert p1[0]>180 and p1[2]<80 and p2[2]>180 and p2[0]<80
    assert any(p1[i]>100 and p1[i+1]>100 and p1[i+2]>100 for i in range(0,len(p1),3))
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(dest),'-f','null','-'],check=True)


def test_new_paid_export_single_piece_is_faststart_and_exact(tmp_path,monkeypatch):
    monkeypatch.setenv('ARENA_CPU_VIDEO_PRESET','veryfast')
    monkeypatch.setenv('ARENA_CPU_VIDEO_THREADS','2')
    path=fixture(tmp_path/'input.mp4','blue',size='640x360')
    t=datetime.now(UTC)
    output=export_ranges([Segment(path,t,t+timedelta(seconds=3))],[(t+timedelta(seconds=.5),t+timedelta(seconds=2))],tmp_path/'paid.mp4',delivery_quality='original')
    info=probe_video(output); data=output.read_bytes()
    assert info.duration==pytest.approx(1.5,abs=.12) and info.width==640
    assert data.index(b'moov')<data.index(b'mdat')


def test_secondary_requires_calibration_and_full_coverage(tmp_path,monkeypatch):
    sub=tmp_path/'recordings'/'substreams'; sub.mkdir(parents=True)
    p=sub/'a.ts'; p.write_bytes(b'video')
    t=datetime.now(UTC)
    monkeypatch.setattr('recorder.catalog.load_catalog',lambda *_:[Segment(p,t,t+timedelta(seconds=40))])
    assert alternate_pieces(tmp_path,'court01',t,t+timedelta(seconds=30)) is None
    monkeypatch.setenv('ARENA_USE_SUBSTREAM','1')
    assert alternate_pieces(tmp_path,'court01',t,t+timedelta(seconds=30)) is None
    monkeypatch.setenv('ARENA_PREVIEW_SUBSTREAM_OFFSETS','{"court01":1}')
    assert alternate_pieces(tmp_path,'court01',t,t+timedelta(seconds=30)) is None
    pieces=alternate_pieces(tmp_path,'court01',t+timedelta(seconds=1),t+timedelta(seconds=31))
    assert len(pieces)==1 and pieces[0].start==0 and pieces[0].end==30
    p.unlink(); p.symlink_to(tmp_path/'outside')
    assert alternate_pieces(tmp_path,'court01',t+timedelta(seconds=1),t+timedelta(seconds=31)) is None


def test_secondary_base_local_only(monkeypatch):
    monkeypatch.setenv('ARENA_SUBSTREAM_RTSP_BASE','rtsp://127.0.0.1:8554/sub/')
    assert secondary_base()=='rtsp://127.0.0.1:8554/sub'
    monkeypatch.setenv('ARENA_SUBSTREAM_RTSP_BASE','rtsp://user:secret@192.168.1.1/stream')
    with pytest.raises(ValueError): secondary_base()


def test_secondary_failure_falls_back_to_original(tmp_path,monkeypatch):
    t=datetime.now(UTC)-timedelta(minutes=2)
    a=tmp_path/'main.ts'; a.write_bytes(b'main')
    b=tmp_path/'sub.ts'; b.write_bytes(b'sub')
    seg=Segment(a,t,t+timedelta(seconds=60)); alt=Segment(b,t,t+timedelta(seconds=60))
    monkeypatch.setattr('backend.main.load_catalog',lambda *_:[seg])
    monkeypatch.setattr('backend.main.alternate_pieces',lambda *_:[Piece(alt,0,30)])
    calls=[]
    def generate(source,output,**kw):
        calls.append(source)
        if source==b: raise RuntimeError('secondary damaged')
        output.write_bytes(b'watermarked')
    monkeypatch.setattr('backend.main.generate_preview',generate)
    c=TestClient(create_app(tmp_path)); r=c.post('/api/courts/court01/preview',json=payload(t,t+timedelta(seconds=30)))
    assert r.status_code==200 and calls==[b,a]
    assert c.get(r.json()['url']).content==b'watermarked'


def test_warm_cache_is_reused_by_api(tmp_path,monkeypatch):
    t=datetime.now(UTC).replace(microsecond=0)-timedelta(minutes=2)
    t=t.replace(second=0)
    source=tmp_path/'main.ts'; source.write_bytes(b'closed')
    seg=Segment(source,t,t+timedelta(seconds=30))
    monkeypatch.setenv('ARENA_PREVIEW_WARM','1')
    monkeypatch.setenv('ARENA_PREVIEW_DIAGNOSTICS','1')
    monkeypatch.setattr('backend.main.load_catalog',lambda root,court:[seg] if court=='court01' else [])
    called=Event(); calls=[]
    def generate(source,output,**kw):
        output.write_bytes(b'watermarked'); calls.append(source); called.set()
    monkeypatch.setattr('backend.main.generate_preview',generate)
    with TestClient(create_app(tmp_path)) as client:
        assert called.wait(5)
        for _ in range(30):
            r=client.post('/api/courts/court01/preview',json=payload(t,t+timedelta(seconds=30)))
            if r.status_code==200: break
            time.sleep(.05)
        assert r.status_code==200 and r.json()['cache_hit'] is True
        assert client.get(r.json()['url']).content==b'watermarked'
    assert calls==[source]


def test_parallel_cache_hit_not_blocked_by_cold_encode(tmp_path,monkeypatch):
    t=datetime.now(UTC)-timedelta(minutes=2)
    source=tmp_path/'main.ts'; source.write_bytes(b'closed')
    monkeypatch.setenv('ARENA_PREVIEW_PARALLEL_HITS','1')
    monkeypatch.setenv('ARENA_PREVIEW_DIAGNOSTICS','1')
    monkeypatch.setattr('backend.main.load_catalog',lambda *_:[Segment(source,t,t+timedelta(seconds=60))])
    started,release=Event(),Event()
    def generate(source,output,clip):
        if clip.start==30:
            started.set()
            assert release.wait(5)
        output.write_bytes(b'watermarked')
    monkeypatch.setattr('backend.main.generate_preview',generate)
    app=create_app(tmp_path); url='/api/courts/court01/preview'
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as c:
            first=await c.post(url,json=payload(t,t+timedelta(seconds=30)))
            assert first.status_code==200
            cold=asyncio.create_task(c.post(url,json=payload(t+timedelta(seconds=30),t+timedelta(seconds=60))))
            try:
                assert await asyncio.to_thread(started.wait,3)
                hit=await asyncio.wait_for(c.post(url,json=payload(t,t+timedelta(seconds=30))),2)
                assert hit.status_code==200 and hit.json()['cache_hit'] is True
            finally:
                release.set()
                assert (await cold).status_code==200
    asyncio.run(run())


def test_background_slot_does_not_queue(monkeypatch):
    import video_worker.encoding as e
    from threading import BoundedSemaphore
    monkeypatch.setattr(e,'_slots',BoundedSemaphore(1))
    with video_slot(), background_video(), pytest.raises(VideoBusy):
        with video_slot(): pass


def test_vaapi_multi_filter_appends_hardware_upload(monkeypatch):
    monkeypatch.setenv('ARENA_VAAPI_PREVIEW_RATE_CONTROL','vbr')
    args=('ffmpeg','-filter_complex','[0:v]null[out]','-map','[out]','-c:v','libx264','-preset','fast','-pix_fmt','yuv420p','-b:v','500k','-maxrate','500k','-bufsize','1000k','out.mp4')
    result=h264_command(args,'vaapi',preview=True)
    assert '[0:v]null,format=nv12,hwupload[out]' in result and 'h264_vaapi' in result


def test_benchmark_environment_isolation(monkeypatch):
    from recorder.benchmark import benchmark_environment
    monkeypatch.setenv('ARENA_RECORDINGS_MOUNT_ID','real-disk')
    monkeypatch.setenv('ARENA_TEST_PAYMENTS','0')
    monkeypatch.setenv('MERCADO_PAGO_ACCESS_TOKEN','secret')
    monkeypatch.setenv('ARENA_SUBSTREAM_RTSP_BASE','secret')
    args=SimpleNamespace(encoder='vaapi',optimized=True,dual_stream=True)
    e=benchmark_environment(args,'rtsp://127.0.0.1:8554/isolated')
    assert e['ARENA_SUBSTREAM_RTSP_BASE']=='rtsp://127.0.0.1:8554/isolated/sub'
    assert e['ARENA_VIDEO_ENCODER']=='vaapi' and e['ARENA_PREVIEW_WARM']=='1'
    assert all(k not in e for k in ('MERCADO_PAGO_ACCESS_TOKEN','ARENA_RECORDINGS_MOUNT_ID','ARENA_TEST_PAYMENTS'))


def test_benchmark_matches_actual_virtual_window(tmp_path):
    from recorder.benchmark import editor_ranges
    t=datetime(2026,12,28,20,0,1,200000,tzinfo=UTC)
    rows=[payload(t,t+timedelta(seconds=180))]
    actual=editor_ranges(rows,virtual=True)
    assert len(actual)==3
    assert [datetime.fromisoformat(x['start']).second for x in actual]==[2,32,2]
    assert all(datetime.fromisoformat(x['end'])-datetime.fromisoformat(x['start'])==timedelta(seconds=30) for x in actual)


def test_real_ffmpeg_vaapi_failure_falls_back_to_cpu(tmp_path,monkeypatch,caplog):
    from video_worker.processor import generate_preview
    from video_worker.models import ClipRange
    path=fixture(tmp_path/'input.mp4','blue')
    monkeypatch.setenv('ARENA_VIDEO_ENCODER','vaapi')
    monkeypatch.setenv('ARENA_VAAPI_DEVICE',str(tmp_path/'nonexistent-render-device'))
    out=generate_preview(path,tmp_path/'preview.mp4',clip=ClipRange(0,1))
    assert probe_video(out).duration==pytest.approx(1,abs=.12)
    assert 'retrying entire export on CPU' in caplog.text


def test_secondary_capture_is_lower_priority(tmp_path):
    from recorder.continuous import Camera
    from unittest.mock import patch
    with patch('recorder.continuous.subprocess.Popen') as launch:
        c=Camera('court01','rtsp://127.0.0.1:8554/sub/court01',low_priority=True)
        c.tick(tmp_path,60,3)
        assert launch.call_args.args[0][:4]==['nice','-n','10','ffmpeg']
