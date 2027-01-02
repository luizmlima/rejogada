#!/usr/bin/env python3
"""Recordings between 24 and 48 hours in the browser. Isolated, synthetic, no real payment.

aviso: the quiet notice, on phone and desktop, without blocking or extra requests.
virada: the page stays open while the recording completes 48 hours.
cheio: a crowded server asks to wait; the page explains and opens by itself.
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
    expect(page.locator('.editorTile').first).to_be_visible(timeout=30000)  # the last thing the page loads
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


def crowded(page, base, report, name):
    refused = []

    def busy(route):
        if len(refused) < 2:
            refused.append(time.monotonic())
            route.fulfill(status=503, headers={'Retry-After': '1'}, json={'detail': 'Server busy. Please retry.'})
        else:
            route.continue_()
    page.route('**/api/courts/court01/preview', busy)
    page.goto(base + '/?court=court01')  # one hour only: it opens by itself
    expect(page.get_by_text('Muita gente assistindo agora')).to_be_visible()
    page.wait_for_timeout(500)  # the overlay fades in
    page.screenshot(path=report / f'{name}-cheio.png')
    ready(page)  # nobody touched the page again
    expect(page.get_by_text('Muita gente assistindo agora')).to_have_count(0)
    assert len(refused) == 2 and refused[1] - refused[0] >= 4.9, 'As novas tentativas não esperaram'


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
    suite.fill_email(page)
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
    # Who arrives now, even with the same cart, has no proof of an earlier edit.
    cart = other.evaluate("sessionStorage.getItem('arena-replay.cart.v1:court01')")
    late = other.context.browser.new_context(viewport=other.viewport_size, locale='pt-BR')
    suite.no_external_requests(late, base)
    visitor = late.new_page()
    visitor.goto(base + '/')
    visitor.evaluate("cart => sessionStorage.setItem('arena-replay.cart.v1:court01', cart)", cart)
    visitor.reload()
    visitor.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
    expect(visitor.locator('.purchase').get_by_text('Esta gravação já saiu do site. Escolha outro horário.')).to_be_visible()
    expect(visitor.locator('#arena-checkout-form button[type=submit]')).to_be_disabled()
    expect(visitor.locator('.extraTime')).to_have_count(0)
    visitor.screenshot(path=report / 'virada-visitante-novo.png')
    late.close()
    # Who was editing sees the time left; reloading neither loses nor extends it.
    extra = other.locator('.purchase .extraTime')
    expect(extra).to_have_text(re.compile(r'Você ainda tem 1[1-5] minutos para fazer seu pedido, até \d\d:\d\d\.'))
    until = extra.inner_text()[-6:]
    other.screenshot(path=report / 'virada-tempo-extra-compra.png')
    other.locator('.steps').get_by_role('button', name='Cortar', exact=True).click()
    expect(other.locator('.replaySelection .extraTime')).to_have_text(re.compile(re.escape(until) + '$'))
    other.screenshot(path=report / 'virada-tempo-extra-editor.png')
    other.reload()
    other.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
    expect(extra).to_have_text(re.compile(re.escape(until) + '$'))
    expect(other.locator('.price')).to_have_text(re.compile(r'R\$\s*2,50'))
    suite.fill_email(other)
    other.locator('#arena-checkout-form button[type=submit]').click()
    expect(other.get_by_role('button', name='Simular pagamento')).to_be_visible()
    other.screenshot(path=report / 'virada-pedido-no-tempo-extra.png')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--part', choices=('aviso', 'virada', 'cheio'), help='Só uma parte, para rodar lado a lado')
    parser.add_argument('--chromium')
    parser.add_argument('--dist', type=Path, default=suite.ROOT / 'frontend' / 'dist')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    failed = False
    for part in [args.part] if args.part else ('aviso', 'virada', 'cheio'):
        with tempfile.TemporaryDirectory(prefix='rejogada-antigas-') as tmp, sync_playwright() as p:
            storage = Path(tmp) / 'storage'
            # 48 hours ago is inside this hour, so its beginning is leaving right now.
            fixture(storage, {'aviso': (2, 30), 'virada': (2, 48), 'cheio': (2,)}[part], 60)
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
                        turn(*pages, base, args.report) if part == 'virada' else {'aviso': notice, 'cheio': crowded}[part](pages[0], base, args.report, name)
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
