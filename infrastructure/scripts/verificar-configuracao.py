#!/usr/bin/env python3
"""Is the running API using the homologated profile? Read-only.

Compares infrastructure/systemd/homologada.env with the environment of the live process.
Only the settings of that file and the retired names below are read: every other name,
among them every credential, is never looked up nor printed.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / 'infrastructure' / 'systemd' / 'homologada.env'
# Names that older versions read. Harmless: what they chose is now the only behaviour.
RETIRED = ('ARENA_VAAPI_PREVIEW_QP', 'ARENA_VAAPI_PREVIEW_RATE_CONTROL', 'ARENA_PREVIEW_SINGLE_PASS', 'ARENA_PREVIEW_MULTIPASS',
           'ARENA_PREVIEW_PARALLEL_HITS', 'ARENA_PREVIEW_CANVAS', 'ARENA_PREVIEW_REUSE', 'ARENA_PREVIEW_BACKLOG', 'ARENA_PREVIEW_PAIR',
           'ARENA_PREVIEW_PRIORITY', 'ARENA_MEDIA_PREVIEW_MBPS', 'ARENA_MEDIA_DOWNLOAD_MBPS', 'ARENA_MEDIA_BORROW_R2')
SAFE = re.compile(r'[A-Za-z0-9_./:-]{0,40}')


def profile(text):
    return dict(line.split('=', 1) for line in text.splitlines() if line and not line.startswith('#'))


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


def compare(live, wanted):
    return [(name, live.get(name, 'ausente'), value, 'igual' if live.get(name) == value else 'DIFERENTE') for name, value in wanted.items()]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--unit', default='arena-api')
    parser.add_argument('--storage', type=Path, default=ROOT / 'storage')
    args = parser.parse_args()
    pid = subprocess.run(['systemctl', 'show', '-p', 'MainPID', '--value', args.unit], capture_output=True, text=True).stdout.strip()
    if not pid.isdigit() or pid == '0':
        sys.exit(f'{args.unit} não está em execução; a configuração efetiva só existe com o serviço ativo.')
    try:
        raw = Path(f'/proc/{pid}/environ').read_bytes()
    except PermissionError:
        sys.exit('Sem permissão para ler o processo. Execute com a conta do serviço (arena) ou repita só este comando com sudo.')
    wanted = profile(PROFILE.read_text())
    live = selected(raw, wanted.keys() | set(RETIRED))
    del raw
    rows = [('Configuração', 'Em execução', 'Homologado', 'Situação'), *compare(live, wanted)]
    widths = [max(len(r[i]) for r in rows) for i in range(3)]
    for row in rows:
        print('  '.join(cell.ljust(width) for cell, width in zip(row, widths)) + '  ' + row[3])
    if old := [name for name in RETIRED if name in live]:
        print('\nSem efeito nesta versão, podem sair dos arquivos em /etc: ' + ', '.join(old))
    device = wanted['ARENA_VAAPI_DEVICE']
    print(f'\nDispositivo {device}: ' + ('acessível' if os.access(device, os.R_OK | os.W_OK) else 'SEM ACESSO para esta conta'))
    previews = args.storage / 'previews' / 'api'
    if previews.is_dir():
        used = sum(p.stat().st_size for p in previews.iterdir() if p.is_file())
        print(f'Prévias locais: {used / 2**20:.0f} MiB; livre no disco: {shutil.disk_usage(previews).free / 2**30:.0f} GiB')
    return any(r[3] == 'DIFERENTE' for r in rows[1:])


if __name__ == '__main__':
    sys.exit(main())
