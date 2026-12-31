"""The physical-server benchmark must always bring the arena services back.

Everything the script calls is replaced: no real service, sudo or benchmark.
"""
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import time

import pytest

SCRIPT = Path(__file__).parents[1] / 'infrastructure' / 'scripts' / 'benchmark-comparativo.sh'
UNITS = {'arena-api', 'arena-recorder'}
pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason='o script recusa root')

STUBS = {
    'git': 'exit 0', 'npm': 'exit 0', 'uv': 'exit 0', 'ffprobe': 'exit 0',
    'ffmpeg': 'echo libwebp', 'sleep': 'exec /bin/sleep 0.03',
    'sudo': '[ -e "$STATE/sudo-vencido" ] && { echo "sudo: a password is required" >&2; exit 1; }\n[ "$1" = -v ] || exec "$@"',
    'date': 'case $1 in +*) cat "$STATE/agora" 2>/dev/null || echo "02 00 3";; *) exec /bin/date "$@";; esac',
    'systemctl': '''echo "$*" >>"$STATE/chamadas"
action=$1; shift
for unit in "$@"; do
  case $action in
    is-active) [ -e "$STATE/ativos/$unit" ] && exit 0;;
    stop) rm -f "$STATE/ativos/$unit"; [ -e "$STATE/parada-falha" ] && exit 1;;
    start) [ -e "$STATE/primeira-falha" ] && { rm "$STATE/primeira-falha"; exit 1; }; touch "$STATE/ativos/$unit";;
  esac
done
[ "$action" != is-active ]''',
    # Like systemd: another session, unrelated to the terminal and to the script.
    'systemd-run': '''[ -e "$STATE/sem-vigia" ] && exit 1
[ -e "$STATE/vigia-mudo" ] && exit 0
while [ "${1#--}" != "$1" ]; do shift; done
[ -e "$STATE/prazo-curto" ] && set -- "${@:1:7}" $((EPOCHSECONDS + 2)) "${@:9}"
setsid "$@" >/dev/null 2>&1 </dev/null 9>&- &''',
}


@pytest.fixture
def arena(tmp_path):
    root, state, stubs = tmp_path / 'clone', tmp_path / 'estado', tmp_path / 'bin'
    for folder in (root / 'infrastructure' / 'scripts', root / 'frontend' / 'node_modules', root / '.venv' / 'bin', state / 'ativos', stubs):
        folder.mkdir(parents=True)
    shutil.copy(SCRIPT, root / 'infrastructure' / 'scripts')
    for unit in UNITS:
        (state / 'ativos' / unit).touch()
    python = root / '.venv' / 'bin' / 'python'
    python.write_text('#!/bin/bash\ncase $1 in infrastructure/*) ;; *) exit 0;; esac\necho "$*" >>"$STATE/comandos"\ntouch "$STATE/etapa"\n'
                      'echo $$ >"$STATE/pid"\n[ -e "$STATE/etapa-surda" ] && trap "" TERM INT HUP\n[ -e "$STATE/etapa-falha" ] && exit 1\n[ -e "$STATE/etapa-longa" ] && exec /bin/sleep 30\nexit 0\n')
    python.chmod(0o755)
    for name, text in STUBS.items():
        (stubs / name).write_text('#!/bin/bash\n' + text + '\n')
        (stubs / name).chmod(0o755)
    env = os.environ | {'PATH': f'{stubs}:{os.environ["PATH"]}', 'STATE': str(state)}
    listener = socket.socket()
    try:
        listener.bind(('127.0.0.1', 8554))
        listener.listen()
    except OSError:
        pass  # a MediaMTX is already there
    processes = []

    def start(*flags, mode=('--rapido',)):
        for flag in flags:
            (state / flag).touch()
        process = subprocess.Popen(['bash', str(root / 'infrastructure' / 'scripts' / SCRIPT.name), *mode, '--cpu', '--allow-interrupt'],
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        processes.append(process)
        return process
    yield state, start
    for process in processes:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    listener.close()


def active(state):
    return {p.name for p in (state / 'ativos').iterdir()}


def until(condition, seconds=10):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(.02)
    return condition()


@pytest.mark.parametrize('flags, code', [((), 0), (('etapa-falha',), 1), (('parada-falha',), 1), (('primeira-falha',), 0)])
def test_services_return_after_success_or_error(arena, flags, code):
    state, start = arena
    process = start(*flags)
    output = process.communicate(timeout=60)[0]
    assert process.returncode == code, output
    assert active(state) == UNITS, output
    assert 'stop arena-api arena-recorder' in (state / 'chamadas').read_text()
    assert 'ATENÇÃO' not in output and 'Relatório para enviar' in output


@pytest.mark.parametrize('name', ['SIGINT', 'SIGTERM', 'SIGHUP', 'SIGKILL'])
@pytest.mark.parametrize('expired', [False, True])
def test_services_return_after_an_interruption_even_without_sudo(arena, name, expired):
    state, start = arena
    process = start('etapa-longa')
    assert until((state / 'etapa').exists) and active(state) == set()
    if expired:
        (state / 'sudo-vencido').touch()
    if name == 'SIGKILL':
        os.kill(process.pid, signal.SIGKILL)  # the script alone: nothing of it can react
    else:
        os.killpg(process.pid, getattr(signal, name))
    assert until(lambda: active(state) == UNITS)


@pytest.mark.parametrize('deaf', [False, True])
def test_the_deadline_ends_the_benchmark_and_returns_the_services(arena, deaf):
    state, start = arena
    process = start('prazo-curto', 'etapa-longa', *(['etapa-surda'] if deaf else []))
    assert until((state / 'etapa').exists) and active(state) == set()
    output = process.communicate(timeout=30)[0]
    assert process.returncode == 143, output
    assert active(state) == UNITS and 'Relatório para enviar' in output


@pytest.mark.parametrize('moment, reason', [('17 30 3', 'faltam menos de 30'), ('13 45 6', 'faltam menos de 30'), ('00 05 2', 'aguarde 00:15')])
def test_nothing_is_stopped_close_to_or_during_opening_hours(arena, moment, reason):
    state, start = arena
    (state / 'agora').write_text(moment + '\n')
    process = start()
    output = process.communicate(timeout=30)[0]
    assert process.returncode == 1 and reason in output, output
    assert active(state) == UNITS and 'stop' not in (state / 'chamadas').read_text()


@pytest.mark.parametrize('flag', ['sem-vigia', 'vigia-mudo', 'sudo-vencido'])
def test_nothing_is_stopped_without_the_guarantee(arena, flag):
    state, start = arena
    process = start(flag)
    output = process.communicate(timeout=30)[0]
    assert process.returncode == 1 and 'nada foi parado' in output
    assert active(state) == UNITS and 'stop' not in (state / 'chamadas').read_text()


@pytest.mark.parametrize('name', ['SIGINT', 'SIGTERM', 'SIGHUP'])
def test_a_stage_that_ignores_signals_does_not_hold_the_services(arena, name):
    state, start = arena
    process = start('etapa-longa', 'etapa-surda')
    assert until((state / 'pid').exists) and until(lambda: active(state) == set())
    time.sleep(.3)
    process.send_signal(getattr(signal, name))  # the script alone, not its children
    output = process.communicate(timeout=20)[0]
    assert process.returncode == 128 + getattr(signal, name), output
    assert active(state) == UNITS and 'Relatório para enviar' in output
    assert not Path(f'/proc/{(state / "pid").read_text().strip()}').exists()


def test_the_guardian_survives_systemd_expansion():
    guardian = SCRIPT.read_text().split("guardian='", 1)[1].split("done'", 1)[0]
    assert not any(token in guardian for token in ('${', '$$', '%', "'"))


@pytest.mark.parametrize('step, expected', [
    ('a', ['alcas.py', 'homologar.py', 'medir-aceleracao.py', 'comparativo.py']),
    ('b', ['cf07a7f', '--scenario equivalente']),
    ('c', ['--users 4 8 16', 'idades.py'])])
def test_each_step_runs_only_its_own_measurements(arena, step, expected):
    state, start = arena
    process = start(mode=('--etapa', step))
    output = process.communicate(timeout=60)[0]
    assert process.returncode == 0, output
    commands = (state / 'comandos').read_text().splitlines()
    assert len(commands) == {'a': 4, 'b': 2, 'c': 2}[step]
    assert all(any(text in command for command in commands) for text in expected), commands
    assert active(state) == UNITS


@pytest.mark.parametrize('mode', [('--etapa', 'd'), ('--etapa',), ('--etapa', 'a', '--rapido')])
def test_an_unknown_step_stops_nothing(arena, mode):
    state, start = arena
    process = start(mode=mode)
    assert process.communicate(timeout=30)[0].startswith('Uso:') and process.returncode == 2
    assert active(state) == UNITS
