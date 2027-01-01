#!/usr/bin/env python3
"""Load on recordings of different ages, with R2 simulated or the test bucket.

Isolated like comparativo.py: temporary storage, synthetic video, simulated
payment. The simulated R2 obeys the configured upload lanes and counts every
operation; it does not measure Cloudflare or the internet. HTTP clients follow
the same steps and waits as the page, without the cost of sixteen browsers.
"""
import argparse
from contextlib import nullcontext
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

# The child service receives a clean test profile; importing comparativo clears it.
PROFILE = dict(os.environ) if sys.argv[1:2] == ['--serve'] else {}
import comparativo as bench  # noqa: E402  clears inherited production configuration first

ROOT = bench.ROOT
AGES = (6, 23, 25, 36, 47)
COURT = 'court01'


# --- service with a simulated R2 (child process) -------------------------------

class SimulatedR2:
    """The few S3 calls the cache uses, with the real upload pace and counters."""

    def __init__(self):
        self.files, self.lock = {}, threading.Lock()
        self.count, self.puts, self.peak = Counter(), Counter(), 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def do_GET(self):
                with outer.lock:
                    data = json.dumps(outer.stats()).encode() if self.path == '/stats' else outer.files.get(self.path[1:])
                    outer.count['leituras'] += self.path != '/stats' and data is not None
                self.send_response(200 if data is not None else 404)
                self.send_header('Content-Length', str(len(data or b'')))
                self.end_headers()
                self.wfile.write(data or b'')

            def log_message(self, *_):
                pass
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.server.server_port}/'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stats(self):
        return dict(self.count) | {'objetos': len(self.files), 'bytes': sum(map(len, self.files.values())), 'pico_bytes': self.peak,
                                   'maximo_envios_do_mesmo_objeto': max(self.puts.values(), default=0)}

    def get_paginator(self, _):
        return self

    def paginate(self, *, Bucket, Prefix):
        with self.lock:
            self.count['listagens'] += 1
            rows = [{'Key': k, 'Size': len(v)} for k, v in self.files.items() if k.startswith(Prefix)]
        yield {'Contents': rows}

    def upload_file(self, path, bucket, key, *, ExtraArgs, Config):
        data = Path(path).read_bytes()
        time.sleep(len(data) / Config.max_bandwidth)
        with self.lock:
            self.files[key] = data
            self.count['envios'] += 1
            self.count['bytes_enviados'] += len(data)
            self.puts[key.rsplit('/', 1)[-1] if '/previews/' in key else key] += 1
            self.peak = max(self.peak, sum(map(len, self.files.values())))

    def delete_object(self, *, Bucket, Key):
        with self.lock:
            self.files.pop(Key, None)
            self.count['exclusoes'] += 1

    def generate_presigned_url(self, _, *, Params, ExpiresIn):
        return self.url + Params['Key']


def serve(storage, fd, simulated):
    import logging
    import uvicorn
    from backend.main import create_app
    from backend.r2_cache import Config, R2Cache
    logging.basicConfig(level=logging.INFO)
    cloud = None
    if simulated:
        config, sdk = Config('0' * 32, 'simulado'), SimulatedR2()
        cloud = R2Cache(storage, config, sdk, transfers={k: SimpleNamespace(max_bandwidth=v) for k, v in config.bandwidth_bytes.items()})
        (storage / 'simulado.txt').write_text(sdk.url)
    app = create_app(storage, test_payments=True, recording_window_hours=48, trust_cloudflare=True, catalog_cache_seconds=5, cloud=cloud)
    uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False)).run(sockets=[socket.socket(fileno=fd)])


# --- clients -------------------------------------------------------------------

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


OPENER = build_opener(NoRedirect)


def call(url, *, client=0, data=None, token=None, edit=None):
    headers = {'CF-Connecting-IP': f'10.7.0.{client + 1}'} if url.startswith(call.site) else {}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    if token:
        headers['X-Order-Token'] = token
    if edit:
        headers['X-Edit-Pass'] = edit
    try:
        with OPENER.open(Request(url, headers=headers, data=json.dumps(data).encode() if data is not None else None), timeout=150) as response:
            return response.status, response.read(), response.headers
    except HTTPError as error:
        return error.code, error.read(), error.headers


def body(start, seconds=30):
    return {'start': start.isoformat(), 'end': (start + timedelta(seconds=seconds)).isoformat()}


def patient(seen, *args, **kwargs):
    """The same patience as previewRetry.mjs: only after a requested pause."""
    budget = 120
    for attempt in range(1, 13):
        status, data, headers = call(*args, **kwargs)
        if status not in (429, 503) or 'Retry-After' not in headers or attempt == 12:
            return status, data, headers
        delay = max(int(headers['Retry-After']), min(12, 3 + 2 * attempt)) + 2 * random.random()
        if delay > budget:
            return status, data, headers
        budget -= delay
        seen[f'HTTP {status} repetido'] += 1
        time.sleep(delay)


def visit(client, start, seen, times):
    """From the request to the whole first block, which is when the player shows it."""
    begun = time.monotonic()
    status, data, _ = patient(seen, f'{call.site}/api/courts/{COURT}/preview', client=client, data=body(start))
    if status != 200:
        seen[f'bloco HTTP {status}'] += 1
        return
    result = json.loads(data)
    times['preparo_s'].append(time.monotonic() - begun)
    status, data, headers = patient(seen, call.site + result['url'], client=client)
    if status == 307:
        seen['blocos pelo R2'] += 1
        status, data, _ = call(headers['Location'])
    else:
        seen['blocos pelo servidor'] += 1
    if status != 200 or len(data) < 1000:
        seen[f'vídeo HTTP {status}'] += 1
        return
    seen['bytes'] += len(data)
    times['primeiro_bloco_s'].append(time.monotonic() - begun)
    strip = time.monotonic()
    status, data, _ = call(f'{call.site}/api/courts/{COURT}/filmstrip/{int(start.timestamp()) // 120 * 120}', client=client)
    if status == 200:
        times['miniaturas_s'].append(time.monotonic() - strip)
        seen['miniaturas'] += 1
    else:
        seen[f'miniaturas HTTP {status}'] += 1


def buy(start, seconds=30):
    """A paid (simulated) export, away from the blocks being watched."""
    token, begun = str(uuid4()), time.monotonic()
    order = json.loads(call(f'{call.site}/api/courts/{COURT}/orders', client=200, data={'ranges': [body(start, seconds)]}, token=token)[1])
    path = f"{call.site}/api/orders/{order['id']}"
    call(path + '/simulate-payment', client=200, data={}, token=token)
    while (state := json.loads(call(path, client=200, token=token)[1])['status']) != 'ready':
        if state in ('failed', 'expired') or time.monotonic() - begun > 200:
            raise RuntimeError('Exportação não concluída: ' + state)
        time.sleep(.25)
    return time.monotonic() - begun


def remote():
    return json.loads(call(call.sim + 'stats')[1]) if call.sim else {}


def cell(storage, service, clients, starts, *, export_at=None):
    seen, times, before = Counter(), defaultdict(list), remote()
    files = lambda: Counter(p.suffix for p in (storage / 'previews' / 'api').glob('*'))
    made, sampler = files(), bench.Sampler(service, storage)
    sampler.start()
    exported = []
    threads = [threading.Thread(target=visit, args=(i, starts[i], seen, times)) for i in range(clients)]
    if export_at:
        threads.append(threading.Thread(target=lambda: exported.append(buy(export_at))))
    begun = time.monotonic()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    span = time.monotonic() - begun
    time.sleep(.3)
    sampler.stop.set()
    sampler.join()
    after, now = remote(), files()
    host = sampler.summary()
    return {'clientes': clients, 'blocos_diferentes': len(set(starts[:clients])), 'duracao_s': round(span, 1), 'contagens': dict(seen), 'tempos': {k: bench.percentiles([1000 * v for v in values]) for k, values in times.items()},
            'gerados': {'blocos': now['.mp4'] - made['.mp4'], 'miniaturas': now['.webp'] - made['.webp']}, 'r2': {k: after[k] - before.get(k, 0) for k in after if k in ('envios', 'leituras', 'bytes_enviados')},
            'cpu_pct': (host.get('cpu_pct') or {}).get('media'), 'gpu_video_pct': (host.get('gpu_video_pct') or {}).get('media'), 'ram_mib': (host.get('ram_mib') or {}).get('max'), 'exportacao_s': round(exported[0], 1) if exported else None}


def crossing(edge):
    """A session that is open while its recording completes 48 hours."""
    checks, seen, times, token = {}, Counter(), defaultdict(list), str(uuid4())
    limit = edge + timedelta(hours=48)
    visit(0, edge, seen, times)
    preview = json.loads(call(f'{call.site}/api/courts/{COURT}/preview', data=body(edge))[1])
    checks['antes: bloco entregue'] = bool(times['primeiro_bloco_s'])
    status, data, _ = call(f'{call.site}/api/courts/{COURT}/orders', data={'ranges': [body(edge)]}, token=token)
    order = json.loads(data)
    checks['antes: pedido criado sem pagar'] = status == 201
    time.sleep(max(0, (limit - datetime.now(UTC)).total_seconds()) + 1.5)
    post = lambda path, value: call(f'{call.site}/api/courts/{COURT}/{path}', data=value, token=str(uuid4()))[0]
    checks['depois: novo bloco recusado'] = post('preview', body(edge)) == 422
    checks['depois: preço recusado'] = post('quote', {'ranges': [body(edge)]}) == 422
    checks['depois: pedido novo recusado'] = post('orders', {'ranges': [body(edge)]}) == 422
    checks['depois: link antigo recusado'] = call(call.site + preview['url'])[0] == 404
    late = lambda path, value: call(f'{call.site}/api/courts/{COURT}/{path}', data=value, token=str(uuid4()), edit=preview['edit_pass'])
    status, data, _ = late('preview', body(edge))
    checks['tempo extra: quem editava ainda vê o trecho'] = status == 200 and call(call.site + json.loads(data)['url'])[0] in (200, 307)
    checks['tempo extra: quem editava ainda cria o pedido'] = late('orders', {'ranges': [body(edge)]})[0] == 201
    checks['tempo extra: não vale para outro trecho já vencido'] = late('quote', {'ranges': [body(edge - timedelta(hours=1))]})[0] == 422
    path = f"{call.site}/api/orders/{order['id']}"
    call(path + '/simulate-payment', data={}, token=token)
    deadline = time.monotonic() + 120
    while (state := json.loads(call(path, token=token)[1])['status']) != 'ready' and time.monotonic() < deadline:
        time.sleep(.3)
    checks['depois: pedido anterior pago e exportado'] = state == 'ready'
    link = json.loads(call(path + '/files', token=token)[1])[0]
    status, data, headers = call(call.site + link['url'])
    checks['depois: vídeo comprado baixado'] = (status == 200 and len(data) == link['size_bytes']) or (status == 307 and len(call(headers['Location'])[1]) == link['size_bytes'])
    return checks


def markdown(result):
    number = lambda v, digits=1: '—' if v is None else f'{v:.{digits}f}'.replace('.', ',')
    pair = lambda row, name: '—' if not row['tempos'].get(name) else f"{number(row['tempos'][name]['p50'] / 1000)} / {number(row['tempos'][name]['p95'] / 1000)}"
    text = ['# Gravações por idade', '', f"Executado em {result['inicio']} · {os.cpu_count()} núcleos, encoder {result['encoder']} · R2 {result['r2']}.", '',
            '> Vídeo e pagamentos sintéticos, clientes HTTP. ' + result['alcance'], '',
            'Tempos em segundos, p50 / p95, do pedido até o primeiro bloco inteiro (quando o player mostra a imagem). “Nada preparado”: ninguém pediu o trecho antes. “Repetido”: mesmo pedido logo depois. '
            'Entre 6 e 23 horas, a produção costuma estar no segundo caso, porque o servidor prepara os blocos ao gravar.', '',
            '| Idade | Pessoas | Trechos | Estado | Primeiro bloco | Miniaturas | Blocos gerados | Tiras geradas | Envios ao R2 | Lidos do R2 / do servidor | Esperas pedidas | CPU (%) | Exportação ao mesmo tempo (s) |', '|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for row in result['celulas']:
        n = row['contagens']
        failed = {k: v for k, v in n.items() if 'HTTP' in k and 'repetido' not in k}
        text.append(f"| {row['idade']} h | {row['clientes']} | {row['blocos_diferentes']} | {row['estado']} | {pair(row, 'primeiro_bloco_s')} | {pair(row, 'miniaturas_s')} | {row['gerados']['blocos']} | {row['gerados']['miniaturas']} | {row['r2'].get('envios', '—')} | "
                    f"{n.get('blocos pelo R2', 0)} / {n.get('blocos pelo servidor', 0)} | {sum(v for k, v in n.items() if 'repetido' in k)}{' · falhas: ' + str(failed) if failed else ''} | {number(row['cpu_pct'], 0)} | {number(row['exportacao_s'])} |")
    text += ['', f"Exportação sem ninguém assistindo: {number(result['exportacao_sozinha_s'])} s.", '']
    if result['r2_total']:
        r = result['r2_total']
        text += [f"R2 no teste inteiro: {r.get('envios', 0)} envios, {r.get('leituras', 0)} leituras, {r.get('listagens', 0)} listagens; pico de {number(r['pico_bytes'] / 1e6)} MB em objetos; o mesmo objeto foi enviado no máximo {r['maximo_envios_do_mesmo_objeto']} vez(es).", '']
    text += ['## Gravação que completa 48 horas durante a sessão', '', '| Verificação | Resultado |', '|---|---|'] + [f"| {k} | {'OK' if v else 'FALHOU'} |" for k, v in result['virada'].items()] + ['']
    return '\n'.join(text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--users', type=int, nargs='+', default=[1, 4, 8, 16])
    parser.add_argument('--ages', type=int, nargs='+', default=list(AGES))
    parser.add_argument('--encoder', choices=('cpu', 'vaapi'), default='cpu')
    parser.add_argument('--r2-test', action='store_true', help='R2 real, somente o bucket exclusivo de homologação')
    parser.add_argument('--scope', default='Resultado válido somente para a máquina em que foi executado.')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if not all(1 <= n <= 16 for n in args.users) or not all(1 <= n <= 47 for n in args.ages):
        parser.error('De 1 a 16 pessoas e de 1 a 47 horas.')
    vars(args).update(fast_delivery_mbps=0, recording=False, size='1920x1080', bitrate_mbps=6)
    args.report.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix='rejogada-idades-') as folder, bench.exclusive_bucket(bench.test_environment(bench.R2_ENV)) if args.r2_test else nullcontext():
        work = Path(folder)
        storage = work / 'dados'
        (storage / 'previews' / 'api').mkdir(parents=True)
        _, minute = bench.source_media(work, args)
        now = datetime.fromtimestamp(time.time() // 120 * 120, UTC)

        def seed(start, minutes):
            session = storage / 'recordings' / COURT / start.date().isoformat() / f'{start:%Y%m%dT%H%M%S.%fZ}-{uuid4().hex[:8]}'
            session.mkdir(parents=True)
            for i in range(minutes):
                os.link(minute, session / f'{i:06d}.ts')
            (session / 'segments.csv').write_text(''.join(f'{i:06d}.ts,{i * 60},{(i + 1) * 60}\n' for i in range(minutes)))
            return start
        needed = sum(args.users) + len(args.users)
        starts = {age: seed(now - timedelta(hours=age), needed // 2 + 4) for age in args.ages}
        shop = seed(now - timedelta(hours=3), 30)
        edge = seed(now - timedelta(hours=48), 60)
        sock = bench.base_bench.reserve_api_socket(0)
        call.site, call.sim = f'http://127.0.0.1:{sock.getsockname()[1]}', None
        env = bench.environment(args, 'rtsp://127.0.0.1:1/nenhuma') | {'PYTHONPATH': str(ROOT)}
        with (args.report / 'api.log').open('wb') as log:
            api = subprocess.Popen([sys.executable, __file__, '--serve', str(storage), str(sock.fileno()), '0' if args.r2_test else '1'], cwd=ROOT, env=env, stdout=log, stderr=log, start_new_session=True, pass_fds=(sock.fileno(),))
            sock.close()
            try:
                for _ in range(100):
                    if api.poll() is not None:
                        raise SystemExit(f"A API não iniciou; veja {args.report / 'api.log'}")
                    try:
                        if call(call.site + '/api/health')[0] == 200:
                            break
                    except OSError:
                        time.sleep(.2)
                if not args.r2_test:
                    call.sim = (storage / 'simulado.txt').read_text()
                time.sleep(2)  # first inventory
                service = {'api': api, 'recorder': None}
                result = {'inicio': datetime.now(UTC).isoformat(timespec='seconds'), 'encoder': args.encoder, 'r2': 'real, bucket de homologação' if args.r2_test else 'simulado na própria máquina', 'alcance': args.scope,
                          'exportacao_sozinha_s': buy(shop), 'celulas': []}
                sold = 1
                for age in args.ages:
                    cursor = starts[age]
                    for users in args.users:
                        for same in (True, False):
                            if users == 1 and not same:
                                continue
                            blocks = [cursor + timedelta(seconds=0 if same else 30 * i) for i in range(users)]
                            cursor = max(blocks) + timedelta(seconds=30)
                            for state in ('nada preparado', 'repetido'):
                                exporting = state == 'nada preparado' and not same and users == max(args.users)
                                row = cell(storage, service, users, blocks, export_at=shop + timedelta(seconds=60 * sold) if exporting else None)
                                sold += exporting
                                result['celulas'].append({'idade': age, 'estado': state} | row)
                    print(f'{age} h concluída', flush=True)
                # The next stretch to complete 48 hours in at least 20 seconds.
                ahead = datetime.fromtimestamp((time.time() + 20) // 30 * 30 + 30, UTC) - timedelta(hours=48)
                assert ahead >= edge
                result['virada'] = crossing(ahead)
                result['r2_total'] = remote()
            finally:
                bench.base_bench.stop_process(api, group=True)
    (args.report / 'resultado.json').write_text(json.dumps(result, ensure_ascii=False, indent=1))
    (args.report / 'relatorio.md').write_text(markdown(result))
    print(markdown(result))
    failed = any('HTTP' in k and 'repetido' not in k for row in result['celulas'] for k in row['contagens'])
    return int(failed or not all(result['virada'].values()))


if __name__ == '__main__':
    if sys.argv[1:2] == ['--serve']:
        sys.path.insert(0, str(ROOT))
        os.environ.update(PROFILE)
        serve(Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4] == '1')
    else:
        if bench.R2_ENV:
            os.environ.update(bench.test_environment(bench.R2_ENV))
        sys.exit(main())
