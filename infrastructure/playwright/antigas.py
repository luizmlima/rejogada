#!/usr/bin/env python3
"""Recordings between 24 and 48 hours in the browser. Isolated, synthetic, no real payment.

aviso: the quiet notice, on phone and desktop, without blocking or extra requests.
virada: the page stays open while the recording completes 48 hours.
"""
import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import traceback
from urllib.parse import urlsplit

import homologar as suite
from playwright.sync_api import expect, sync_playwright

NOTICE = ('Gravação anterior a 24 horas. O carregamento de alguns trechos poderá demorar um pouco mais. '
          'Você pode selecionar e comprar suas jogadas normalmente.')


def fixture(storage, ages, minutes=60):
    """One hour per age, the newest first in the page."""
    source = storage / 'minute.ts'
    source.parent.mkdir(parents=True)
    suite.subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=854x480:r=30', '-t', '60', '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-g', '60', '-bf', '0',
                          '-pix_fmt', 'yuv420p', '-f', 'mpegts', str(source)], check=True, timeout=60)
    hour = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    for index, age in enumerate(ages):
        start = hour - timedelta(hours=age)
        session = storage / 'recordings' / 'court01' / start.date().isoformat() / f'{start:%Y%m%dT%H%M%S.%fZ}-{index:08d}'
        session.mkdir(parents=True)
        for i in range(minutes):
            shutil.copyfile(source, session / f'{i:06d}.ts')
        (session / 'segments.csv').write_text(''.join(f'{i:06d}.ts,{i * 60},{(i + 1) * 60}\n' for i in range(minutes)))
    source.unlink()


def ready(page):
    suite.wait_media_property(page, page.locator('.replayPlayer video'), '(v) => v.readyState >= 2')


def choose(page, last=False):
    """The only hour of the oldest or newest day on the page."""
    find = page.locator('.steps').get_by_role('button', name='Encontrar', exact=True)
    if find.is_visible():
        find.click()
    days = page.locator('.days button')
    (days.last if last else days.first).click()
    hours = page.locator('.hours button')
    (hours.first if last else hours.last).click()
    ready(page)


def notice(page, base, report, name):
    asked = []
    page.on('request', lambda r: asked.append(urlsplit(r.url).path) if '/api/' in r.url else None)
    page.on('dialog', lambda d: asked.append('dialog'))
    page.goto(base + '/')
    page.locator('.days button').first.wait_for()
    choose(page)
    expect(page.locator('.ageNotice')).to_have_count(0)  # recent recording
    choose(page, last=True)
    expect(page.locator('.ageNotice')).to_have_text([NOTICE])
    # The first cut and the purchase need no confirmation of any kind.
    page.wait_for_timeout(1500)
    page.screenshot(path=report / f'{name}-aviso.png')
    quiet = len(asked)
    page.wait_for_timeout(7000)
    assert len(asked) == quiet, f'O aviso gerou requisições: {asked[quiet:]}'
    begin = page.get_by_role('button', name='Começar recorte')
    expect(begin).to_be_in_viewport(ratio=1)
    begin.click()
    page.get_by_role('button', name=re.compile('^Adicionar jogada')).click()
    expect(page.locator('.price').or_(page.locator('.mobileCartInfo strong')).first).to_have_text(re.compile(r'R\$\s*2,50'))
    assert 'dialog' not in asked


def turn(page, other, base, report):
    """`page` ordered in time; `other` only had the cut in its cart."""
    for tab in (page, other):
        tab.goto(base + '/')
        tab.locator('.days button').first.wait_for()
        opened = time.time()
        choose(tab, last=True)
        # The oldest hour opens for everybody, with a deadline in plain words.
        expect(tab.locator('.ageNotice').last).to_have_text('Ela está saindo do site. Faça seu pedido o quanto antes.')
        tab.get_by_role('button', name='Começar recorte').click()
        tab.get_by_role('button', name=re.compile('^Adicionar jogada')).click()
        tab.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
        expect(tab.locator('.price')).to_have_text(re.compile(r'R\$\s*2,50'))
    submit = page.locator('#arena-checkout-form button[type=submit]')
    submit.click()
    pay = page.get_by_role('button', name='Simular pagamento')
    expect(pay).to_be_visible()
    other.screenshot(path=report / 'virada-antes.png')
    page.wait_for_timeout(max(0, 1000 * (opened + 92 - time.time())))  # past the 48 hours of the first block
    # Order made in time: paid and delivered after the recording left the site.
    pay.click()
    expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=120000)
    with page.expect_download() as download:
        page.locator('a.nativeDownload').first.click()
    assert Path(download.value.path()).stat().st_size > 10000
    page.screenshot(path=report / 'virada-pedido-anterior.png')
    # Cart without an order: refused with a plain explanation, no charge.
    other.locator('#arena-checkout-form button[type=submit]').click()
    expect(other.locator('.purchase [role=alert]').first).to_contain_text('não está disponível')
    expect(other.get_by_role('button', name='Simular pagamento')).to_have_count(0)
    other.screenshot(path=report / 'virada-carrinho-sem-pedido.png')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--part', choices=('aviso', 'virada'), help='Só uma parte, para rodar lado a lado')
    parser.add_argument('--chromium')
    parser.add_argument('--dist', type=Path, default=suite.ROOT / 'frontend' / 'dist')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    failed = False
    for part in [args.part] if args.part else ('aviso', 'virada'):
        with tempfile.TemporaryDirectory(prefix='rejogada-antigas-') as tmp, sync_playwright() as p:
            storage = Path(tmp) / 'storage'
            # 48 hours ago is inside this hour, so its beginning is leaving right now.
            fixture(storage, (2, 30) if part == 'aviso' else (2, 48), 60)
            browser = p.chromium.launch(executable_path=args.chromium) if args.chromium else p.chromium.launch()
            phone = {**p.devices['Pixel 7'], 'locale': 'pt-BR'}
            desktop = {'viewport': {'width': 1440, 'height': 900}, 'device_scale_factor': 2, 'locale': 'pt-BR'}
            with suite.server(storage, args.dist) as base:
                for name, options in (('celular', phone), ('desktop', desktop)) if part == 'aviso' else (('celular', phone),):
                    contexts = [browser.new_context(**options, accept_downloads=True) for _ in range(1 + (part == 'virada'))]
                    pages = []
                    for context in contexts:
                        suite.no_external_requests(context, base)
                        pages.append(context.new_page())
                    try:
                        notice(pages[0], base, args.report, name) if part == 'aviso' else turn(*pages, base, args.report)
                        print(f'OK {part}-{name}', flush=True)
                    except Exception:
                        failed = True
                        traceback.print_exc()
                        for i, page in enumerate(pages):
                            page.screenshot(path=args.report / f'falha-{part}-{name}-{i}.png')
                    for context in contexts:
                        context.close()
            browser.close()
    return failed


if __name__ == '__main__':
    sys.exit(main())
