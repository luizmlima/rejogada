#!/usr/bin/env python3
"""What one visitor asks the server for, operation by operation.

Same isolated environment as comparativo.py: versions exported from Git, synthetic
media, simulated payment, no camera and no production credential. Counting does
not depend on the speed of the machine; the times are not reported here.
"""
import argparse
import asyncio
from collections import Counter
import json
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlsplit

import comparativo as bench  # clears inherited production configuration first
from playwright.async_api import async_playwright, expect

LIGHT, CACHED, TRANSFER, WORK = 'metadados', 'leitura de cache', 'transferência de mídia', 'processamento de mídia'
LABELS = {'site': 'arquivos do site', 'configuracao': 'configuração', 'gravacoes': 'lista de gravações', 'pedido_bloco': 'pedido de bloco', 'bloco': 'bloco de vídeo',
          'miniaturas': 'miniaturas', 'pedido': 'pedido e pagamento', 'preco': 'cálculo de preço', 'arquivos': 'links dos arquivos', 'download': 'arquivo comprado', 'outros': 'outros'}


def kind(request):
    path = urlsplit(request.url).path
    for name, pattern in (('pedido_bloco', r'/preview$'), ('bloco', r'^/api/previews/'), ('miniaturas', '/filmstrip/'), ('gravacoes', '/recordings$'), ('download', '^/api/downloads/'),
                          ('arquivos', r'^/api/orders/.+/files$'), ('pedido', '/orders'), ('preco', '/quote$'), ('configuracao', '^/api/(checkout|courts$)')):
        if re.search(pattern, path):
            return name
    return 'outros' if path.startswith('/api/') else 'site'


async def session(browser, pw, version, url, args):
    context = await browser.new_context(**pw.devices['Pixel 7'], locale='pt-BR', extra_http_headers={'CF-Connecting-IP': '10.8.0.1'}, accept_downloads=True)
    context.set_default_timeout(60000)
    await context.add_init_script(bench.PROBE)
    page, rows, pending = await context.new_page(), [], set()
    now = {'requests': Counter(), 'bytes': Counter(), 'class': Counter(), 'cancelled': 0, 'refused': 0}
    blocks = []

    async def finished(request):
        name = kind(request)
        response = await request.response()
        sizes = await request.sizes()
        now['requests'][name] += 1
        now['bytes'][name] += max(0, sizes['responseBodySize']) + max(0, sizes['responseHeadersSize'])
        if response.status >= 400:
            now['refused'] += 1
        group = LIGHT
        if name == 'pedido_bloco':
            blocks.append((urlsplit(request.url).path, request.post_data))
            group = CACHED if (await response.json()).get('cache_hit') else WORK
        elif name in ('bloco', 'download'):
            group = TRANSFER
        elif name == 'miniaturas':
            group = 'miniatura'
        elif name == 'site':
            group = 'arquivo estático'
        now['class'][group] += 1

    def track(request):
        if urlsplit(request.url).scheme == 'http':
            task = asyncio.ensure_future(finished(request))
            pending.add(task)
            task.add_done_callback(pending.discard)

    def failed(request):
        if urlsplit(request.url).scheme == 'http':
            now['cancelled'] += 1
    page.on('requestfinished', track)
    page.on('requestfailed', failed)
    visitor = bench.Visitor(page, url, 0, version, None, args)

    async def step(name, work, rest=1200):
        for counter in ('requests', 'bytes', 'class'):
            now[counter] = Counter()
        now['cancelled'] = now['refused'] = 0
        await work
        quiet = 0
        while quiet < rest:  # let the blocks this operation started arrive
            await page.wait_for_timeout(100)
            quiet = 0 if visitor.videos else quiet + 100
        if pending:
            await asyncio.wait(pending, timeout=10)
        rows.append({'operacao': name, 'requisicoes': dict(now['requests']), 'bytes': dict(now['bytes']), 'classes': dict(now['class']), 'canceladas': now['cancelled'], 'recusadas': now['refused']})

    async def go(name):
        button = page.locator('.steps').get_by_role('button', name=name, exact=True)
        if await button.count() and await button.is_visible():
            await button.click()

    async def opening():
        await page.goto(f'{url}/?court=court01', wait_until='commit')
        await visitor.ready()

    async def change():
        await go('Encontrar')
        await page.get_by_role('button', name=re.compile('Quadra 02')).first.click()
        await page.wait_for_timeout(300)
        await page.locator('.hours button').first.click()
        await visitor.ready()

    async def play(seconds):
        await page.get_by_role('button', name='Reproduzir', exact=True).click()
        await page.wait_for_timeout(1000 * seconds)

    async def pause():
        button = page.get_by_role('button', name='Pausar', exact=True)
        if await button.count():
            await button.click()
        await page.wait_for_timeout(5000)

    async def jump(second):
        await visitor.seek(second)

    async def add():
        await page.get_by_role('button', name=re.compile('^Adicionar jogada')).click()
        await go('Pagar')
        await expect(page.locator('.cartClip')).to_have_count(1)

    async def edit():
        await page.locator('.cartClip').get_by_role('button', name='Editar').click()
        await page.locator('.cartEdit').get_by_role('slider', name='Fim da jogada').press('Shift+ArrowLeft')
        await page.get_by_role('button', name='Salvar ajuste').click()

    async def remove():
        await page.locator('.cartClip').get_by_role('button', name='Remover').click()
        await go('Cortar')
        await page.get_by_role('button', name=re.compile('^Adicionar jogada|^✓')).wait_for()

    async def buy():
        await go('Pagar')
        await page.locator('#arena-checkout-form button[type=submit]').click()
        await page.get_by_role('button', name='Simular pagamento').click()
        await expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=120000)
        await page.locator('a.nativeDownload').first.wait_for()

    async def download():
        async with page.expect_download() as waiting:
            await page.locator('a.nativeDownload').first.click()
        path = await (await waiting.value).path()
        # The browser hands a download over to the system: no page event reports it.
        now['requests']['download'] += 1
        now['bytes']['download'] += Path(path).stat().st_size
        now['class'][TRANSFER] += 1
    strips = version['pictures']
    await step('Abrir o site e o editor', opening())
    await step('Trocar de quadra e horário', change())
    await step('Saltar para um ponto distante', jump(1201))
    await step('Avançar 10 s no trecho carregado', jump(1211), 500)
    await step(f'Reproduzir {args.play} s seguidos', play(args.play), 300)
    await step('Pausar por 5 s', pause())
    await step('Saltar e começar um recorte', jump(2401))
    await visitor.begin()
    await step('Arrastar o início dentro do trecho carregado', visitor.drag('start', [(40, 300), (20, 0)]))
    await step('Arrastar o fim dentro do trecho carregado', visitor.drag('end', [(-60, 300), (-40, 0)]))
    await step('Arrastar o fim sem parar e soltar fora do trecho', visitor.drag('end', [(40, 0), (100, 0), (60, 0), (140, 0)]))
    await step('Trazer o início para perto do fim', visitor.drag('start', [(60, 400), (100, 0)]))
    await step('Levar o recorte para outro ponto', jump(2701))
    await step('Arrastar o fim com três paradas fora do trecho', visitor.drag('end', [(20, 900), (60, 900), (150, 900)]))
    await step('Adicionar a jogada', add())
    await step('Editar a jogada', edit())
    await step('Remover a jogada', remove())
    await step('Adicionar de novo', add())
    await step('Comprar (pagamento simulado) até ficar pronto', buy())
    await step('Baixar o vídeo', download())
    repeated = {k: n - 1 for k, n in Counter(blocks).items() if n > 1}
    await context.close()
    return {'versao': version['label'], 'commit': version['commit'], 'miniaturas': strips, 'operacoes': rows, 'blocos_pedidos_mais_de_uma_vez': len(repeated)}


def markdown(runs, args):
    text = ['# Requisições por operação', '', 'Um visitante com celular (Pixel 7 emulado), cache do servidor vazio, vídeo e pagamento sintéticos. '
            f'Contagem na página; saltos não reaproveitam blocos de fora da janela. Reprodução contínua de {args.play} s.', '']
    for run in runs:
        text += [f"## {run['versao']} (`{run['commit'][:12]}`)", '', '| Operação | API | Arquivos do site | Detalhe | Dados (kB) | Canceladas | Recusadas |', '|---|---:|---:|---|---:|---:|---:|']
        for row in run['operacoes']:
            count = row['requisicoes']
            detail = ', '.join(f'{n} {LABELS[k]}' for k, n in count.items() if k != 'site') or '—'
            text.append(f"| {row['operacao']} | {sum(n for k, n in count.items() if k != 'site')} | {count.get('site', 0)} | {detail} | {sum(row['bytes'].values()) / 1000:.0f} | {row['canceladas']} | {row['recusadas']} |")
        total = sum((Counter(r['requisicoes']) for r in run['operacoes']), Counter())
        text += [f"| **Sessão inteira** | {sum(n for k, n in total.items() if k != 'site')} | {total['site']} | {', '.join(f'{n} {LABELS[k]}' for k, n in total.items() if k != 'site')} | {sum(sum(r['bytes'].values()) for r in run['operacoes']) / 1000:.0f} | {sum(r['canceladas'] for r in run['operacoes'])} | {sum(r['recusadas'] for r in run['operacoes'])} |", '',
                 f"Blocos pedidos mais de uma vez na sessão: {run['blocos_pedidos_mais_de_uma_vez']}.", '']
    return '\n'.join(text)


async def run(args, work):
    runs = []
    clip, minute = bench.source_media(work, args)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(executable_path=args.chromium)
        for name, revision, settings in args.version:
            version = bench.export(name, revision, settings, work)
            storage, log = work / f'dados-{name}', args.report / 'logs' / name
            storage.mkdir()
            log.mkdir(parents=True)
            bench.seed(storage, minute)
            with bench.services(version, storage, clip, args, log) as service:
                runs.append(await session(browser, pw, version, service['url'], args))
        await browser.close()
    (args.report / 'resultado.json').write_text(json.dumps(runs, ensure_ascii=False, indent=1))
    (args.report / 'relatorio.md').write_text(markdown(runs, args))
    print(markdown(runs, args))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', type=bench.version_argument, action='append', help='nome=commit; "." é a pasta atual')
    parser.add_argument('--encoder', choices=('cpu', 'vaapi'), default='cpu')
    parser.add_argument('--play', type=int, default=40)
    parser.add_argument('--chromium')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.version = args.version or [('referencia', '12f6a5e', {}), ('atual', 'HEAD', {})]
    # The rest of what the shared environment expects.
    vars(args).update(size='1920x1080', bitrate_mbps=6, r2_test=False, recording=False, fast_delivery_mbps=0, network='livre', cpu_slowdown=1, shared_ip=False)
    args.report.mkdir(parents=True)
    args.report = args.report.resolve()
    with tempfile.TemporaryDirectory(prefix='rejogada-requisicoes-') as folder:
        asyncio.run(run(args, Path(folder)))


if __name__ == '__main__':
    sys.exit(main())
