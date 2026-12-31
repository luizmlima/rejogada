#!/usr/bin/env python3
"""Is the arena idle? Read-only; prints today's opening time, or why it is busy.

Exit 0: idle. Exit 3: recording or orders in progress. Anything unreadable also
fails, because it cannot prove that stopping the services harms nobody. Only counts
are shown: no identifier, address or payment data is selected from the database.

--arena-fechada: the operator states that the arena does not open today. Only the usual
opening hours stop counting; recordings and orders in progress are refused as always.
"""
import argparse
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
import sqlite3
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.orders import download_deadline, effective_status
from recorder.health import read_health
from recorder.settings import load_settings


WRITING_SECONDS = 120  # a file closes every minute


def being_written(storage, now):
    """Courts with a video written a moment ago, whatever the recorder reports."""
    days = {(now - timedelta(days=n)).date().isoformat() for n in (0, 1)}
    return {path.parts[-4] for day in days for path in (storage / 'recordings').glob(f'*/{day}/*/*.ts')
            if 0 <= now.timestamp() - path.stat().st_mtime < WRITING_SECONDS}


def activity(storage, now, closed=False):
    """(opening of today, reasons not to stop)."""
    settings = load_settings(storage)
    reasons = []
    recording = sum(state == 'recording' for state in read_health(storage, now).values())
    if recording:
        reasons.append(f'{recording} câmera(s) gravando')
    elif writing := being_written(storage, now):
        reasons.append(f'{len(writing)} quadra(s) com vídeo escrito há menos de 2 minutos')
    elif settings.includes(now) and not closed:
        reasons.append('horário de gravação da arena')
    with closing(sqlite3.connect((storage / 'database' / 'orders.sqlite3').as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        rows = db.execute("SELECT status, ready_at, created_at, payment_hold FROM orders WHERE status IN ('pending_payment','paid','processing','ready')").fetchall()
    found = {'pending_payment': 0, 'paid': 0, 'processing': 0, 'ready': 0}
    for status, ready_at, created_at, hold in rows:
        status = effective_status(status, ready_at, created_at, now, bool(hold))
        if status == 'ready' and (deadline := download_deadline(ready_at)) is not None and now >= deadline:
            continue
        if status in found:
            found[status] += 1
    names = {'pending_payment': 'aguardando pagamento', 'paid': 'pago(s) na fila', 'processing': 'em processamento', 'ready': 'com download ainda no prazo de 2 horas'}
    reasons += [f'{found[k]} pedido(s) {name}' for k, name in names.items() if found[k]]
    return settings.start_for(now.astimezone(ZoneInfo('America/Fortaleza')).date()), reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--storage', type=Path, required=True)
    parser.add_argument('--arena-fechada', action='store_true')
    args = parser.parse_args()
    try:
        opening, reasons = activity(args.storage.resolve(strict=True), datetime.now(UTC), args.arena_fechada)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print(f'Não foi possível confirmar que a arena está sem uso ({type(error).__name__}). Execute com a conta do serviço (arena).', file=sys.stderr)
        return 4
    if reasons:
        print('Em andamento: ' + '; '.join(reasons) + '.', file=sys.stderr)
        return 3
    print(opening)
    return 0


if __name__ == '__main__':
    sys.exit(main())
