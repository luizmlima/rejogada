#!/usr/bin/env python3
"""How the video bandwidth is shared, on the real API and only inside this machine.

The profile approved for homologation (28 Mbps of video, 8 of R2, 14 free) with an R2
stand-in that uses no network. Clients are plain connections to the loopback address: this
measures the limits of the application, never the internet link. About 4 minutes.
"""
import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from datetime import timedelta

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
import comparativo as bench  # noqa: E402  clears inherited production configuration first

PROFILE = {'ARENA_MEDIA_TOTAL_MBPS': '28'}
WIFI = '10.6.9.1'


def call(url, address, body=None, token=None, read=json.load):
    headers = {'CF-Connecting-IP': address} | ({'Content-Type': 'application/json'} if body is not None else {}) | ({'X-Order-Token': token} if token else {})
    with urlopen(Request(url, data=json.dumps(body).encode() if body is not None else None, headers=headers), timeout=180) as response:
        return read(response)


def fairness(values):
    """Jain's index: 1 when everybody received the same, 1/n when one received everything."""
    return sum(values) ** 2 / (len(values) * sum(v * v for v in values)) if any(values) else 0


def visit(url, address):
    """What a browser gets when it opens the site: a random cookie that only tells visits apart."""
    with urlopen(Request(f'{url}/api/courts', headers={'CF-Connecting-IP': address}), timeout=30) as response:
        return response.headers['Set-Cookie'].partition(';')[0]


def share(url, clients, seconds, wifi=False):
    """`clients`: {address: [paths, one per simultaneous stream]}. Every stream repeats its
    file until the time is over; what each visit received in the window is compared. With
    `wifi`, everybody arrives from the same public address."""
    sent = {a: {'CF-Connecting-IP': WIFI if wifi else a, 'Cookie': visit(url, a)} for a in clients}
    stop, got, refused, first, lock, finished = threading.Event(), dict.fromkeys(clients, 0), dict.fromkeys(clients, 0), [], threading.Lock(), []

    def stream(address, path):
        while not stop.is_set():
            asked = time.monotonic()
            try:
                with urlopen(Request(url + path, headers=sent[address]), timeout=60) as response:
                    started = None
                    while not stop.is_set() and (data := response.read(16384)):
                        if started is None:
                            started = time.monotonic()
                            first.append(started - asked)
                        with lock:
                            got[address] += len(data)
                    else:
                        if not stop.is_set():
                            finished.append((path, time.monotonic() - asked))
            except HTTPError as error:
                if error.code != 503:
                    raise
                with lock:
                    refused[address] += 1
                stop.wait(5)
            except OSError:
                stop.wait(1)
    threads = [threading.Thread(target=stream, args=(a, p), daemon=True) for a, paths in clients.items() for p in paths]
    begun = time.monotonic()
    for thread in threads:
        thread.start()
    time.sleep(seconds)
    span = time.monotonic() - begun
    with lock:
        rates = {a: n * 8 / 1e6 / span for a, n in got.items()}
    stop.set()
    for thread in threads:
        thread.join(65)
    kind = lambda name: [s for p, s in finished if name in p]
    return {'total_mbps': round(sum(rates.values()), 1), 'por_cliente_mbps': {a: round(v, 2) for a, v in rates.items()}, 'justica': round(fairness(list(rates.values())), 2),
            'espera_primeiro_byte_s': bench.percentiles(first) and {k: round(statistics.quantiles(first, n=100)[q], 2) if len(first) > 1 else round(first[0], 2) for k, q in (('p50', 49), ('p95', 94))},
            'recusas_503': sum(refused.values()), 'previa_inteira_s': bench.percentiles(kind('/previews/')), 'compra_inteira_s': bench.percentiles(kind('/downloads/'))}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--encoder', choices=['vaapi', 'cpu'], default='vaapi')
    parser.add_argument('--version', default='HEAD')
    parser.add_argument('--seconds', type=int, default=25, help='segundos por cenário; os dois com compras duram 60 a mais, para um download terminar')
    parser.add_argument('--extra', type=int, default=60, help='segundos a mais nos cenários com compras')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.r2_test, args.fast_delivery_mbps, args.bitrate_mbps, args.size, args.recording = False, None, 4, '1920x1080', False
    args.report.mkdir(parents=True)
    log = args.report.resolve() / 'logs'
    log.mkdir()
    rows, failed = [], []

    def keep(name, expected, result, ok):
        rows.append({'cenario': name, 'esperado': expected, 'ok': ok, **result})
        (args.report / 'parcial.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1))
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    with tempfile.TemporaryDirectory(prefix='rejogada-banda-') as folder:
        work = Path(folder)
        clip, minute = bench.source_media(work, args)
        version, storage = bench.export('codigo', args.version, PROFILE, work), work / 'dados'
        storage.mkdir()
        seeded = bench.seed(storage, minute)
        with bench.services(version, storage, clip, args, log, {'BENCH_PREPARED': 'metade', 'BENCH_SEED': seeded.isoformat(), 'BENCH_R2': 'ocupado'}) as service:
            url = service['url']
            blocks, bought, errors = [], [], []
            for n in range(16):
                begin = seeded + timedelta(minutes=2 * (n // 2), seconds=30 * (n % 2))
                answer = call(f'{url}/api/courts/court01/preview', f'10.6.0.{n + 1}', {'start': begin.isoformat(), 'end': (begin + timedelta(seconds=30)).isoformat()})
                blocks.append(answer['local_url'])
            for thread in bench.scheduled(url, 1, 3, bought, errors):  # three purchases, alone
                thread.join(300)
            if errors:
                raise SystemExit('; '.join(errors))
            alone = bench.percentiles([b['download_s'] for b in bought])
            orders = []
            for n in range(3):
                token, begin = str(bench.uuid4()), seeded + timedelta(minutes=30 + n)
                order = call(f'{url}/api/courts/court02/orders', f'10.5.0.{n + 1}', {'mode': 'replay', 'delivery': 'combined', 'ranges': [{'start': begin.isoformat(), 'end': (begin + timedelta(seconds=30)).isoformat()}]}, token)
                call(f'{url}/api/orders/{order["id"]}/simulate-payment', f'10.5.0.{n + 1}', bench.acceptance(call(f'{url}/api/checkout/config', f'10.5.0.{n + 1}')), token)
                limit = time.monotonic() + 120
                while call(f'{url}/api/orders/{order["id"]}', f'10.5.0.{n + 1}', token=token)['status'] != 'ready':
                    if time.monotonic() > limit:
                        raise SystemExit('Compra de teste não ficou pronta.')
                    time.sleep(.5)
                orders.append(call(f'{url}/api/orders/{order["id"]}/files', f'10.5.0.{n + 1}', token=token)[0]['local_url'])
            people = lambda count, streams=1, first=0: {f'10.6.1.{n + 1}': [blocks[(first + n * streams + k) % 16] for k in range(streams)] for n in range(count)}
            buyers = {f'10.5.0.{n + 1}': [path] for n, path in enumerate(orders)}
            busy = storage / 'r2-ocupado'
            limit = lambda result, top: result['total_mbps'] <= top * 1.03
            result = share(url, people(8) | buyers, args.seconds + args.extra)
            keep('8 prévias e 3 compras, R2 parado', 'até 36 Mbps', result, limit(result, 36))
            busy.touch()
            time.sleep(.5)
            result = share(url, people(8) | buyers, args.seconds + args.extra)
            keep('8 prévias e 3 compras, R2 enviando', 'até 28 Mbps', result, limit(result, 28))
            result = share(url, people(16), args.seconds)
            keep('16 pessoas para 8 vagas de prévia', 'até 28 Mbps', result, limit(result, 28))
            # Somebody else's greed must not keep a place from who asks for one.
            for streams in (7, 12):
                for wifi in (False, True):
                    result = share(url, {'10.6.2.1': blocks[:streams]} | people(3, first=12), args.seconds, wifi)
                    others = [v for a, v in result['por_cliente_mbps'].items() if a != '10.6.2.1']
                    keep(f'Uma pessoa com {streams} fluxos e 3 com um' + (', mesmo Wi-Fi' if wifi else ''), 'até 28 Mbps e pelo menos 1,5 para cada um dos 3',
                         result, limit(result, 28) and min(others) >= 1.5)
            busy.unlink()
    show = lambda v: '—' if v is None else str(v).replace('.', ',')
    failed = [r['cenario'] for r in rows if not r['ok']]
    text = ['# Divisão da banda de vídeo', '', 'API real, clientes nesta máquina, R2 simulado sem rede. Mede os limites da aplicação, não o link. Os 50 Mbps são hipótese.', '',
            f"Compra baixada sozinha com outras duas: {show(alone and alone['p50'])} s.", '',
            '| Cenário | Limite | Total (Mbps) | Por cliente (Mbps) | Justiça (1 = igual) | Primeiro byte p50 / p95 (s) | Recusas 503 | Prévia inteira p50 (s) | Compra inteira p50 (s) | Como esperado |', '|---|---|---:|---|---:|---:|---:|---:|---:|---|']
    for r in rows:
        each = list(r['por_cliente_mbps'].values())
        text.append(f"| {r['cenario']} | {r['esperado']} | {show(r['total_mbps'])} | {show(min(each))} a {show(max(each))} | {show(r['justica'])} | {show((r['espera_primeiro_byte_s'] or {}).get('p50'))} / {show((r['espera_primeiro_byte_s'] or {}).get('p95'))} | {r['recusas_503']} | "
                    f"{show((r['previa_inteira_s'] or {}).get('p50'))} | {show((r['compra_inteira_s'] or {}).get('p50'))} | {'sim' if r['ok'] else 'NÃO'} |")
    (args.report / 'resultado.json').write_text(json.dumps({'compra_sozinha_s': alone, 'cenarios': rows}, ensure_ascii=False, indent=1))
    (args.report / 'relatorio.md').write_text('\n'.join(text + ['']))
    print('\n'.join(text))
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
