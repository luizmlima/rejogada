#!/usr/bin/env python3
"""Isolated check of an hour still being recorded: the list and the open editor grow with
it, minute by minute, without moving the cut, the player or what is already loaded.

The recording is synthetic and grows when the test says so. Waits for the real interval of
the site: each part takes about a minute and a half, and they can run side by side. Never connects to the running arena.
"""
import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from urllib.parse import urlsplit

import alcas
import homologar as suite
from playwright.sync_api import expect, sync_playwright

HIDDEN = "on => { Object.defineProperty(document, 'hidden', {value: on, configurable: true}); document.dispatchEvent(new Event('visibilitychange')); }"
ROUND = 75000  # one look (60 s at most) and the answer


class Camera:
    def __init__(self, storage, source, court, begun):
        self.source, self.minutes = source, 0
        self.folder = storage / 'recordings' / court / begun.date().isoformat() / f'{begun:%Y%m%dT%H%M%S.%fZ}-12345678'
        self.folder.mkdir(parents=True)

    def record(self, minutes):
        for i in range(self.minutes, self.minutes + minutes):
            shutil.copyfile(self.source, self.folder / f'{i:06d}.ts')
            with (self.folder / 'segments.csv').open('a') as rows:
                rows.write(f'{i:06d}.ts,{i * 60},{(i + 1) * 60}\n')
        self.minutes += minutes


def hour_with(minutes):
    """A clock hour whose first minutes may have just been recorded, whatever the time now."""
    now = datetime.now(UTC)
    hour = now.replace(minute=0, second=0, microsecond=0)
    if now - hour >= timedelta(minutes=minutes + 9):
        hour += timedelta(hours=1)
    # At midnight the next hour belongs to another day of the list.
    return hour + timedelta(hours=1) if (hour - timedelta(hours=3)).hour == 23 else hour


def watch(page):
    seen = {'lists': [], 'previews': [], 'quotes': 0, 'errors': []}

    def request(r):
        path = urlsplit(r.url).path
        if path.endswith('/recordings'):
            seen['lists'].append(time.monotonic())
        elif path.endswith('/preview'):
            seen['previews'].append(r.post_data_json)
        elif path.endswith('/quote'):
            seen['quotes'] += 1
    page.on('request', request)
    page.on('pageerror', lambda e: seen['errors'].append(str(e)))
    return seen


def parts(page):
    """The hours listed, the position in the whole recording and the player."""
    return (page.get_by_role('group', name='Horário').get_by_role('button'),
            page.get_by_role('slider', name='Buscar horário na gravação'), page.locator('.replayPlayer video'))


def until_minute(minute):
    return re.compile(f'{minute:02d}$')


def last_half_minute(page, rail, video):
    """Opens the end of what was recorded so far and cuts its last 30 seconds."""
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    rail.focus()
    rail.press('End')
    suite.start_cut(page)
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2 && !v.seeking && v.currentTime > 860')
    return page.get_by_role('slider', name='Fim da jogada')


def growing(page, base, storage, source, phone, report, seen):
    """18:15: the play is found, cut and added; the minutes that follow only add to it."""
    hour, (hours, rail, video) = hour_with(15), parts(page)
    camera = Camera(storage, source, 'court01', hour)
    camera.record(15)
    page.goto(f'{base}/?court=court01')
    if not phone:  # on a phone the only recording opens by itself after the QR code
        expect(hours).to_have_count(1)
        expect(hours.first).to_contain_text(f'{(hour - timedelta(hours=3)).hour}h')
        expect(hours.first).to_contain_text(until_minute(15))
    # Nothing after the last recorded minute can be reached.
    expect(rail).to_have_attribute('max', '900')
    expect(page.get_by_role('button', name=re.compile('hora completa'))).to_have_count(0)
    handle = last_half_minute(page, rail, video)
    handle.focus()
    handle.press('ArrowRight')
    expect(handle).to_have_attribute('aria-valuenow', '900')
    page.get_by_role('button', name='Adicionar jogada').click()
    expect(page.get_by_role('button', name='✓ Jogada adicionada')).to_be_visible()
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2 && !v.seeking && v.currentTime > 899')
    page.wait_for_timeout(1000)
    page.screenshot(path=report / '1-antes.png')
    state = """() => { const v = document.querySelector('.replayPlayer video'), s = document.querySelector('.editorScroll');
        return {same: v.dataset.mark ?? (v.dataset.mark = 'same'), src: v.currentSrc, time: v.currentTime, scroll: Math.round(s.scrollLeft)}; }"""
    before, asked, quotes = page.evaluate(state), len(seen['previews']), seen['quotes']
    camera.record(1)
    expect(rail).to_have_attribute('max', '960', timeout=ROUND)
    assert page.evaluate("() => document.querySelector('.replayPlayer video').dataset.mark") == 'same', 'O player foi trocado.'
    after = page.evaluate(state)
    assert after == before, (before, after)
    assert len(seen['previews']) == asked and seen['quotes'] == quotes, 'Crescer não pede vídeo nem preço.'
    expect(page.get_by_role('slider', name='Início da jogada')).to_have_attribute('aria-valuenow', '870')
    expect(handle).to_have_attribute('aria-valuenow', '900')
    page.screenshot(path=report / '2-depois.png')
    # The cut reaches what was recorded after it was made, and plays across.
    handle.focus()
    for _ in range(4):
        handle.press('Shift+ArrowRight')
    expect(handle).to_have_attribute('aria-valuenow', '920')
    page.get_by_role('button', name='Salvar jogada 1').click()
    page.wait_for_timeout(600)
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    suite.wait_media_property(page, video, '(v) => v.currentTime > 901 && !v.paused', timeout=60000)
    page.get_by_role('button', name='Pausar', exact=True).click()
    assert all(datetime.fromisoformat(p['end']) <= hour + timedelta(minutes=16) for p in seen['previews']), 'Pediu vídeo do futuro.'


def held(page, base, storage, source, phone, report, seen):
    """Nothing changes size under a finger. The last block was cut short by the end of the
    recording: what follows is asked as the whole block, the one prepared for everybody."""
    hour, (hours, rail, video) = hour_with(15), parts(page)
    camera = Camera(storage, source, 'court01', hour + timedelta(seconds=10))
    camera.record(14)  # 840 seconds: a whole block; then a minute of 47 seconds
    shutil.copyfile(source, camera.folder / '000014.ts')
    with (camera.folder / 'segments.csv').open('a') as rows:
        rows.write('000014.ts,840,887\n')
    page.goto(f'{base}/?court=court01')
    expect(rail).to_have_attribute('max', '887')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    rail.focus()
    rail.press('End')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2 && !v.seeking && v.currentTime > 870')
    suite.start_cut(page)
    page.wait_for_timeout(800)
    _, x, y = alcas.grab(page, 'Início da jogada')
    page.mouse.move(x + 10, y, steps=2)
    with (camera.folder / 'segments.csv').open('a') as rows:
        shutil.copyfile(source, camera.folder / '000015.ts')
        rows.write('000015.ts,887,947\n')
    asked = len(seen['lists'])
    alcas.until(page, lambda: len(seen['lists']) > asked, 'A lista não foi consultada.', tries=ROUND // 50)
    page.wait_for_timeout(1500)
    expect(rail).to_have_attribute('max', '887')
    page.mouse.up()
    expect(rail).to_have_attribute('max', '947')
    page.get_by_role('button', name='Descartar recorte').click()
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    suite.wait_media_property(page, video, '(v) => v.currentTime > 889 && !v.paused', timeout=60000)
    begun = hour + timedelta(seconds=10)
    blocks = [tuple(round((datetime.fromisoformat(p[k]) - begun).total_seconds()) for k in ('start', 'end')) for p in seen['previews']]
    assert (870, 900) in blocks and (887, 900) not in blocks, blocks


def quiet(page, base, storage, source, phone, report, seen):
    """No list is asked for while paying or with the page hidden; coming back asks at once.
    After an interruption what was recorded stays, and the gap is not for sale."""
    hour, (hours, rail, video) = hour_with(15), parts(page)
    Camera(storage, source, 'court01', hour).record(15)
    page.goto(f'{base}/?court=court01')
    last_half_minute(page, rail, video)
    page.get_by_role('button', name='Adicionar jogada').click()
    if phone:
        page.get_by_role('button', name='Continuar').click()
        expect(page.get_by_role('heading', name='Sua compra')).to_be_visible()
    else:
        page.evaluate(HIDDEN, True)
    page.wait_for_timeout(1000)
    asked = len(seen['lists'])
    page.wait_for_timeout(62000)
    assert len(seen['lists']) == asked, 'Consultou a lista sem precisar.'
    Camera(storage, source, 'court01', hour + timedelta(minutes=18)).record(2)
    if phone:
        page.get_by_role('button', name='Encontrar').click()
    else:
        page.evaluate(HIDDEN, False)
    expect(hours).to_have_count(2, timeout=5000)
    expect(hours.nth(0)).to_contain_text(until_minute(15))
    expect(hours.nth(1)).to_contain_text(until_minute(20))
    page.screenshot(path=report / '3-interrupcao.png')


def ended(page, base, storage, source, phone, report, seen):
    """A recording that has ended is not asked for periodically; returning to the page is one look."""
    hour = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    Camera(storage, source, 'court01', hour).record(3)
    page.goto(f'{base}/?court=court01')
    suite.wait_media_property(page, parts(page)[2], '(v) => v.readyState >= 2')
    page.wait_for_timeout(65000)
    assert len(seen['lists']) == 1, 'Consultou uma gravação encerrada.'
    for hidden in (True, False, True, False):
        page.evaluate(HIDDEN, hidden)
    page.wait_for_timeout(2000)
    assert len(seen['lists']) == 2, seen['lists']


def turning(page, base, storage, source, phone, report, seen):
    """Only when the hour ends it can be bought whole, and the next one begins."""
    hour, (hours, rail, video) = hour_with(59), parts(page)
    camera = Camera(storage, source, 'court01', hour)
    camera.record(59)
    page.goto(f'{base}/?court=court01')
    expect(rail).to_have_attribute('max', '3540')
    whole = page.get_by_role('button', name=re.compile('Levar a hora completa'))
    expect(whole).to_have_count(0)
    camera.record(2)
    expect(whole).to_be_visible(timeout=ROUND)
    expect(rail).to_have_attribute('max', '3600')
    page.screenshot(path=report / '4-hora-completa.png')
    whole.click()
    expect(page.get_by_text('✓ Hora completa na sua compra')).to_be_visible()
    if phone:
        page.get_by_role('button', name='Encontrar').click()
    expect(hours).to_have_count(2)
    expect(hours.nth(1)).to_contain_text(until_minute(1))
    page.screenshot(path=report / '5-hora-seguinte.png')


PARTS = {'cresce': growing, 'dedo': held, 'pausa': quiet, 'encerrada': ended, 'virada': turning}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--device', choices=['celular', 'computador'], required=True)
    parser.add_argument('--part', choices=PARTS, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    phone = args.device == 'celular'
    with tempfile.TemporaryDirectory(prefix='rejogada-andamento-') as tmp, sync_playwright() as p:
        storage, source = Path(tmp) / 'storage', Path(tmp) / 'minuto.ts'
        storage.mkdir()
        alcas.numbered(source)
        browser = p.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))
        with suite.server(storage, suite.ROOT / 'frontend' / 'dist') as base:
            context = browser.new_context(**(p.devices['Pixel 7'] if phone else {'viewport': {'width': 1440, 'height': 900}}), locale='pt-BR', timezone_id='America/Fortaleza')
            suite.no_external_requests(context, base)
            page = context.new_page()
            try:
                seen = watch(page)
                PARTS[args.part](page, base, storage, source, phone, args.report, seen)
                gaps = [round(b - a) for a, b in zip(seen['lists'], seen['lists'][1:])]
                assert min(gaps, default=60) >= 59 and not seen['errors'], (gaps, seen['errors'])
            except Exception:
                page.screenshot(path=args.report / 'falha.png')
                raise
            context.close()
        browser.close()
    print('OK andamento', args.device, args.part, 'intervalos entre consultas (s):', gaps)


if __name__ == '__main__':
    sys.exit(main())
