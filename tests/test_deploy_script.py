"""The update script: everything that can fail fails before the stop, or is undone after it.

Real git repositories, database and application; the services, sudo, npm and HTTP are replaced.
"""
from datetime import datetime, timedelta
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

import pytest

from backend.orders import OrderStore
from recorder.health import publish
from recorder.settings import Settings, save_settings, settings_path
from recorder.storage_lock import StorageBusy, storage_lock

ROOT = Path(__file__).parents[1]
UNITS = {'arena-api.service', 'arena-admin.service', 'arena-recorder.service', 'arena-maintenance.service'}
ETC = 'systemd/system'
STUBS = {
    'id': 'echo arena', 'pgrep': 'exit 1', 'sleep': 'exec /bin/sleep 0.01',
    'npm': '[ -e "$STATE/build-falha" ] && exit 1\nmkdir -p dist/assets; echo "<html>nova</html>" >dist/index.html',
    'sudo': '''[ "$1" = -v ] || [ "$2" = -v ] && exit 0
[ "$1" = systemd-analyze ] && exit 0
args=(); for a in "$@"; do case $a in /etc/*) a=$STATE/etc/${a#/etc/};; esac; args+=("$a"); done
exec "${args[@]}"''',
    'systemctl': '''echo "$*" >>"$STATE/chamadas"
action=$1; shift
[ "$1" = --quiet ] && shift
case $action in
  stop) for pid in $(cat "$STATE/gravador" 2>/dev/null); do  # like systemd: returns once the process is gone
          kill -TERM $pid; while grep -q "^State:.[^Z]" /proc/$pid/status 2>/dev/null; do /bin/sleep .05; done; done
        rm -f "$STATE"/ativos/*; [ -e "$STATE/parada-falha" ] && { rm "$STATE/parada-falha"; exit 1; }
        [ -e "$STATE/interrompe" ] && { rm "$STATE/interrompe"; kill -TERM $(cat "$STATE/pid"); };;
  start) for u in api admin recorder maintenance; do touch "$STATE/ativos/arena-$u.service"; done
         [ -e "$STATE/gravador-cai" ] && grep -q nova "$PROD/frontend/dist/index.html" && rm "$STATE/ativos/arena-recorder.service";;
  is-active) [ -e "$STATE/ativos/$1" ]; exit;;
esac
exit 0''',
    'curl': '''[ -e "$STATE/ativos/arena-api.service" ] || exit 7
[ -e "$STATE/api-muda" ] && grep -q nova "$PROD/frontend/dist/index.html" && exit 7
exit 0''',
}


def git(folder, *args):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', '-C', str(folder), *args],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def arena(tmp_path):
    clone, prod, state, stubs = (tmp_path / n for n in ('clone', 'producao', 'estado', 'bin'))
    for folder in (clone / 'frontend', state / 'ativos', state / 'etc' / ETC / 'arena-api.service.d', state / 'etc' / 'arena-replay', stubs):
        folder.mkdir(parents=True)
    for name in ('backend', 'recorder', 'video_worker', 'infrastructure/scripts', 'infrastructure/systemd', 'infrastructure/benchmarks'):
        shutil.copytree(ROOT / name, clone / name, ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy(ROOT / 'uv.lock', clone)
    (clone / '.gitignore').write_text('.venv\nstorage\n__pycache__\nfrontend/dist\n')
    (clone / 'frontend' / 'package.json').write_text('{}')
    installer = clone / 'infrastructure' / 'scripts' / 'install-pilot-services.sh'
    installer.write_text(installer.read_text().replace('/home/arena/Documents/arena-replay', str(prod)))
    git(clone, 'init', '-q'); git(clone, 'add', '-A'); git(clone, 'commit', '-qm', 'anterior')
    subprocess.run(['git', 'clone', '-q', str(clone), str(prod)], check=True)
    (clone / 'NOVIDADE').write_text('nova'); git(clone, 'add', '-A'); git(clone, 'commit', '-qm', 'nova')
    for folder in (clone, prod):
        (folder / '.venv' / 'bin').mkdir(parents=True)
        python = folder / '.venv' / 'bin' / 'python'
        python.write_text(f'#!/bin/bash\ncase "$*" in *verificar-configuracao.py) exit 0;; *recorder.backup*) ls "$STATE/ativos" >"$STATE/ativos-na-copia"; [ -e "$STATE/copia-falha" ] && exit 1;; esac\nexec {sys.executable} "$@"\n')
        python.chmod(0o755)
    (prod / 'frontend' / 'dist' / 'assets').mkdir(parents=True)
    (prod / 'frontend' / 'dist' / 'index.html').write_text('<html>antiga</html>')
    store = OrderStore(prod / 'storage' / 'database' / 'orders.sqlite3')
    with store.connection() as db:
        db.execute("INSERT INTO orders(id,token_hash,selection,duration_seconds,price_cents,currency,status,created_at) VALUES ('a','b','{}',30,250,'BRL','expired','2026-01-01T00:00:00+00:00')")
    save_settings(prod / 'storage', Settings())
    units = state / 'etc' / ETC
    for unit in UNITS | {'arena-replay.target'}:
        (units / unit).write_text('unidade antiga')
    (units / 'arena-api.service.d' / '40-video-optimization.conf').write_text('antigo')
    (units / 'arena-api.service.d' / '90-mercadopago.conf').write_text('credenciais')
    (state / 'etc' / 'arena-replay' / 'pilot.env').write_text('SEGREDO=1')
    for unit in UNITS:
        (state / 'ativos' / unit).touch()
    for name, text in STUBS.items():
        (stubs / name).write_text('#!/bin/bash\n' + text + '\n'); (stubs / name).chmod(0o755)
    env = os.environ | {'PATH': f'{stubs}:{os.environ["PATH"]}', 'STATE': str(state), 'PROD': str(prod), 'HOME': str(tmp_path),
                        'REJOGADA_PRODUCAO': str(prod), 'REJOGADA_REGISTRO': str(tmp_path / 'registro'), 'REJOGADA_TENTATIVAS': '3', 'REJOGADA_ESTABILIDADE': '0'}

    class Arena:
        before, after = git(prod, 'rev-parse', 'HEAD'), git(clone, 'rev-parse', 'HEAD')

        def run(self, *options, flags=(), closed=True):
            for flag in flags:
                (state / flag).touch()
            process = subprocess.Popen(['bash', str(clone / 'infrastructure' / 'scripts' / 'atualizar.sh'), *(['--arena-fechada'] if closed else []), *options], env=env,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
            (state / 'pid').write_text(str(process.pid))
            try:
                return process.communicate(timeout=60)[0], process.returncode
            finally:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

        def version(self):
            return git(prod, 'rev-parse', 'HEAD'), 'nova' in (prod / 'frontend' / 'dist' / 'index.html').read_text()

        def active(self):
            return {p.name for p in (state / 'ativos').iterdir()}

        def stopped(self):
            calls = state / 'chamadas'
            return calls.exists() and 'stop' in calls.read_text()

        def orders(self):
            with store.connection() as db:
                return db.execute('SELECT COUNT(*) FROM orders').fetchone()[0]
    Arena.clone, Arena.prod, Arena.state, Arena.units, Arena.store = clone, prod, state, units, store
    return Arena()


def old(arena):
    assert arena.version() == (arena.before, False) and arena.active() == UNITS and arena.orders() >= 1
    assert all((arena.units / unit).read_text() == 'unidade antiga' for unit in UNITS)
    assert (arena.units / 'arena-api.service.d' / '40-video-optimization.conf').exists()


def test_update_then_back(arena):
    out, code = arena.run()
    assert code == 0 and 'ATUALIZADO' in out, out
    assert arena.version() == (arena.after, True) and arena.active() == UNITS
    assert 'homologada.env' in (arena.units / 'arena-api.service').read_text()
    # An old value read after the versioned profile would win: the two old drop-ins leave.
    assert {p.name for p in (arena.units / 'arena-api.service.d').iterdir()} == {'90-mercadopago.conf'}
    assert list((arena.prod / 'storage').glob('backups/*/manifest.json')) or list((arena.prod / 'storage').rglob('manifest.json'))
    assert 'SEGREDO' not in out
    with arena.store.connection() as db:  # sold after the update
        db.execute("INSERT INTO orders(id,token_hash,selection,duration_seconds,price_cents,currency,status,created_at) VALUES ('c','d','{}',30,250,'BRL','expired','2026-01-01T00:00:00+00:00')")
    out, code = arena.run('--reverter')
    assert code == 0, out
    old(arena)
    assert arena.orders() == 2


@pytest.mark.parametrize('flag', ['api-muda', 'gravador-cai', 'parada-falha', 'interrompe'])
def test_any_failure_after_the_stop_brings_the_old_version_back(arena, flag):
    out, code = arena.run(flags=[flag])
    assert code == 1 and 'REVERTIDO' in out, out
    old(arena)


def snapshots(arena):
    return list((arena.prod / 'storage' / 'backups').glob('manual-*/manifest.json'))


@pytest.fixture
def recorder(arena):
    """The real recorder, without cameras, inside the opening hours: it holds the storage all day."""
    now, storage = datetime.now(ZoneInfo('America/Fortaleza')), arena.prod / 'storage'
    save_settings(storage, Settings(*((now + timedelta(hours=h)).strftime('%H:%M') for h in (-2, 2, 3))))
    process = subprocess.Popen([sys.executable, '-m', 'recorder.continuous', '--scheduled', '--rtsp-base', 'rtsp://127.0.0.1:9',
                                '--root', str(storage / 'recordings')], cwd=arena.clone, start_new_session=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(200):
            try:
                with storage_lock(storage, exclusive=True):
                    pass
            except StorageBusy:
                break
            assert process.poll() is None, 'O gravador não iniciou.'
            time.sleep(.05)
        else:
            pytest.fail('O gravador não segurou o armazenamento.')
        (arena.state / 'gravador').write_text(str(process.pid))
        yield process
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def test_the_recorder_holding_the_storage_does_not_block_the_backup(arena, recorder):
    out, code = arena.run('--conferir')
    assert code == 0 and not arena.stopped() and recorder.poll() is None, out
    out, code = arena.run()
    assert code == 0 and 'ATUALIZADO' in out, out
    assert arena.version() == (arena.after, True) and arena.active() == UNITS
    # One verified copy, made with every service stopped: nothing was written after it.
    assert len(snapshots(arena)) == 1 and (arena.state / 'ativos-na-copia').read_text() == ''
    assert recorder.wait(5) == 0  # asked to finish, never killed


def test_without_a_backup_the_version_is_never_changed(arena):
    out, code = arena.run(flags=['copia-falha'])
    assert code == 1 and 'cópia do banco falhou' in out and 'REVERTIDO' in out, out
    old(arena)
    # A failed attempt does not replace the version --reverter goes back to.
    assert not snapshots(arena) and not (arena.prod.parent / 'registro' / 'ultima').is_symlink()


def test_the_storage_is_still_protected_from_whoever_did_not_stop(arena):
    # Something outside the services (an audit, a repair) is using the storage.
    with storage_lock(arena.prod / 'storage'):
        out, code = arena.run()
    assert code == 1 and 'Storage busy' in out and 'REVERTIDO' in out, out
    assert not snapshots(arena)
    old(arena)


def test_nothing_stops_when_a_check_fails(arena):
    out, code = arena.run(flags=['build-falha'])
    assert code == 1 and 'build falhou' in out, out
    (arena.state / 'build-falha').unlink()
    with arena.store.connection() as db:
        db.execute("UPDATE orders SET status='paid'")
    out, code = arena.run()
    assert code == 1 and '1 pedido(s) pago(s) na fila' in out, out
    with arena.store.connection() as db:
        db.execute("UPDATE orders SET status='expired'")
    out, code = arena.run('--conferir')
    assert code == 0 and 'Nada foi alterado' in out, out
    (arena.prod / 'uv.lock').write_text('outra')
    out, code = arena.run()
    assert code == 1 and 'alterações locais' in out, out
    git(arena.prod, 'checkout', 'uv.lock')
    (arena.clone / 'backend' / 'orders.py').write_text('raise SystemExit(1)')
    git(arena.clone, 'commit', '-qam', 'quebrada')
    out, code = arena.run()
    assert code == 1 and 'ensaio' in out, out
    assert not arena.stopped()
    old(arena)


def test_one_update_at_a_time_and_never_from_production(arena):
    arena.run('--conferir')
    lock = subprocess.Popen(['flock', str(arena.prod.parent / 'registro' / '.em-andamento'), '/bin/sleep', '20'], start_new_session=True)
    try:
        time.sleep(.3)
        out, code = arena.run()
        assert code == 1 and 'outra atualização' in out, out
    finally:
        os.killpg(lock.pid, signal.SIGKILL)
        lock.wait()
    assert not arena.stopped()


def test_a_closed_arena_is_declared_for_one_run_and_only_skips_the_opening_hours(arena):
    now, storage = datetime.now(ZoneInfo('America/Fortaleza')), arena.prod / 'storage'
    save_settings(storage, Settings(*((now + timedelta(hours=h)).strftime('%H:%M') for h in (-2, 2, 3))))
    schedule = settings_path(storage).read_bytes()
    for options in (['--conferir'], []):  # refused, and told how
        out, code = arena.run(*options, closed=False)
        assert code == 1 and 'horário de gravação' in out and 'repita o mesmo comando com --arena-fechada' in out, out
    publish(storage, {'court01': 'recording'}, now)  # a real recording is never skipped, nor suggested to be
    for options, closed in ((['--conferir'], True), ([], True), ([], False)):
        out, code = arena.run(*options, closed=closed)
        assert code == 1 and '1 câmera(s) gravando' in out and 'repita' not in out, out
    publish(storage, {'court01': 'reconnecting'}, now)  # no camera installed
    for status, text in (('paid', 'pago(s) na fila'), ('processing', 'em processamento')):
        with arena.store.connection() as db:
            db.execute('UPDATE orders SET status=?', (status,))
        for options, closed in ((['--conferir'], True), ([], True), ([], False)):
            out, code = arena.run(*options, closed=closed)
            assert code == 1 and text in out and 'repita' not in out, out
    with arena.store.connection() as db:
        db.execute("UPDATE orders SET status='expired'")
    out, code = arena.run('--conferir')
    assert code == 0 and 'só nesta execução' in out and 'Nada foi alterado' in out, out
    assert not arena.stopped()
    old(arena)
    out, code = arena.run('--conferir', closed=False)  # nothing was remembered
    assert code == 1, out
    out, code = arena.run()
    assert code == 0 and 'ATUALIZADO' in out, out
    assert arena.version() == (arena.after, True) and settings_path(storage).read_bytes() == schedule
