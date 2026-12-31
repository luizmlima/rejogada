#!/usr/bin/env python3
"""Compares the running API with the profile used by the benchmarks. Read-only.

Reads only the settings listed here from the environment of the live process: the
other names, among them every credential, are never looked up nor printed.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from recorder.benchmark import benchmark_environment

# Name: value the code uses when the setting is absent.
DEFAULTS = {
    'ARENA_VIDEO_ENCODER': 'cpu', 'ARENA_VAAPI_DEVICE': '/dev/dri/renderD128', 'ARENA_VAAPI_QP': '24', 'ARENA_VAAPI_PREVIEW_QP': '26',
    'ARENA_VAAPI_PREVIEW_RATE_CONTROL': 'cqp', 'ARENA_VIDEO_CONCURRENCY': '2', 'ARENA_EXPORT_WORKERS': '1', 'ARENA_SPECULATIVE_EXPORT': '0',
    'ARENA_SPECULATIVE_MAX_RECENT': None, 'ARENA_STREAM_COPY': 'aligned', 'ARENA_PREVIEW_SINGLE_PASS': '1', 'ARENA_PREVIEW_MULTIPASS': '1',
    'ARENA_PREVIEW_BITRATE_KBPS': '500', 'ARENA_PREVIEW_CANVAS': '', 'ARENA_PREVIEW_WARM': '0', 'ARENA_PREVIEW_PARALLEL_HITS': '0',
    'ARENA_PREVIEW_BACKLOG': '0', 'ARENA_PREVIEW_PAIR': '0', 'ARENA_PREVIEW_PRIORITY': '0', 'ARENA_PREVIEW_LANES': '1',
    'ARENA_PREVIEW_REUSE': '1', 'ARENA_USE_SUBSTREAM': '0', 'ARENA_CPU_VIDEO_PRESET': None, 'ARENA_CPU_VIDEO_THREADS': None,
}
# Not part of the benchmark: only the approved value matters.
APPROVED = {'ARENA_PREVIEW_CACHE_MAX_MIB': '18432', 'ARENA_MEDIA_PREVIEW_STREAM_MBPS': '3', 'ARENA_MEDIA_PREVIEW_MBPS': '24',
            'ARENA_MEDIA_DOWNLOAD_STREAM_MBPS': '10', 'ARENA_MEDIA_DOWNLOAD_MBPS': '50'}
SAFE = re.compile(r'[A-Za-z0-9_./:-]{0,40}')


def selected(raw, names):
    """Only the known names, and only values that look like a plain setting."""
    result = {}
    for entry in raw.split(b'\0'):
        name, found, value = entry.partition(b'=')
        name = name.decode(errors='replace')
        if found and name in names:
            text = value.decode(errors='replace')
            result[name] = text if SAFE.fullmatch(text) else '(valor oculto)'
    return result


def compare(live, bench):
    rows = []
    for name, default in DEFAULTS.items():
        real, used = live.get(name, default), bench.get(name, default)
        # Strict stops instead of falling back; the operations are the same.
        same = real == used or name == 'ARENA_VIDEO_ENCODER' and {real, used} == {'vaapi', 'vaapi-strict'}
        shown = lambda source, value: ('padrão' if value is None else value or 'vazio') + ('' if name in source or value is None else ' (padrão)')
        rows.append((name, shown(live, real), shown(bench, used), 'igual' if same else 'DIFERENTE'))
    for name, wanted in APPROVED.items():
        real = live.get(name)
        rows.append((name, real or 'ausente', wanted + ' (aprovado)', 'igual' if real == wanted else 'DIFERENTE'))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--unit', default='arena-api')
    parser.add_argument('--storage', type=Path, default=Path('/home/arena/Documents/arena-replay/storage'))
    args = parser.parse_args()
    pid = subprocess.run(['systemctl', 'show', '-p', 'MainPID', '--value', args.unit], capture_output=True, text=True).stdout.strip()
    if not pid.isdigit() or pid == '0':
        sys.exit(f'{args.unit} não está em execução; a configuração efetiva só existe com o serviço ativo.')
    try:
        raw = Path(f'/proc/{pid}/environ').read_bytes()
    except PermissionError:
        sys.exit('Sem permissão para ler o processo. Execute com a conta do serviço (arena) ou repita só este comando com sudo.')

    class Profile:  # the one used by comparativo.py
        encoder, optimized, dual_stream, r2_test, payment_delay = 'vaapi', True, False, False, 20
    inherited = {k: os.environ.pop(k) for k in tuple(os.environ) if k.startswith('ARENA_')}
    bench = benchmark_environment(Profile, 'rtsp://127.0.0.1:8554/verificacao')
    os.environ.update(inherited)
    live = selected(raw, DEFAULTS.keys() | APPROVED.keys())
    del raw
    rows = [('Configuração', 'Em execução', 'Benchmark', 'Situação'), *compare(live, bench)]
    widths = [max(len(r[i]) for r in rows) for i in range(3)]
    for row in rows:
        print('  '.join(cell.ljust(width) for cell, width in zip(row, widths)) + '  ' + row[3])
    device = live.get('ARENA_VAAPI_DEVICE', DEFAULTS['ARENA_VAAPI_DEVICE'])
    print(f'\nDispositivo {device}: ' + ('acessível' if os.access(device, os.R_OK | os.W_OK) else 'SEM ACESSO para esta conta'))
    previews = args.storage / 'previews' / 'api'
    if previews.is_dir():
        used = sum(p.stat().st_size for p in previews.iterdir() if p.is_file())
        print(f'Prévias locais: {used / 2**20:.0f} MiB; livre no disco: {shutil.disk_usage(previews).free / 2**30:.0f} GiB')
    return any(r[3] == 'DIFERENTE' for r in rows[1:])


if __name__ == '__main__':
    sys.exit(main())
