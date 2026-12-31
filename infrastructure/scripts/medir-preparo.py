#!/usr/bin/env python3
"""The preparation of the 48 h on the real service, with four synthetic cameras recording.

For each version, on the same service: blocks prepared per minute in three windows without
anybody, blocks still missing, visitors and purchases that arrive in the middle of it, and
direct requests of four people at once, alone and with a purchase. Then, without cameras, a
small disk budget and an R2 stand-in show that the preparation respects the limit and sends
nothing. About 15 minutes. Temporary storage; no real R2, no real payment.
"""
import argparse
import json
from datetime import timedelta
from pathlib import Path
import statistics
import sys
import tempfile
import threading
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'infrastructure' / 'playwright')]
import comparativo as bench  # noqa: E402  clears inherited production configuration first

BASE = {'ARENA_PREVIEW_BACKLOG': '1', 'ARENA_PREVIEW_PRIORITY': '1'}
# The direct requests do not use pairs, so the same two services also compare one preview at
# a time with the adaptive second one.
VERSIONS = (('um-bloco, 1 prévia', BASE), ('par, 2 adaptativas', BASE | {'ARENA_PREVIEW_PAIR': '1', 'ARENA_PREVIEW_LANES': '2'}))
LIVE = 8  # blocks closed per minute by four cameras
WHOLE = 4 * 48 * 120


def ask(url, seeded, court, second):
    """A visitor asks for a block nobody prepared: the oldest ones are the last to be."""
    body = {k: (seeded + timedelta(seconds=second + n)).isoformat() for k, n in (('start', 0), ('end', 30))}
    begun = time.monotonic()
    with urlopen(Request(f'{url}/api/courts/{court}/preview', data=json.dumps(body).encode(), headers={'Content-Type': 'application/json', 'CF-Connecting-IP': '10.7.0.1'}), timeout=120) as response:
        hit = json.load(response).get('cache_hit')
    return time.monotonic() - begun, hit


def state(storage):
    """What the service publishes for the private panel, at most every few seconds."""
    try:
        return json.loads((storage / '.media-delivery.json').read_text())
    except (OSError, ValueError):
        return {}


def burst(url, seeded, first, count=8, buyers=0):
    """`count` blocks nobody has, asked by four people, each one waiting for the previous."""
    waits, bought, errors, lock, begun = [], [], [], threading.Lock(), time.monotonic()

    def person(index):
        for n in range(index, count, 4):
            try:
                seconds, hit = ask(url, seeded, bench.COURTS[index], 30 * (first + n // 4))
                with lock:
                    waits.append((seconds, hit))
            except OSError as error:
                errors.append(f'pedido direto: {type(error).__name__}')
    selling = bench.scheduled(url, 1, buyers, bought, errors, False) if buyers else []
    if buyers:
        time.sleep(6)  # the purchase begins first
        begun = time.monotonic()
    people = [threading.Thread(target=person, args=(n,)) for n in range(4)]
    for thread in people:
        thread.start()
    for thread in people:
        thread.join()
    span = time.monotonic() - begun
    for thread in selling:
        thread.join(300)
    return {'blocos_por_minuto': round(60 * len(waits) / span, 1), 'espera_s': [round(s, 2) for s, _ in waits], 'ja_prontos': sum(bool(h) for _, h in waits), 'compra_s': [b['pronto_s'] for b in bought], 'erros': errors}


def measure(version, storage, seeded, clip, args, log):
    result = {'versao': version['label'], 'opcoes': version['settings'], 'erros': []}
    with bench.services(version, storage, clip, args, log) as service:
        url, previews = service['url'], storage / 'previews' / 'api'
        count = lambda: len(list(previews.glob('*.mp4')))
        ticks = lambda: bench.base_bench.tree_ticks(bench.base_bench.process_snapshot(), [service['api'].pid]) / bench.base_bench.HZ
        sampler, windows = bench.Sampler(service, storage), []
        first = state(storage).get('preparation') or {}
        sampler.start()
        for _ in range(3):
            before, begun, cpu = count(), time.monotonic(), ticks()
            time.sleep(args.idle)
            made = count() - before
            windows.append({'blocos': made, 'por_minuto': round(60 * made / (time.monotonic() - begun), 1), 'cpu_s_por_bloco': round((ticks() - cpu) / made, 1) if made else None})
        last = state(storage).get('preparation') or {}
        sampler.stop.set()
        sampler.join()
        host = sampler.summary()
        result |= {'janelas': windows, 'host': host, 'pendentes': [first.get('backlog_left'), last.get('backlog_left')], 'atraso_recentes_s': last.get('last_delay_s'), 'pares': last.get('pairs')}
        args.keep(result)
        # In the middle of the preparation, which begins again 30 s after the last visitor.
        waits = []
        for n in range(args.visitors):
            if n:
                time.sleep(args.quiet)
            waits.append(ask(url, seeded, bench.COURTS[n % 4], 30 * n))
        result |= {'visitante_s': [round(s, 2) for s, _ in waits], 'visitante_ja_pronto': [h for _, h in waits]}
        time.sleep(args.quiet)
        bought = []
        for thread in bench.scheduled(url, 25, args.visitors, bought, result['erros'], False):
            thread.join(400)
        result['compra_s'] = [b['pronto_s'] for b in bought]
        args.keep(result)
        # Far from both ends of the hour, where the preparation has not arrived.
        result['rajadas'] = [burst(url, seeded, 10 + 2 * n) for n in range(args.visitors)]
        result['rajada_com_compra'] = burst(url, seeded, 20, buyers=2)
        time.sleep(6)
        result['segunda_previa'] = state(storage).get('preview_lanes')
        result['erros'] += [e for r in [*result['rajadas'], result['rajada_com_compra']] for e in r.pop('erros')]
    result['servidor'] = {k: v for k, v in bench.log_counts(log / 'api.log', 0).items() if k in ('codificacoes', 'vaapi_fallbacks', 'erros_api')}
    args.keep(result)
    return result


def limits(version, storage, clip, args, log):
    """A small budget and an R2 stand-in: where does the preparation stop? The product keeps
    512 MiB of any budget for what visitors ask, so the preparation may use 12 here."""
    args.recording, budget = False, 12
    with bench.services(version, storage, clip, args, log, {'BENCH_R2': 'conta', 'ARENA_PREVIEW_CACHE_MAX_MIB': str(budget + 512)}):
        previews, sizes = storage / 'previews' / 'api', []
        size = lambda: sum(p.stat().st_size for p in previews.glob('*.mp4')) / 2**20
        limit = time.monotonic() + args.limit_seconds
        while time.monotonic() < limit:
            time.sleep(2)
            sizes.append(size())
    text = (log / 'api.log').read_text()
    return {'limite_mib': budget, 'ocupado_mib': round(max(sizes), 1), 'parou': len(sizes) > 8 and sizes[-1] == sizes[-8] > 0, 'envios_ao_r2': text.count('R2 stand-in upload: previews'), 'respeitado': 0 < max(sizes) <= budget}


def projection(result):
    """How long the whole 48 h would take, at the measured speed. A calculation."""
    speed = statistics.median(w['por_minuto'] for w in result['janelas'])
    # The windows already contain the blocks of the four cameras, prepared first.
    closed, spare = WHOLE / speed / 60 if speed else None, speed - LIVE
    return {'blocos_por_minuto': speed, 'acompanha_quatro_cameras': speed >= LIVE, 'folga_por_minuto': round(spare, 1), 'horas_para_48h_sem_gravacao': closed and round(closed, 1),
            'atraso_recuperado_por_hora_ociosa_com_gravacao': round(60 * spare) if spare > 0 else 0}


def markdown(rows, limit, encoder, recording):
    show = lambda v, digits=1: '—' if v is None else f'{v:.{digits}f}'.replace('.', ',')
    each = lambda values, digits=1: ' / '.join(show(v, digits) for v in values) or '—'
    host = lambda key, which='media', digits=0: lambda r: show((r['host'].get(key) or {}).get(which), digits)
    middle = lambda values: statistics.median(values) if values else None
    lines = ['# Preparo das 48 h em ociosidade', '', f'Encoder {encoder}. {"Quatro câmeras sintéticas gravando" if recording else "Sem gravação ao mesmo tempo"}. Quatro quadras fecham {LIVE} blocos por minuto.', '',
             '| Medida | ' + ' | '.join(r['versao'] for r in rows) + ' |', '|---|' + '---:|' * len(rows)]
    have = lambda key, f: lambda r: f(r) if r.get(key) else '—'
    for name, value in (('Blocos prontos por minuto, três janelas', lambda r: each([w['por_minuto'] for w in r['janelas']])), ('CPU por bloco (s), três janelas', lambda r: each([w['cpu_s_por_bloco'] for w in r['janelas']])),
                        ('Blocos pendentes, início → fim', lambda r: ' → '.join(show(v, 0) for v in r['pendentes'])), ('Atraso do último bloco recente (s)', lambda r: show(r['atraso_recentes_s'], 0)),
                        ('CPU da máquina, média / máxima (%)', lambda r: f"{host('cpu_pct')(r)} / {host('cpu_pct', 'max')(r)}"), ('Motor de vídeo da GPU (%)', host('gpu_video_pct')), ('Temperatura máxima (°C)', host('temperatura_c', 'max')),
                        ('Memória usada, máxima (MiB)', host('ram_mib', 'max')), ('Disco, escrita / leitura (MiB/s)', lambda r: f"{host('disco_escrita_mib_s', digits=1)(r)} / {host('disco_leitura_mib_s', digits=1)(r)}"), ('Mínimo de câmeras gravando', host('cameras_gravando', 'min')),
                        ('Visitante no meio do preparo: bloco pronto em (s)', have('visitante_s', lambda r: each(r['visitante_s']))), ('Compra no meio do preparo: paga → pronta (s)', have('compra_s', lambda r: each(r['compra_s']))),
                        ('4 pessoas ao mesmo tempo: blocos por minuto', have('rajadas', lambda r: each([b['blocos_por_minuto'] for b in r['rajadas']]))), ('… espera mediana (s)', have('rajadas', lambda r: each([middle(b['espera_s']) for b in r['rajadas']]))),
                        ('… com 2 compras: blocos por minuto', have('rajada_com_compra', lambda r: show(r['rajada_com_compra']['blocos_por_minuto']))), ('… essas compras: paga → pronta (s)', have('rajada_com_compra', lambda r: each(r['rajada_com_compra']['compra_s']))),
                        ('Prévias feitas em dupla / vezes que a segunda fechou', have('segunda_previa', lambda r: f"{r['segunda_previa']['together']} / {r['segunda_previa']['closed_times']}")), ('Erros', lambda r: str(len(r['erros'])))):
        lines.append(f'| {name} | ' + ' | '.join(value(r) for r in rows) + ' |')
    lines += ['', '## Projeção (cálculo, não medição)', '', '| | ' + ' | '.join(r['versao'] for r in rows) + ' |', '|---|' + '---:|' * len(rows)]
    plans = [projection(r) for r in rows]
    for name, value in (('Acompanha as quatro câmeras, sem ninguém no site', lambda p: 'sim' if p['acompanha_quatro_cameras'] else 'NÃO'), ('Folga com as quatro gravando (blocos/min)', lambda p: show(p['folga_por_minuto'])),
                        ('Atraso recuperado em uma hora sem ninguém, gravando (blocos)', lambda p: show(p['atraso_recuperado_por_hora_ociosa_com_gravacao'], 0)), ('48 h inteiras das quatro quadras, sem gravar (h)', lambda p: show(p['horas_para_48h_sem_gravacao']))):
        lines.append(f'| {name} | ' + ' | '.join(value(p) for p in plans) + ' |')
    lines += ['', f'48 h de quatro quadras sem intervalo são {WHOLE} blocos, mais do que a arena grava. Com arquivos reais, que não coincidem com os blocos, o custo por bloco muda.', '']
    if limit:
        lines += ['## Limites', '', f"- Armazenamento: limite do preparo de {limit['limite_mib']} MiB (fora os 512 reservados a pedidos de clientes), ocupou no máximo {show(limit['ocupado_mib'])}: {'respeitado' if limit['respeitado'] else 'NÃO CONFIRMADO'}; o preparo {'parou' if limit['parou'] else 'NÃO parou'}.", f"- Envios ao R2 feitos pelo preparo: {limit['envios_ao_r2']} (R2 simulado, sem rede).", '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--encoder', choices=['vaapi', 'vaapi-strict', 'cpu'], default='vaapi')
    parser.add_argument('--version', default='HEAD', help='commit medido; "." é a pasta atual')
    parser.add_argument('--idle', type=int, default=40, help='segundos de cada uma das três janelas sem ninguém')
    parser.add_argument('--quiet', type=int, default=36, help='pausa antes de cada chegada; o preparo recomeça após 30 s')
    parser.add_argument('--visitors', type=int, choices=range(1, 5), default=3, help='chegadas de visitante, de compra e rajadas')
    parser.add_argument('--limit-seconds', type=int, default=75)
    parser.add_argument('--no-recording', dest='recording', action='store_false')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    # The other options of comparativo.py that its services read.
    args.r2_test, args.fast_delivery_mbps, args.bitrate_mbps, args.size = False, None, 4, '1920x1080'
    args.report.mkdir(parents=True)
    rows, limit, recording = [], None, args.recording

    def keep(row):
        # Partial results survive the deadline.
        (args.report / 'parcial.json').write_text(json.dumps([*rows, row], ensure_ascii=False, indent=1))
    args.keep = keep
    with tempfile.TemporaryDirectory(prefix='rejogada-preparo-') as folder:
        work = Path(folder)
        clip, minute = bench.source_media(work, args)
        built = bench.export('codigo', args.version, {}, work)
        for n, (label, settings) in enumerate(VERSIONS):
            log, storage = args.report.resolve() / 'logs' / str(n), work / f'dados-{n}'
            log.mkdir(parents=True)
            storage.mkdir()
            rows.append(measure(built | {'label': label, 'settings': settings}, storage, bench.seed(storage, minute), clip, args, log))
            print(json.dumps({k: v for k, v in rows[-1].items() if k not in ('host', 'servidor')}, ensure_ascii=False), flush=True)
        log, storage = args.report.resolve() / 'logs' / 'limites', work / 'dados-limites'
        log.mkdir()
        storage.mkdir()
        bench.seed(storage, minute)
        limit = limits(built | {'label': 'limites', 'settings': VERSIONS[-1][1]}, storage, clip, args, log)
    text = markdown(rows, limit, args.encoder, recording)
    (args.report / 'resultado.json').write_text(json.dumps({'commit': built['commit'], 'versoes': rows, 'projecao': [projection(r) for r in rows], 'limites': limit}, ensure_ascii=False, indent=1))
    (args.report / 'relatorio.md').write_text(text)
    print(text)
    return any(r['erros'] or not all(w['blocos'] for w in r['janelas']) for r in rows) or not limit['respeitado'] or not limit['parou'] or bool(limit['envios_ao_r2'])


if __name__ == '__main__':
    sys.exit(main())
