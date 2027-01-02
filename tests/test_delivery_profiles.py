from datetime import UTC, datetime, timedelta
from uuid import uuid4, UUID
import subprocess
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.orders import OrderStore
from recorder.catalog import Segment, export_ranges
from video_worker import probe_video
from video_worker.encoding import h264_command


def test_social_profile_is_part_of_idempotent_order(tmp_path, monkeypatch):
    now = datetime.now(UTC) - timedelta(minutes=1)
    monkeypatch.setattr('backend.main.load_catalog', lambda *_: [Segment(tmp_path/'src.mp4', now, now+timedelta(seconds=30))])
    with TestClient(create_app(tmp_path)) as client:
        headers = {'X-Order-Token': str(uuid4())}
        path = '/api/courts/court01/orders'
        body = {'ranges': [{'start': now.isoformat(), 'end': (now+timedelta(seconds=30)).isoformat()}], 'quality':'social'}
        result = client.post(path, json=body, headers=headers)
        assert result.status_code == 201, result.text
        order = result.json()
        assert order['quality'] == 'social' and order['price_cents'] == 250
        assert client.post(path, json=body, headers=headers).json() == order
        assert client.post(path, json=body | {'quality':'original'}, headers=headers).status_code == 409
        assert client.post(path, json=body | {'quality':'invalid'}, headers=headers).status_code == 422
        assert client.post('/api/orders/recover', headers=headers).json()['quality'] == 'social'


def test_retry_persists_and_terminates(tmp_path, monkeypatch):
    monkeypatch.setattr('backend.orders.EXPORT_RETRY_DELAYS', (0, 0))
    token = uuid4(); path = tmp_path/'orders.sqlite3'
    store = OrderStore(path)
    order = store.create(token, {'court':'court01','mode':'replay','delivery':'combined','ranges':[]}, {'duration_seconds':30,'price_cents':250,'currency':'BRL'})
    identifier = UUID(order['id'])
    store.mark_test_paid(identifier, token)
    for attempt in range(3):
        assert store.claim()['id'] == order['id']
        store.retry_export(order['id'])
        store = OrderStore(path)
        assert store.get(identifier, token)['status'] == ('paid' if attempt < 2 else 'failed')
    assert store.claim() is None
    with store.connection() as db:
        assert db.execute('SELECT export_failures FROM orders').fetchone()[0] == 3


def test_retry_backoff_does_not_block_other_orders(tmp_path):
    store = OrderStore(tmp_path/'orders.sqlite3')
    def paid():
        token = uuid4(); o = store.create(token, {'court':'court01','mode':'replay','delivery':'combined','ranges':[]}, {'duration_seconds':30,'price_cents':250,'currency':'BRL'})
        store.mark_test_paid(UUID(o['id']),token)
        return o['id']
    a = paid(); b = paid()
    assert store.claim()['id'] == a
    store.retry_export(a)
    assert store.claim()['id'] == b
    store.finish(b, True)


def test_profiles_real_ffmpeg(tmp_path, monkeypatch):
    monkeypatch.setenv('ARENA_VIDEO_ENCODER','cpu')
    now = datetime.now(UTC)
    source = tmp_path/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=1600x900:rate=30','-t','1','-c:v','libx264','-threads','2',str(source)],check=True)
    segments = [Segment(source,now,now+timedelta(seconds=1))]
    for quality, dims in [('original',(1600,900)),('social',(1280,720))]:
        dest = tmp_path/f'{quality}.mp4'
        export_ranges(segments,[(now,now+timedelta(seconds=1))],dest,delivery_quality=quality)
        info = probe_video(dest)
        assert (info.width,info.height)==dims
        assert abs(info.duration-1)<.12
    assert (tmp_path/'social.mp4').stat().st_size < (tmp_path/'original.mp4').stat().st_size


def test_social_hardware_command_vbr():
    args = ('ffmpeg','-vf','scale=1280:720','-c:v','libx264','-crf','25','-b:v','1400k','-maxrate','1800k','-bufsize','3600k','out.mp4')
    va = h264_command(args,'vaapi',social=True)
    assert va[va.index('-rc_mode')+1]=='VBR' and '-maxrate' in va and '-crf' not in va
    cpu = h264_command(args,'cpu',social=True)
    assert '-b:v' not in cpu and '-crf' in cpu and '-maxrate' in cpu


def test_cpu_fallback_follows_the_same_setting_and_keeps_the_video(tmp_path, monkeypatch):
    """When the GPU fails: the same picture size, rate and duration, one encode, a file of a similar level."""
    import recorder.catalog as catalog
    commands, run = [], catalog._run
    def gpu_fails(*args, **options):
        commands.append(args)
        if 'h264_vaapi' in args:
            raise catalog.CatalogError('sem GPU')
        run(*args, **options)
    monkeypatch.setattr(catalog, '_run', gpu_fails)
    monkeypatch.setenv('ARENA_VIDEO_ENCODER', 'vaapi')
    now = datetime.now(UTC)
    source = tmp_path/'source.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=1280x720:rate=30','-t','2','-c:v','libx264','-threads','2',str(source)],check=True)
    sizes = {}
    for qp in (None, 24, 34):
        monkeypatch.delenv('ARENA_VAAPI_QP', raising=False)
        if qp:
            monkeypatch.setenv('ARENA_VAAPI_QP', str(qp))
        commands.clear()
        dest = tmp_path/f'{qp}.mp4'
        export_ranges([Segment(source,now,now+timedelta(seconds=2))],[(now+timedelta(seconds=.5),now+timedelta(seconds=1.5))],dest,delivery_quality='original')
        gpu, cpu = commands
        assert gpu[gpu.index('-qp')+1] == str(qp or 28) and cpu[cpu.index('-crf')+1] == str((qp or 28) - 2)
        info = probe_video(dest)
        assert (info.width, info.height) == (1280, 720) and abs(info.duration - 1) < .04
        stream = subprocess.run(['ffprobe','-v','error','-select_streams','v','-show_entries','stream=codec_name,pix_fmt,avg_frame_rate','-of','csv=p=0',str(dest)],check=True,capture_output=True,text=True).stdout.strip()
        assert stream == 'h264,yuv420p,30/1'
        sizes[qp] = dest.stat().st_size
    assert sizes[24] > sizes[None] > sizes[34]
    commands.clear()
    export_ranges([Segment(source,now,now+timedelta(seconds=2))],[(now,now+timedelta(seconds=1))],tmp_path/'s.mp4',delivery_quality='social')
    assert commands[1][commands[1].index('-crf')+1] == '25'  # social: untouched
