#!/usr/bin/env python3
"""Isolated checks of the cut handles and the timeline pictures.

Every synthetic frame carries its own number, so the picture in the player is compared
with the exact frame of the recording. Never connects to the running arena.
"""
import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from urllib.parse import urlsplit

import homologar as suite
from playwright.sync_api import expect, sync_playwright

BITS = 11
READ = """() => {
  const video = document.querySelector('.replayPlayer video'), width = video.videoWidth, height = video.videoHeight;
  const canvas = Object.assign(document.createElement('canvas'), {width, height}), draw = canvas.getContext('2d');
  draw.drawImage(video, 0, 0);
  const bit = i => { const p = draw.getImageData((i + .5) * width / 11, height * .08, 1, 1).data; return p[1] > 110 ? 1 << i : 0; };
  return {frame: Array.from({length: 11}, (_, i) => bit(i)).reduce((a, b) => a + b), time: video.currentTime, paused: video.paused, seeking: video.seeking,
          buffered: Array.from({length: video.buffered.length}, (_, i) => [video.buffered.start(i), video.buffered.end(i)])};
}"""


def numbered(path):
    marks = ','.join(f"drawbox=x={i * 80}:y=0:w=80:h=100:c=white:t=fill:enable='mod(floor(n/{2 ** i})\\,2)'" for i in range(BITS))
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', f'color=c=0x204030:s=880x496:r=30,{marks},drawtext=text=%{{pts}}:fontsize=90:fontcolor=white:x=40:y=300',
                    '-t', '60', '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-g', '60', '-bf', '0', '-pix_fmt', 'yuv420p', '-f', 'mpegts', str(path)], check=True, timeout=90)


def fixture(storage):
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    session = storage / 'recordings' / 'court01' / start.date().isoformat() / f'{start:%Y%m%dT%H%M%S.%fZ}-12345678'
    session.mkdir(parents=True)
    numbered(session / '000000.ts')
    for i in range(1, 60):
        shutil.copyfile(session / '000000.ts', session / f'{i:06d}.ts')
    (session / 'segments.csv').write_text(''.join(f'{i:06d}.ts,{i * 60},{(i + 1) * 60}\n' for i in range(60)))


def watch(page):
    seen = {'blocks': [], 'filmstrip': [], 'other': [], 'errors': []}
    def request(r):
        path = urlsplit(r.url).path
        if path.endswith('/preview'):
            seen['blocks'].append(int(datetime.fromisoformat(r.post_data_json['start']).timestamp()) % 3600)
        elif '/filmstrip/' in path:
            seen['filmstrip'].append(path)
        elif re.search(r'/api/courts/[^/]+/(?!recordings)', path):
            seen['other'].append(path)
    page.on('request', request)
    page.on('pageerror', lambda e: seen['errors'].append(str(e)))
    page.on('console', lambda m: seen['errors'].append(m.text) if m.type == 'error' and 'Content Security' in m.text else None)
    return seen


def shows(page, second, *, before=False):
    """The paused player shows precisely this second of the recording."""
    want = (second * 30 - before) % 1800
    for _ in range(300):
        state = page.evaluate(READ)
        if state['frame'] == want and state['paused'] and not state['seeking']:
            return state
        page.wait_for_timeout(50)
    raise AssertionError(f'Esperado o quadro {want} ({second} s): {state}')


def grab(page, name):
    handle = page.get_by_role('slider', name=name)
    box = handle.bounding_box()
    x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    return handle, x, y


def summary(page, length, price):
    expect(page.locator('.selectionSummary strong').first).to_have_text(length)
    expect(page.locator('.selectionSummary b')).to_have_text(re.compile(r'R\$\s*' + re.escape(price)))


def handles(page, base, report):
    seen = watch(page)
    suite.open_site(page, base)
    video = page.locator('.replayPlayer video')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    # Pictures arrive after the first video block, once per unit, without extra video.
    expect(page.locator('.editorTile').first).to_be_visible(timeout=20000)
    page.wait_for_timeout(600)
    assert 1 <= len(seen['filmstrip']) == len(set(seen['filmstrip'])) <= 2, seen['filmstrip']
    assert seen['blocks'] == [0], seen['blocks']
    page.screenshot(path=report / 'miniaturas.png')
    suite.start_cut(page)
    # Inside the loaded block: the player follows from memory, no request at all.
    end, x, y = grab(page, 'Fim da jogada')
    page.mouse.move(x - 50, y, steps=6)
    summary(page, '0:20', '1,67')
    shows(page, 20, before=True)
    page.mouse.move(x - 100, y, steps=6)
    page.mouse.up()
    summary(page, '0:10', '0,83')
    shows(page, 10, before=True)
    start, x, y = grab(page, 'Início da jogada')
    page.mouse.move(x + 20, y, steps=4)
    page.mouse.up()
    summary(page, '0:06', '0,50')
    shows(page, 4)
    # The very end of the loaded video must not leave the player seeking forever.
    end, x, y = grab(page, 'Fim da jogada')
    page.mouse.move(x + 100, y, steps=5)
    page.mouse.up()
    page.wait_for_timeout(1500)
    state = page.evaluate(READ)
    assert not state['seeking'] and 895 <= state['frame'] <= 899, state
    assert seen['blocks'] == [0], seen['blocks']
    # Beyond it: nothing until the finger leaves, not even when it rests.
    end, x, y = grab(page, 'Fim da jogada')
    for step in range(1, 11):
        page.mouse.move(x + 8 * step, y)
        page.wait_for_timeout(30)
    assert seen['blocks'] == [0], 'O arraste contínuo pediu vídeo.'
    summary(page, '0:42', '3,50')
    expect(page.locator('.dragTime')).to_be_visible()
    page.wait_for_timeout(1000)
    assert seen['blocks'] == [0], 'O dedo parado pediu vídeo antes de soltar.'
    page.screenshot(path=report / 'arraste.png')
    page.mouse.move(x + 100, y)
    page.mouse.up()
    shows(page, 50, before=True)
    page.screenshot(path=report / 'alca-solta.png')
    summary(page, '0:46', '3,83')
    # Any other position of these blocks is already here.
    for key, second in (('ArrowLeft', 49), ('ArrowRight', 50), ('Shift+ArrowRight', 55)):
        end.press(key)
        shows(page, second, before=True)
    assert seen['blocks'] == [0, 30], seen['blocks']
    # Paused means paused: nothing else is fetched.
    page.wait_for_timeout(1500)
    assert seen['blocks'] == [0, 30], seen['blocks']
    # Play runs the whole cut, from its beginning to its end, with the same blocks.
    page.evaluate("""() => {const v = document.querySelector('.replayPlayer video'); window.first = null;
      v.addEventListener('playing', () => {window.first ??= v.currentTime;});}""")
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    suite.wait_media_property(page, video, '(v) => !v.paused && v.currentTime > 4.2 && v.currentTime < 12')
    assert 3.9 <= page.evaluate('window.first') <= 4.6, page.evaluate('window.first')
    video.evaluate('(v) => {v.currentTime = 54.3;}')
    suite.wait_media_property(page, video, '(v) => v.paused && v.currentTime >= 54.8', timeout=15000)
    assert seen['blocks'] == [0, 30], seen['blocks']
    # The first answer is late and another point is chosen meanwhile: one download
    # at a time, and the last released point wins.
    late = []
    def delay(route):
        late.append(route)
        if len(late) > 1:
            route.continue_()
    page.route('**/preview', delay)
    end, x, y = grab(page, 'Fim da jogada')
    for offset in (50, 200, 230, 60):
        page.mouse.move(min(x + offset, 370), y)
        page.wait_for_timeout(500)
    assert seen['blocks'] == [0, 30], f'Busca durante o arraste: {seen["blocks"]}'
    page.mouse.up()
    for _ in range(60):
        if late:
            break
        page.wait_for_timeout(50)
    assert len(seen['blocks']) == 3, seen['blocks']
    end, x, y = grab(page, 'Fim da jogada')
    page.mouse.move(x - 60, y, steps=4)
    assert len(seen['blocks']) == 3, seen['blocks']
    page.mouse.up()
    where = int(end.get_attribute('aria-valuenow'))
    try:
        late[0].continue_()
    except Exception:
        pass  # already cancelled by the page
    shows(page, where, before=True)
    page.wait_for_timeout(700)
    shows(page, where, before=True)
    page.unroute('**/preview')
    assert len(seen['blocks']) <= 4, seen['blocks']
    # Play before the block of the handle arrives: the cut starts all the same.
    page.route('**/preview', lambda route: (page.wait_for_timeout(1500), route.continue_()))
    end, x, y = grab(page, 'Fim da jogada')
    page.mouse.move(370, y)
    page.wait_for_timeout(1200)
    page.mouse.up()
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    suite.wait_media_property(page, video, '(v) => !v.paused && v.currentTime > 4.1 && v.currentTime < 14', timeout=20000)
    page.unroute('**/preview')
    page.get_by_role('button', name='Pausar', exact=True).click()
    # Quick turns between both handles; the last one wins and memory stays bounded.
    for name in ('Fim da jogada', 'Início da jogada') * 3:
        _, x, y = grab(page, name)
        for step in range(12):
            page.mouse.move(min(370, max(40, x + (15 if step % 2 else -10) + step)), y)
        page.mouse.move(max(40, x - 5), y)
        page.mouse.up()
    state = shows(page, int(start.get_attribute('aria-valuenow')))
    assert sum(b - a for a, b in state['buffered']) <= 121, state['buffered']
    assert not seen['other'], seen['other']
    assert not seen['errors'], seen['errors']


def distant(page, base, report):
    """Jumps, scrolling and closing: pictures are reused and downloads are bounded."""
    seen = watch(page)
    suite.open_site(page, base)
    video = page.locator('.replayPlayer video')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    expect(page.locator('.editorTile').first).to_be_visible(timeout=20000)
    seek = page.get_by_role('slider', name='Buscar horário na gravação')
    seek.press('End')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2 && v.currentTime > 3590', timeout=60000)
    page.wait_for_timeout(1200)
    seen_part = page.evaluate("""() => {const box = q => document.querySelector(q).getBoundingClientRect(), strip = box('.editorScroll'), head = box('.editorPlayhead');
      const last = Math.max(...[...document.querySelectorAll('.editorTile')].map(t => t.getBoundingClientRect().right));
      return {head: head.left - strip.left, width: strip.width, covered: last - strip.left, end: box('.editorRail').right - strip.left};}""")
    assert 0 <= seen_part['head'] <= seen_part['width'], f'Posição fora da faixa visível: {seen_part}'
    assert seen_part['covered'] >= min(seen_part['width'], seen_part['end']) - 2, f'Faixa visível sem miniaturas: {seen_part}'
    # A fast fling across the hour does not ask for what only passed by.
    before = len(seen['filmstrip'])
    page.evaluate("""() => new Promise(done => {const el = document.querySelector('.editorScroll'); let n = 0;
      const step = () => {el.scrollLeft = el.scrollWidth * (1 - ++n / 40); n < 40 ? setTimeout(step, 16) : done();}; step();})""")
    page.wait_for_timeout(1500)
    assert len(seen['filmstrip']) - before <= 6, seen['filmstrip'][before:]
    assert len(seen['filmstrip']) == len(set(seen['filmstrip'])), seen['filmstrip']
    count = len(seen['filmstrip'])
    # Changing the court and back mounts another player: the pictures stay.
    page.locator('.courts .court').nth(1).click()
    expect(video).to_have_count(0)
    page.locator('.courts .court').nth(0).click()
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    expect(page.locator('.editorTile').first).to_be_visible(timeout=20000)
    page.wait_for_timeout(500)
    assert len(seen['filmstrip']) == count, seen['filmstrip'][count:]
    page.screenshot(path=report / 'desktop.png')
    # Without pictures the editor keeps working with the plain ruler.
    page.route('**/filmstrip/**', lambda route: route.fulfill(status=503, body='{}'))
    page.reload()
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    suite.start_cut(page)
    end, x, y = grab(page, 'Fim da jogada')
    page.mouse.move(x + 100, y, steps=5)
    page.mouse.up()
    expect(end).to_have_attribute('aria-valuenow', '50')
    page.wait_for_timeout(500)
    expect(page.locator('.cutter [role=alert]')).to_have_count(0)
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    suite.wait_media_property(page, video, '(v) => !v.paused && v.currentTime > .1 && v.currentTime < 8')
    assert not seen['errors'], seen['errors']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--dist', type=Path, default=suite.ROOT / 'frontend' / 'dist')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    failed = False
    with tempfile.TemporaryDirectory(prefix='rejogada-alcas-') as tmp, sync_playwright() as p:
        storage = Path(tmp) / 'storage'
        fixture(storage)
        browser = p.chromium.launch(executable_path=args.chromium) if args.chromium else p.chromium.launch()
        with suite.server(storage, args.dist) as base:
            for name, case, options in (('celular', handles, p.devices['Pixel 7']), ('desktop', distant, {'viewport': {'width': 1440, 'height': 900}})):
                context = browser.new_context(**options, locale='pt-BR', timezone_id='America/Fortaleza')
                suite.no_external_requests(context, base)
                page = context.new_page()
                try:
                    case(page, base, args.report)
                    print(f'OK alcas-{name}', flush=True)
                except Exception:
                    failed = True
                    traceback.print_exc()
                    page.screenshot(path=args.report / f'falha-{name}.png')
                context.close()
        browser.close()
    return failed


if __name__ == '__main__':
    sys.exit(main())
