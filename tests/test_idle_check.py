from datetime import UTC, datetime, timedelta
import importlib.util
import os
from pathlib import Path

import pytest

from backend.orders import OrderStore
from recorder.health import publish

SPEC = importlib.util.spec_from_file_location('ocioso', Path(__file__).parents[1] / 'infrastructure' / 'benchmarks' / 'verificar-ocioso.py')
idle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(idle)
AFTERNOON = datetime(2026, 12, 31, 18, tzinfo=UTC)  # 15:00 at the arena, a Thursday


def order(storage, status, age, ready=None, hold=0):
    path = storage / 'database' / 'orders.sqlite3'
    store = OrderStore(path)
    with store.connection() as db:
        db.execute('INSERT INTO orders (id,token_hash,selection,duration_seconds,price_cents,currency,status,created_at,ready_at,payment_hold) VALUES (?,?,?,?,?,?,?,?,?,?)',
                   (status, status, '{}', 30, 250, 'BRL', status, (AFTERNOON - age).isoformat(), (AFTERNOON - ready).isoformat() if ready else None, hold))


@pytest.mark.parametrize('status, age, ready, hold, busy', [
    ('pending_payment', timedelta(minutes=5), None, 0, True), ('pending_payment', timedelta(hours=1), None, 0, False),
    ('pending_payment', timedelta(hours=1), None, 1, True), ('paid', timedelta(days=1), None, 0, True), ('processing', timedelta(hours=1), None, 0, True),
    ('ready', timedelta(hours=2), timedelta(hours=1), 0, True), ('ready', timedelta(hours=4), timedelta(hours=3), 0, False), ('failed', timedelta(hours=1), None, 0, False)])
def test_orders_in_progress_are_noticed(tmp_path, status, age, ready, hold, busy):
    order(tmp_path, status, age, ready, hold)
    opening, reasons = idle.activity(tmp_path, AFTERNOON)
    assert opening == '17:00' and bool(reasons) == busy


def test_recordings_in_progress_are_noticed(tmp_path):
    order(tmp_path, 'expired', timedelta(days=1))
    assert idle.activity(tmp_path, AFTERNOON)[1] == []
    assert idle.activity(tmp_path, AFTERNOON + timedelta(hours=3))[1] == ['horário de gravação da arena']
    publish(tmp_path, {'court01': 'recording'}, AFTERNOON)
    assert idle.activity(tmp_path, AFTERNOON)[1] == ['1 câmera(s) gravando']


def test_an_unreadable_installation_is_not_idle(tmp_path, monkeypatch):
    monkeypatch.setattr('sys.argv', ['x', '--storage', str(tmp_path)])
    assert idle.main() == 4


def test_a_closed_arena_ignores_only_the_opening_hours(tmp_path):
    evening = AFTERNOON + timedelta(hours=4)
    order(tmp_path, 'expired', timedelta(days=1))
    assert idle.activity(tmp_path, evening)[1] == ['horário de gravação da arena']
    assert idle.activity(tmp_path, evening, closed=True) == ('17:00', [])
    # Without a heartbeat, the files themselves show a recording in progress.
    video = tmp_path / 'recordings' / 'court02' / evening.date().isoformat() / 'sessao' / '000001.ts'
    video.parent.mkdir(parents=True)
    video.write_bytes(b'x')
    os.utime(video, (evening.timestamp() - 30,) * 2)
    assert idle.activity(tmp_path, evening, closed=True)[1] == ['1 quadra(s) com vídeo escrito há menos de 2 minutos']
    os.utime(video, (evening.timestamp() - 600,) * 2)
    publish(tmp_path, {'court01': 'recording'}, evening)
    assert idle.activity(tmp_path, evening, closed=True)[1] == ['1 câmera(s) gravando']
    publish(tmp_path, {'court01': 'reconnecting'}, evening)  # no camera installed
    assert idle.activity(tmp_path, evening, closed=True)[1] == []


@pytest.mark.parametrize('status, ready', [('paid', None), ('processing', None), ('ready', timedelta(hours=1))])
def test_a_closed_arena_still_protects_orders(tmp_path, status, ready):
    order(tmp_path, status, timedelta(hours=1), ready)
    assert len(idle.activity(tmp_path, AFTERNOON, closed=True)[1]) == 1
