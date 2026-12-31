#!/usr/bin/env python3
"""Before anything is stopped: is the remote browser really remote, and fast enough?

Serves random data on a loopback port of this machine and reads it from a page of the
browser at the other end of the SSH tunnel, the same path the benchmark uses.
"""
import argparse
import asyncio
import http.server
import json
import os
from pathlib import Path
import sys
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'infrastructure' / 'playwright')]
import comparativo as bench  # noqa: E402

DATA = os.urandom(8 * 2**20)
# The videos use at most 36 Mbps. Below the first value the tunnel would be what is measured.
NEEDED_MBPS, GOOD_MBPS = 45, 60
SCRIPT = """async ([count, size]) => {
  const times = [];
  for (let i = 0; i < 15; i++) {const t = performance.now(); await (await fetch('/pequeno?' + i)).text(); times.push(performance.now() - t);}
  const begun = performance.now();
  const sizes = await Promise.all(Array.from({length: count}, async (_, i) => (await (await fetch('/dados?' + i)).arrayBuffer()).byteLength));
  const seconds = (performance.now() - begun) / 1000;
  const work = performance.now(); let n = 0; for (let i = 0; i < 3e7; i++) n = (n * 31 + i) | 0;
  return {ida_e_volta_ms: times.sort((a, b) => a - b)[7], mbps: sizes.reduce((a, b) => a + b) * 8 / 1e6 / seconds, completo: sizes.every(s => s === size),
          calculo_ms: performance.now() - work, nucleos: navigator.hardwareConcurrency, agente: navigator.userAgent};}"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = DATA if self.path.startswith('/dados') else b'ok'
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def listeners(port):
    """Addresses of this machine on which the port accepts connections."""
    found = set()
    for name in ('tcp', 'tcp6'):
        try:
            lines = Path(f'/proc/net/{name}').read_text().splitlines()[1:]
        except OSError:
            continue
        for fields in map(str.split, lines):
            address, _, number = fields[1].partition(':')
            if fields[3] == '0A' and int(number, 16) == port:
                found.add(address)
    return found


async def probe(address, port):
    before = bench.browsers_here()
    async with bench.async_playwright() as pw:
        browser = await pw.chromium.connect(address, expose_network='<loopback>', timeout=30000)
        page = await browser.new_page()
        await page.goto(f'http://127.0.0.1:{port}/')
        result = await page.evaluate(SCRIPT, [4, len(DATA)]) | {'versao': browser.version, 'navegadores_no_servidor': max(0, bench.browsers_here() - before)}
        await browser.close()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        result = asyncio.run(probe(args.browser, server.server_port))
    except bench.PlaywrightError as error:
        print('O navegador remoto não respondeu:', str(error).splitlines()[0], file=sys.stderr)
        return 1
    port = int(args.browser.rstrip('/').rpartition(':')[2])
    loopback = {'0100007F', '0' * 24 + '01000000', '0' * 16 + 'FFFF00000100007F'}
    problems = []
    if result['navegadores_no_servidor']:
        problems.append('o Chromium abriu nesta máquina, não no notebook')
    if not result['completo']:
        problems.append('o navegador remoto não recebeu os dados por inteiro')
    if listeners(port) - loopback:
        problems.append(f'a porta {port} aceita conexões de fora desta máquina; use 127.0.0.1 no túnel')
    if result['mbps'] < NEEDED_MBPS:
        problems.append(f"o túnel entrega {result['mbps']:.0f} Mbps; são necessários {NEEDED_MBPS} para ele não limitar a medição. Use cabo ou aproxime o notebook")
    result['problemas'] = problems
    result['aviso'] = None if result['mbps'] >= GOOD_MBPS else f"túnel com pouca folga: {result['mbps']:.0f} Mbps para até 36 de vídeo; prefira cabo"
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, ensure_ascii=False, indent=1))
    print(f"Navegador remoto: Chromium {result['versao']}, {result['nucleos']} núcleos, {result['mbps']:.0f} Mbps pelo túnel, {result['ida_e_volta_ms']:.0f} ms de ida e volta, {result['navegadores_no_servidor']} navegador(es) neste servidor.")
    if result['aviso']:
        print('AVISO:', result['aviso'])
    for problem in problems:
        print('PROBLEMA:', problem, file=sys.stderr)
    return bool(problems)


if __name__ == '__main__':
    sys.exit(main())
