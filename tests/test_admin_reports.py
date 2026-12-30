"""Aggregates of the private panel: correct, protected and never invented."""
from datetime import UTC, date, datetime, timedelta
import json

import pytest

from backend import reports
from backend.admin import PAID_CENTS_SQL, register_order_status
from backend.media_delivery import MediaDelivery, write_metrics
from backend.main import create_app
from backend.orders import OrderStore
from backend.r2_cache import Config, R2Cache
from backend.usage import USAGE_FILE, Usage, read_usage
from recorder import maintenance
from recorder.continuous import ARENA_ZONE
from recorder.settings import Settings
from fastapi.testclient import TestClient
from test_admin import AUTH, admin, login, make_order
from video_worker import encoding

NOW = datetime(2026, 12, 30, 23, 0, tzinfo=UTC)  # Wednesday, 20:00 in the arena


def order(store, created, status='expired', *, source='unknown', refund='none', court='court01', cents=500, ready=None, pix=None):
    _, item = make_order(store, 'pending_payment')
    with store.connection() as db:
        db.execute("UPDATE orders SET status=?,created_at=?,ready_at=?,payment_source=?,refund_state=?,price_cents=?,selection=json_set(selection,'$.court',?),payment_hold=? WHERE id=?",
                   (status, created.isoformat(), ready.isoformat() if ready else None, source, refund, cents, court,
                    int(bool(pix) and status == 'pending_payment'), item['id']))
        if pix:
            db.execute("CREATE TABLE IF NOT EXISTS pix_live (order_id TEXT PRIMARY KEY, provider_id TEXT, payment_id TEXT, state TEXT, qr TEXT, image TEXT, started_at TEXT)")
            db.execute("INSERT INTO pix_live(order_id,state,started_at) VALUES (?,?,?)", (item['id'], pix, created.isoformat()))
    return item['id']


def report(store, group='day', now=NOW):
    with store.connection() as db:
        db.execute('BEGIN')
        register_order_status(db, now)
        return reports.sales(db, now, group, PAID_CENTS_SQL)


@pytest.fixture
def store(tmp_path):
    return OrderStore(tmp_path / 'database' / 'orders.sqlite3')


def test_new_routes_require_the_admin_session(tmp_path):
    client = admin(tmp_path)
    paths = ('sales', 'sales?group=month', 'monitoring', 'orders?payment=live')
    for path in paths:
        assert client.get('/api/admin/' + path, headers=AUTH).status_code == 401
        assert TestClient(create_app(tmp_path)).get('/api/admin/' + path, headers=AUTH).status_code == 404
    assert login(client).status_code == 200
    for path in paths:
        result = client.get('/api/admin/' + path)
        assert result.status_code == 200 and result.headers['cache-control'] == 'no-store'
    assert client.get('/api/admin/sales?group=year').status_code == 422
    assert client.get('/api/admin/orders?payment=other').status_code == 422


def test_sales_use_local_days_and_keep_real_money_apart(store):
    # 02:59 UTC still belongs to the previous day in the arena; 03:00 does not.
    order(store, datetime(2026, 12, 30, 2, 59, tzinfo=UTC), source='pix_live', ready=NOW - timedelta(hours=20), cents=1000)
    order(store, datetime(2026, 12, 30, 3, 0, tzinfo=UTC), 'ready', source='pix_live', ready=NOW, cents=300, court='court03')
    order(store, NOW, 'paid', source='simulated', cents=9999)
    data = report(store)
    live = data['live']
    assert live['summary']['day']['current']['gross_cents'] == 300
    assert live['summary']['day']['previous']['gross_cents'] == 1000
    assert live['summary']['week']['current'] | {} == live['summary']['month']['current']
    assert live['range']['paid'] == 2 and live['range']['gross_cents'] == 1300
    assert live['courts']['court03']['gross_cents'] == 300 and live['courts']['court01']['gross_cents'] == 1000
    assert [b['gross_cents'] for b in live['series'][-2:]] == [1000, 300] and len(live['series']) == 30
    assert data['test']['range']['gross_cents'] == 9999
    assert data['fees'] is None and data['refused'] is None


def test_payment_states_and_refunds(store):
    order(store, NOW, 'pending_payment', pix='pending')
    order(store, NOW, 'pending_payment', pix='review')
    order(store, NOW, 'expired', pix='review')          # charge closed without payment
    order(store, NOW, 'pending_payment')                 # no charge yet
    order(store, NOW - timedelta(hours=3), 'pending_payment')  # derived expiry
    order(store, NOW, 'failed', source='pix_live', refund='confirmed', cents=700, pix='approved')
    order(store, NOW, 'failed', source='pix_live', refund='submitted', cents=200, pix='approved')
    data = report(store)
    assert data['live']['payments'] == {'approved': 2, 'pending': 1, 'review': 1, 'expired': 1}
    assert data['uncharged'] == {'pending': 1, 'expired': 1}
    total = data['live']['range']
    assert (total['gross_cents'], total['refunded_cents'], total['refund_pending_cents']) == (900, 700, 200)
    assert data['test']['range']['paid'] == 0


@pytest.mark.parametrize('group,first', [('day', '2026-12-01'), ('week', '2026-10-12'), ('month', '2026-01-01')])
def test_periods(store, group, first):
    data = report(store, group)
    assert data['start'] == first and data['end'] == '2026-12-30'
    assert len(data['live']['series']) == reports.BUCKETS[group]
    assert reports.period_starts(date(2026, 3, 1), 'month')[0] == date(2025, 4, 1)


def test_order_filters_by_payment_and_refund(tmp_path):
    store = OrderStore(tmp_path / 'database' / 'orders.sqlite3')
    now = datetime.now(UTC)
    live = order(store, now, 'paid', source='pix_live')
    failed = order(store, now, 'failed', source='pix_live', refund='review')
    done = order(store, now, 'failed', source='simulated', refund='simulated')
    order(store, now, 'pending_payment')
    client = admin(tmp_path)
    login(client)
    def ids(query):
        return {o['id'] for o in client.get('/api/admin/orders?' + query).json()['orders']}
    assert ids('payment=live') == {live, failed} and ids('payment=test') == {done}
    assert ids('refund=pending') == {failed} and ids('refund=done') == {done}


def test_availability_uses_the_schedule_and_only_existing_files(tmp_path):
    settings = Settings(weekend_start='15:00')
    opening = datetime(2026, 12, 30, 20, 0, tzinfo=UTC)
    folder = tmp_path / 'recordings' / 'court01' / '2026-12-30' / f'{opening:%Y%m%dT%H%M%S.%fZ}-0123abcd'
    folder.mkdir(parents=True)
    (folder / 'segments.csv').write_text('000000.ts,0,3600\n000001.ts,3600,7200\n000002.ts,7200,10800\n')
    for name in ('000000.ts', '000001.ts'):
        (folder / name).write_bytes(b'x')
    data = reports.availability(tmp_path, settings, NOW)
    assert data['expected_seconds'] == 3 * 3600
    assert data['courts']['court01'] == {'window_seconds': 7200, 'recent_seconds': 7200}
    assert data['courts']['court02'] == {'window_seconds': 0, 'recent_seconds': 0}
    # Before opening, the last complete window is the reference.
    start, end = reports.recording_window(settings, datetime(2026, 12, 30, 15, 0, tzinfo=UTC))
    assert start.date().isoformat() == '2026-12-29' and (end - start) == timedelta(hours=7)


def test_services_report_silence_instead_of_guessing(tmp_path):
    assert all(s['responding'] is None for s in reports.services(tmp_path, NOW).values())
    write_metrics(tmp_path, {'updated_at': (NOW - timedelta(minutes=5)).timestamp()})
    maintenance.publish_health(tmp_path, 'outside_window', NOW - timedelta(seconds=30))
    data = reports.services(tmp_path, NOW)
    assert data['site']['responding'] is False and data['site']['last_contact_at']
    assert data['maintenance']['responding'] is True and data['maintenance']['status'] == 'outside_window'
    assert [p.name for p in tmp_path.glob('.maintenance-*')] == [maintenance.HEARTBEAT]


def test_usage_is_persistent_bounded_and_tolerates_damage(tmp_path):
    clock = NOW.timestamp()
    usage = Usage(tmp_path, clock=lambda: clock)
    usage.add('preview_hits', 3)
    usage.peak('r2_peak_bytes', 10)
    usage.peak('r2_peak_bytes', 5)
    usage.flush()
    again = Usage(tmp_path, clock=lambda: clock)
    again.add('preview_hits')
    again.flush(force=True)
    assert read_usage(tmp_path) == {'2026-12-30': {'preview_hits': 4, 'r2_peak_bytes': 10}}
    (tmp_path / USAGE_FILE).write_text('{broken')
    assert read_usage(tmp_path) == {}
    fresh = Usage(tmp_path, clock=lambda: clock)
    fresh.days = {(date(2026, 1, 1) + timedelta(days=n)).isoformat(): {} for n in range(200)}
    fresh.add('preview_hits')
    fresh.flush(force=True)
    assert len(read_usage(tmp_path)) == 62


def test_free_tier_is_labelled_and_absent_without_measurements(tmp_path):
    assert reports.usage(tmp_path, NOW)['allowance'] is None
    (tmp_path / USAGE_FILE).write_text(json.dumps({'days': {
        '2026-12-29': {'r2_peak_bytes': 6 * 10**9, 'r2_class_a': 100, 'r2_preview_responses': 7},
        '2026-12-30': {'r2_peak_bytes': 9 * 10**9, 'r2_download_responses': 2},
        '2026-11-30': {'r2_peak_bytes': 9 * 10**9, 'r2_class_a': 999}}}))
    data = reports.usage(tmp_path, NOW)
    assert data['allowance'] == {'estimated': True, 'days_measured': 2, 'days_elapsed': 30, 'storage_gb_month': .5,
                                 'class_a': 100, 'class_b_minimum': 9, 'limits': reports.FREE_TIER}
    assert len(data['series']) == 14 and data['series'][0]['recorded'] is False and data['since'] == '2026-11-30'


class NoNetwork:
    def __getattr__(self, name):
        raise AssertionError('R2 contacted: ' + name)


def test_r2_status_never_contacts_the_bucket(tmp_path):
    cache = R2Cache(tmp_path, Config('a' * 32, 'bucket'), NoNetwork(), clock=lambda: 1000.0)
    assert cache.status()['synced'] is False
    identifier = '00000000-0000-4000-8000-000000000001'
    cache.objects = {f'rejogada-v1/previews/5000/{identifier}.mp4': 40, f'rejogada-v1/orders/{identifier}/1-2/a.mp4': 7}
    data = cache.status()
    assert (data['preview_bytes'], data['preview_objects'], data['order_bytes'], data['next_expiry']) == (40, 1, 7, 5000)
    assert identifier not in json.dumps(data) and 'a' * 32 not in json.dumps(data)


def test_service_state_reaches_the_metrics_file_without_secrets(tmp_path):
    with TestClient(create_app(tmp_path, test_payments=True)) as client:
        assert client.get('/api/health').status_code == 200
        for _ in range(100):
            if (tmp_path / '.media-delivery.json').exists():
                break
            __import__('time').sleep(.02)
        data = json.loads((tmp_path / '.media-delivery.json').read_text())
    assert data['encoder']['mode'] in ('cpu', 'vaapi', 'vaapi-strict') and data['r2'] is None
    assert not (tmp_path / USAGE_FILE).exists()  # nothing happened, nothing written


def test_telemetry_failure_never_stops_the_service(tmp_path):
    import asyncio
    async def run():
        async with MediaDelivery().telemetry(tmp_path, lambda: 1 / 0):
            await asyncio.sleep(.05)
    asyncio.run(run())


def test_encoder_results_distinguish_hardware_and_fallback(monkeypatch):
    monkeypatch.setattr(encoding, '_results', dict.fromkeys(encoding._results, 0))
    monkeypatch.setenv('ARENA_VIDEO_ENCODER', 'vaapi')
    assert encoding.with_encoder(lambda e: e, (RuntimeError,)) == 'vaapi'
    def broken(encoder):
        if encoder == 'vaapi':
            raise RuntimeError
        return encoder
    assert encoding.with_encoder(broken, (RuntimeError,)) == 'cpu'
    status = encoding.encoder_status()
    assert (status['hardware'], status['fallback'], status['last_result']) == (1, 1, 'fallback')
    monkeypatch.setenv('ARENA_VIDEO_ENCODER', 'vaapi-strict')
    with pytest.raises(RuntimeError):
        encoding.with_encoder(broken, (RuntimeError,))
    assert encoding.encoder_status()['failed'] == 1


def test_host_needs_two_readings_for_cpu(monkeypatch):
    values = iter([(100, 50, 1000, 400, 0), (200, 125, 1000, 400, 0)])
    monkeypatch.setattr(reports, 'host_stats', lambda: next(values))
    monkeypatch.setattr(reports, 'cpu_temperature_c', lambda: None)
    host = reports.Host()
    assert host.read()['cpu_percent'] is None
    second = host.read()
    assert second['cpu_percent'] == 25 and second['temperature_c'] is None and second['memory_available_bytes'] == 409600
