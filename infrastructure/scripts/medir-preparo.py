#!/usr/bin/env python3
"""The preparation of the 48 h on the real service, with four synthetic cameras recording.

For each version: how many blocks per minute it prepares when idle, how long a visitor
and a purchase wait when they arrive in the middle of it, and what the machine spends.
About 5 minutes per version. Temporary storage; no R2, no real payment.
"""
import argparse
import json
from datetime import timedelta
from pathlib import Path
import sys
import tempfile
import threading
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'infrastructure' / 'playwright')]
import comparativo as bench  # noqa: E402  clears inherited production configuration first

BASE = {'ARENA_PREVIEW_BACKLOG': '1', 'ARENA_PREVIEW_PRIORITY': '1'}
VERSIONS = (('um-bloco', BASE), ('par', BASE | {'ARENA_PREVIEW_PAIR': '1'}))


def ask(url, seeded, court, second):
    """A visitor asks for a block nobody prepared: the oldest ones are the last to be."""
    body = {k: (seeded + timedelta(seconds=second + n)).isoformat() for k, n in (('start', 0), ('end', 30))}
    begun = time.monotonic()
    with urlopen(Request(f'{url}/api/courts/{court}/preview', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json', 'CF-Connecting-IP': '10.7.0.1'}), timeout=120) as response:
        hit = json.load(response).get('cache_hit')
    return time.monotonic() - begun, hit


def measure(version, storage, seeded, clip, args, log):
    with bench.services(version, storage, clip, args, log) as service:
        previews = storage / 'previews' / 'api'
        count = lambda: len(list(previews.glob('*.mp4')))
        sampler, before, begun = bench.Sampler(service, storage), count(), time.monotonic()
        ticks = lambda: bench.base_bench.tree_ticks(bench.base_bench.process_snapshot(), [service['api'].pid]) / bench.base_bench.HZ
        cpu = ticks()
        sampler.start()
        time.sleep(args.idle)
        blocks, seconds, cpu = count() - before, time.monotonic() - begun, ticks() - cpu
        sampler.stop.set()
        sampler.join()
        # One at a time, each one in the middle of the preparation of something else.
        waits = []
        for n, court in enumerate(bench.COURTS[:args.visitors]):
            if n:
                time.sleep(args.quiet)  # the preparation begins again after 30 s without visitors
            waits.append(ask(service['url'], seeded, court, 30 * n))
        time.sleep(args.quiet)
        stop, orders, errors = threading.Event(), [], []
        buyer = bench.purchases(service['url'], 1, stop, orders, errors, 1)
        limit = time.monotonic() + 120
        while not orders and not errors and time.monotonic() < limit:
            time.sleep(.2)
        stop.set()
        buyer[0].join(60)
    host = sampler.summary()
    mean = lambda key: (host.get(key) or {}).get('media')
    return {'versao': version['label'], 'opcoes': version['settings'], 'blocos': blocks, 'segundos': round(seconds, 1), 'blocos_por_minuto': round(60 * blocks / seconds, 1),
            'cpu_s_por_bloco': round(cpu / blocks, 1) if blocks else None, 'visitante_s': [round(s, 2) for s, _ in waits], 'visitante_ja_pronto': [h for _, h in waits],
            'compra_s': round(orders[0], 1) if orders else None, 'erros': errors, 'host': host, 'cpu_pct': mean('cpu_pct'), 'temperatura_max_c': (host.get('temperatura_c') or {}).get('max'),
            'cameras_min': (host.get('cameras_gravando') or {}).get('min')}


def markdown(rows, encoder, recording):
    show = lambda v, digits=1: '—' if v is None else f'{v:.{digits}f}'.replace('.', ',')
    lines = ['# Preparo das 48 h em ociosidade', '', f'Encoder {encoder}. {"Quatro câmeras sintéticas gravando" if recording else "Sem gravação ao mesmo tempo"}, sem outros visitantes. Quatro quadras fecham 8 blocos por minuto.', '',
             '| Medida | ' + ' | '.join(r['versao'] for r in rows) + ' |', '|---|' + '---:|' * len(rows)]
    for name, value in (('Blocos prontos por minuto', lambda r: show(r['blocos_por_minuto'])), ('CPU da API e FFmpeg por bloco (s)', lambda r: show(r['cpu_s_por_bloco'])),
                        ('CPU da máquina, média (%)', lambda r: show(r['cpu_pct'], 0)), ('Temperatura máxima (°C)', lambda r: show(r['temperatura_max_c'], 0)),
                        ('Visitante no meio do preparo: bloco pronto em (s)', lambda r: ' / '.join(show(s) for s in r['visitante_s'])),
                        ('Compra no meio do preparo: paga → pronta (s)', lambda r: show(r['compra_s'])), ('Mínimo de câmeras gravando', lambda r: show(r['cameras_min'], 0)),
                        ('Erros', lambda r: str(len(r['erros'])))):
        lines.append(f'| {name} | ' + ' | '.join(value(r) for r in rows) + ' |')
    return '\n'.join([*lines, ''])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--encoder', choices=['vaapi', 'vaapi-strict', 'cpu'], default='vaapi')
    parser.add_argument('--version', default='HEAD', help='commit medido; "." é a pasta atual')
    parser.add_argument('--idle', type=int, default=120, help='segundos de preparo sem ninguém')
    parser.add_argument('--quiet', type=int, default=40, help='pausa antes de cada chegada; o preparo recomeça após 30 s')
    parser.add_argument('--visitors', type=int, choices=range(1, 5), default=2)
    parser.add_argument('--no-recording', dest='recording', action='store_false')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    # The other options of comparativo.py that its services read.
    args.r2_test, args.fast_delivery_mbps, args.bitrate_mbps, args.size = False, None, 4, '1920x1080'
    args.report.mkdir(parents=True)
    rows = []
    with tempfile.TemporaryDirectory(prefix='rejogada-preparo-') as folder:
        work = Path(folder)
        clip, minute = bench.source_media(work, args)
        built = bench.export('codigo', args.version, {}, work)
        for label, settings in VERSIONS:
            log, storage = args.report.resolve() / 'logs' / label, work / f'dados-{label}'
            log.mkdir(parents=True)
            storage.mkdir()
            rows.append(measure(built | {'label': label, 'settings': settings}, storage, bench.seed(storage, minute), clip, args, log))
            print(json.dumps({k: v for k, v in rows[-1].items() if k != 'host'}, ensure_ascii=False), flush=True)
    text = markdown(rows, args.encoder, args.recording)
    (args.report / 'resultado.json').write_text(json.dumps({'commit': built['commit'], 'versoes': rows}, ensure_ascii=False, indent=1))
    (args.report / 'relatorio.md').write_text(text)
    print(text)
    return any(r['erros'] or not r['blocos'] for r in rows)


if __name__ == '__main__':
    sys.exit(main())
