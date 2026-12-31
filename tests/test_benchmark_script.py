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
    python.write_text('#!/bin/bash\ncase $1 in *ocioso.py) echo ocioso >>"$STATE/chamadas"; [ -e "$STATE/ocupada" ] && exit 3; [ -e "$STATE/horario" ] && [[ $* != *--arena-fechada* ]] && exit 3; [ -e "$STATE/pedido-chega" ] && [ ! -e "$STATE/ativos/arena-api" ] && exit 3; echo 17:00; exit 0;; *navegador.py) echo "$*" >>"$STATE/comandos"; [ ! -e "$STATE/sem-notebook" ]; exit;; *relatorio-*) echo "$*" >>"$STATE/comandos"; exit 0;; infrastructure/*) ;; *) exit 0;; esac\necho "$*" >>"$STATE/comandos"\ntouch "$STATE/etapa"\n'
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
    ('c', ['--users 4 8 16', 'idades.py']),
    ('capacidade', ['medir-capacidade.py']), ('preparo', ['medir-preparo.py']), ('extremo', ['anterior=97d7723 --version filas=e6ea42f --version conjunto=0296e77,']),
    ('comercial', ['--buyers 1 --export-pause 110', 'concorrencia=0296e77,ARENA_PREVIEW_PRIORITY=1,ARENA_PREVIEW_LANES=2 ']), ('pronto', ['--cache preparado'])])
def test_each_step_runs_only_its_own_measurements(arena, step, expected):
    state, start = arena
    process = start(mode=('--etapa', step))
    output = process.communicate(timeout=60)[0]
    assert process.returncode == 0, output
    commands = (state / 'comandos').read_text().splitlines()
    assert len(commands) == {'a': 4, 'b': 2, 'c': 2}.get(step, 1)
    assert all(any(text in command for command in commands) for text in expected), commands
    assert active(state) == UNITS


@pytest.mark.parametrize('mode', [('--etapa', 'd'), ('--etapa',), ('--etapa', 'a', '--rapido'),
                                  ('--etapa', 'a', '--navegador', 'ws://127.0.0.1:3333'), ('--etapa', 'extremo', '--navegador', 'ws://192.168.0.9:3333')])
def test_an_unknown_step_stops_nothing(arena, mode):
    state, start = arena
    process = start(mode=mode)
    assert process.communicate(timeout=30)[0].startswith('Uso:') and process.returncode == 2
    assert active(state) == UNITS


TODAY = ('--manutencao-excepcional', '2026-12-31')


def test_the_improvements_run_in_order_also_in_an_exceptional_maintenance(arena):
    state, start = arena
    (state / 'agora').write_text('14 45 4 2026-12-31\n')
    refused = start(mode=('--otimizacoes', *TODAY, '--devolver-ate', '16:15'))
    assert 'pelo menos 100 minutos' in refused.communicate(timeout=60)[0] and refused.returncode == 1
    assert active(state) == UNITS and not (state / 'etapa').exists()
    process = start(mode=('--otimizacoes', *TODAY, '--devolver-ate', '16:45'))
    output = process.communicate(timeout=60)[0]
    assert process.returncode == 0, output
    commands = (state / 'comandos').read_text().splitlines()
    names = ('medir-capacidade', 'medir-preparo', 'pause 110', 'conjunto')
    assert [n for c in commands for n in [next((n for n in names if n in c), None)] if n] == ['medir-capacidade', 'medir-preparo', 'pause 110', 'conjunto', 'conjunto']
    assert active(state) == UNITS


def exceptional(arena, moment, *mode, flags=()):
    state, start = arena
    (state / 'agora').write_text(moment + ' 4 2026-12-31\n')
    process = start(*flags, mode=('--condensado', *mode))
    return state, process, process.communicate(timeout=60)[0]


def test_the_exceptional_maintenance_runs_in_the_afternoon_and_returns_the_services(arena):
    state, process, output = exceptional(arena, '14 45', *TODAY, '--devolver-ate', '16:45')
    assert process.returncode == 0, output
    commands = (state / 'comandos').read_text().splitlines()
    assert [text for text in ('cf07a7f', '--scenario equivalente', '--users 8 16 --skip 8:quente', 'relatorio-condensado.py') if not any(text in c for c in commands)] == []
    assert active(state) == UNITS and 'somente para esta execução' in output


def test_it_may_only_cross_the_opening_when_the_arena_is_closed(arena):
    state, process, output = exceptional(arena, '15 30', *TODAY, '--devolver-ate', '19:00', '--arena-fechada')
    assert process.returncode == 0 and 'Nada será gravado entre 17:00' in output, output
    assert active(state) == UNITS


@pytest.mark.parametrize('moment, mode, flags, reason', [
    ('14 45', (*TODAY, '--devolver-ate', '16:46'), (), 'use no máximo 16:45'),
    ('14 45', ('--manutencao-excepcional', '2026-12-30', '--devolver-ate', '16:45'), (), 'hoje é 2026-12-31'),
    ('14 45', (*TODAY, '--devolver-ate', '16:45'), ('ocupada',), 'em uso'),
    ('15 40', (*TODAY, '--devolver-ate', '16:45'), (), 'pelo menos 75 minutos'),
    ('14 45', (), (), 'faltam menos de 30'),
    ('14 45', TODAY, (), 'Uso:'), ('14 45', ('--arena-fechada',), (), 'Uso:')])
def test_the_exceptional_maintenance_refuses_without_stopping_anything(arena, moment, mode, flags, reason):
    state, process, output = exceptional(arena, moment, *mode, flags=flags)
    assert process.returncode in (1, 2) and reason in output, output
    calls = state / 'chamadas'
    assert active(state) == UNITS and (not calls.exists() or 'stop' not in calls.read_text())


BATTERY = ('--bateria', '--navegador', 'ws://127.0.0.1:8554/', *TODAY, '--arena-fechada')


def battery(arena, moment, limit, *more, flags=('horario',), mode=BATTERY):
    state, start = arena
    (state / 'agora').write_text(moment + ' 4 2026-12-31\n')
    process = start(*flags, mode=(*mode, '--devolver-ate', limit, *more))
    return state, process, process.communicate(timeout=60)[0]


def test_a_closed_arena_runs_the_battery_during_its_usual_hours(arena):
    state, process, output = battery(arena, '20 45', '23:45')
    assert process.returncode == 0 and 'Nada será gravado entre 17:00' in output, output
    commands = (state / 'comandos').read_text().splitlines()
    assert 'verificar-navegador.py' in commands[0] and 'relatorio-bateria.py' in commands[-1]
    loads = [c for c in commands if '--orders ' in c]
    assert [sum(text in c for c in loads) for text in ('--users 16 --cache frio --rounds 1 --orders 3', '--cache preparado', '--cache parcial', '--orders 40', '--users 8')] == [3, 2, 2, 2, 2]
    assert all('anterior=97d7723' in c and 'final=0296e77' in c and '--browser ws://127.0.0.1:8554/' in c for c in loads)
    assert [sum(n in c for c in commands) for n in ('medir-capacidade', 'medir-preparo', 'medir-banda', '--overload')] == [1] * 4
    assert active(state) == UNITS


def test_the_battery_only_starts_what_fits(arena):
    # In 15 minutes: the shorter loads and stages, never the longest one.
    state, process, output = battery(arena, '20 45', '23:45', '--duracao', '15')
    assert process.returncode == 0 and 'NÃO COUBE' in output, output
    assert '--orders 40' not in (state / 'comandos').read_text() and 'medir-capacidade' in (state / 'comandos').read_text()


@pytest.mark.parametrize('moment, limit, mode, flags, reason', [
    ('20 45', '23:45', [m for m in BATTERY if m != '--arena-fechada'], ('horario',), 'em uso'),  # not declared closed
    ('20 45', '23:45', BATTERY, ('horario', 'ocupada'), 'em uso'),  # recording or order in progress
    ('20 45', '23:51', BATTERY, ('horario',), 'use no máximo 23:50'),
    ('22 00', '23:45', BATTERY, ('horario',), 'pelo menos 120 minutos'),
    ('20 45', '23:45', BATTERY, ('horario', 'sem-notebook'), 'navegador remoto não serve')])
def test_the_battery_refuses_without_stopping_anything(arena, moment, limit, mode, flags, reason):
    state, process, output = battery(arena, moment, limit, flags=flags, mode=mode)
    assert process.returncode == 1 and reason in output, output
    calls = state / 'chamadas'
    assert active(state) == UNITS and 'stop' not in calls.read_text()


def test_the_battery_keeps_partial_results_at_the_deadline(arena):
    state, process, output = battery(arena, '20 45', '23:45', flags=('horario', 'prazo-curto', 'etapa-longa'))
    assert process.returncode == 143 and 'Relatório para enviar' in output, output
    assert 'relatorio-bateria.py' in (state / 'comandos').read_text() and active(state) == UNITS


def test_an_order_that_arrives_while_stopping_brings_the_services_back(arena):
    state, process, output = exceptional(arena, '14 45', *TODAY, '--devolver-ate', '16:45', flags=('pedido-chega',))
    assert process.returncode == 1 and 'um pedido chegou' in output, output
    assert active(state) == UNITS and '--users' not in (state / 'comandos').read_text()


def test_sudo_is_never_used_after_the_first_measurement(arena):
    state, start = arena
    (state / 'agora').write_text('14 45 4 2026-12-31\n')
    process = start('etapa-longa', mode=('--condensado', *TODAY, '--devolver-ate', '16:45'))
    assert until((state / 'etapa').exists)
    (state / 'sudo-vencido').touch()
    (state / 'etapa-longa').unlink()
    os.kill(int((state / 'pid').read_text()), signal.SIGKILL)
    output = process.communicate(timeout=60)[0]
    assert 'password is required' not in output and len((state / 'comandos').read_text().splitlines()) == 4, output
    assert active(state) == UNITS
