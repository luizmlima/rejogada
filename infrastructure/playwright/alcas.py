#!/usr/bin/env python3
"""Isolated checks of the cut handles and the timeline pictures.

Every synthetic frame carries its own number, so the picture in the player is compared
with the exact frame of the recording. Never connects to the running arena.
"""
import argparse
from datetime import UTC, datetime, timedelta
import json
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


def until(page, ready, message, tries=100):
    for _ in range(tries):
        if ready():
            return
        page.wait_for_timeout(50)
    raise AssertionError(message)


def hold(page, address):
    """Keeps the first request to this address until the test releases it; the others pass.
    Also returns every request the page cancelled, so that a test never has to guess."""
    held, cancelled = [], []
    page.on('requestfailed', lambda r: cancelled.append(r) if 'ABORTED' in (r.failure or '') else None)

    def keep(route):
        held.append(route)
        if len(held) > 1:
            route.continue_()
    page.route(address, keep)
    return held, cancelled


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
    late, cancelled = hold(page, '**/preview')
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
    # That download lost its purpose: the page itself must have cancelled it.
    until(page, lambda: late[0].request in cancelled, 'O pedido obsoleto não foi cancelado.')
    late[0].abort()
    shows(page, where, before=True)
    page.wait_for_timeout(700)
    shows(page, where, before=True)
    page.unroute('**/preview')
    assert len(seen['blocks']) <= 4, seen['blocks']
    # Play before the block of the handle arrives: the cut starts all the same.
    late, cancelled = hold(page, '**/preview')
    end, x, y = grab(page, 'Fim da jogada')
    page.mouse.move(370, y)
    page.wait_for_timeout(1200)
    page.mouse.up()
    until(page, lambda: late, 'A alça solta fora do trecho carregado não pediu vídeo.')
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    suite.wait_media_property(page, video, '(v) => !v.paused && v.currentTime > 4.1 && v.currentTime < 14', timeout=20000)
    # Still wanted: playing did not cancel it. Released before unroute, which
    # would otherwise let it go by itself and make this second release fail.
    assert late[0].request not in cancelled, 'A reprodução cancelou um bloco ainda necessário.'
    late[0].continue_()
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


def pausing(page, base, report):
    """Pausing to cut keeps the block already on its way, and only that one."""
    seen = watch(page)
    suite.open_site(page, base)
    video = page.locator('.replayPlayer video')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    play = page.get_by_role('button', name='Reproduzir', exact=True)
    pause = page.get_by_role('button', name='Pausar', exact=True)
    # Still being prepared on the server: pausing gives it up.
    asked, cancelled = hold(page, '**/preview')
    play.click()
    until(page, lambda: asked, 'A reprodução não adiantou o próximo bloco.')
    pause.click()
    until(page, lambda: asked[0].request in cancelled, 'A pausa não cancelou o pedido na fila.')
    asked[0].abort()
    page.unroute('**/preview')
    # Already coming: the pause keeps it and the handle uses it, without a second request.
    coming, cancelled = hold(page, '**/api/previews/**')
    before = len(seen['blocks'])
    play.click()
    until(page, lambda: coming, 'O próximo bloco não foi baixado.', 400)
    pause.click()
    page.wait_for_timeout(300)
    suite.start_cut(page)
    end, x, y = grab(page, 'Fim da jogada')
    page.mouse.move(x + 60, y, steps=4)
    page.mouse.up()
    expect(page.locator('.playerOverlay')).to_be_visible()
    assert not cancelled, 'A pausa jogou fora um bloco a caminho.'
    coming[0].continue_()
    shows(page, int(end.get_attribute('aria-valuenow')), before=True)
    page.wait_for_timeout(700)
    page.unroute('**/api/previews/**')
    assert seen['blocks'][before:] == [30], seen['blocks']
    # A distant jump still cancels the download it replaces.
    page.reload()
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    coming, cancelled = hold(page, '**/api/previews/**')
    play.click()
    until(page, lambda: coming, 'O próximo bloco não foi baixado.', 400)
    page.get_by_role('slider', name='Buscar horário na gravação').press('End')
    until(page, lambda: coming[0].request in cancelled, 'O salto não cancelou o bloco anterior.')
    coming[0].abort()
    page.unroute('**/api/previews/**')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2 && v.currentTime > 3590', timeout=60000)
    # Leaving in the middle of a block: what arrived is used at once, and the rest comes
    # from the same shared block, never from one made for this visitor.
    page.reload()
    asked = []
    page.on('request', lambda r: asked.append(r.post_data_json) if r.url.endswith('/preview') else None)
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2 && v.buffered.end(0) < 20')
    seek = page.get_by_role('slider', name='Buscar horário na gravação')
    seek.press('End')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2 && v.currentTime > 3590', timeout=60000)
    seek.press('Home')
    shows(page, 0)
    count = len(asked)
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    until(page, lambda: len(asked) > count, 'O restante do bloco não foi pedido.', 400)
    whole = [round(datetime.fromisoformat(r['start']).timestamp()) % 3600 for r in asked]
    assert whole[count] == 0 and all(s % 30 == 0 for s in whole), whole
    assert all((datetime.fromisoformat(r['end']) - datetime.fromisoformat(r['start'])).total_seconds() == 30 for r in asked), asked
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
    # A jump outside the cut asks for the whole clock block, the one everybody shares.
    seek.fill('1011')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2 && Math.abs(v.currentTime - 1011) < .2', timeout=60000)
    assert seen['blocks'][-1] == 990, seen['blocks']
    assert not seen['errors'], seen['errors']


MEASURE = """() => {
  const seen = window.seen = {requests: 0, bytes: 0};
  const fetching = window.fetch;
  window.fetch = async (...args) => {
    const path = new URL(args[0], location.href).pathname, r = await fetching(...args);
    if (path.endsWith('/preview')) { seen.requests++; seen.prepared ??= performance.now(); }
    if (path.startsWith('/api/previews/')) { seen.requests++; seen.headers ??= performance.now();
      const clone = r.clone(); clone.arrayBuffer().then(b => { seen.bytes += b.byteLength; seen.complete ??= performance.now(); }); }
    return r;
  };
  const look = () => { const v = document.querySelector('.replayPlayer video');
    if (v && v.readyState >= 2 && v.videoWidth) { seen.frame ??= performance.now(); }
    if (v && !v.paused && v.currentTime > seen.from + .05) seen.playing ??= performance.now();
    requestAnimationFrame(look); };
  seen.from = 0; look();
}"""


def progressive(page, base, report):
    """The first frame does not wait for the block; the block is downloaded once.
    Also measures an earlier version: --dist <its build> --only progressivo --measure."""
    page.add_init_script(f'({MEASURE})()')
    rows = []
    for name in ('sem cache', 'em cache'):
        if rows:
            page.reload()
        else:
            suite.open_site(page, base)
        play = page.get_by_role('button', name='Reproduzir', exact=True)
        play.click()
        until(page, lambda: page.evaluate('!!window.seen.playing && !!window.seen.complete'), 'O vídeo não começou.', 500)
        if MEASURING:
            page.get_by_role('button', name='Pausar', exact=True).click()
        m = page.evaluate('window.seen')
        rows.append({'case': name, 'server_ms': round(m['prepared']), **{k + '_after_server_ms': round(m[k] - m['prepared']) for k in ('headers', 'frame', 'playing', 'complete')}, 'bytes_first_block': m['bytes']})
        print(rows[-1], flush=True)
    (report / 'carregamento.json').write_text(json.dumps(rows, indent=2))
    if MEASURING:
        return
    for row in rows:
        assert row['frame_after_server_ms'] < row['complete_after_server_ms'] / 2, row
        assert row['playing_after_server_ms'] < row['complete_after_server_ms'] / 2, row
    # While the rest arrives, a cut inside what is here is exact, with no new request.
    seen = watch(page)
    page.reload()
    suite.wait_media_property(page, page.locator('.replayPlayer video'), '(v) => v.readyState >= 2')
    suite.start_cut(page)
    page.get_by_role('slider', name='Início da jogada').press('Shift+ArrowRight')
    shows(page, 5)
    # The end of the cut is still on its way: it is shown as soon as it arrives.
    page.get_by_role('slider', name='Fim da jogada').press('ArrowLeft')
    shows(page, 29, before=True)
    assert seen['blocks'] == [0], seen['blocks']
    assert not seen['errors'], seen['errors']


def total(page, text):
    place = page.locator('.mobileCartBar strong') if page.locator('.mobileCartBar').count() else page.locator('.price')
    expect(place).to_have_text(re.compile(r'R\$\s*' + re.escape(text)))


def several(page, base, report):
    """Plays are reviewed, changed and removed in the editor, from the loaded video."""
    seen = watch(page)
    suite.open_site(page, base)
    video = page.locator('.replayPlayer video')
    suite.wait_media_property(page, video, '(v) => v.readyState >= 2')
    seek = page.get_by_role('slider', name='Buscar horário na gravação')
    chips = page.locator('.playChips button')
    wide = page.viewport_size['width'] >= 1000

    def jump(at):
        before = page.evaluate(READ)['frame']
        seek.fill(str(at))
        # The last picture stays while the new one is on its way: never an empty player.
        states = [page.evaluate("() => {const v = document.querySelector('.replayPlayer video'); return v.readyState >= 2 && v.videoWidth > 0;}") for _ in range(10)]
        assert all(states), f'O player ficou sem imagem (antes: quadro {before}).'
        shows(page, at)
        whole(at)

    def whole(at):
        suite.wait_media_property(page, video, f'(v) => Array.from({{length: v.buffered.length}}, (_, i) => i).some(i => v.buffered.start(i) <= {at} && v.buffered.end(i) > {at} + 29.9)')

    whole(0)
    suite.start_cut(page)
    page.get_by_role('button', name='Adicionar jogada').click()
    expect(chips).to_have_count(1)
    total(page, '2,50')
    jump(600)
    page.get_by_role('button', name='Começar recorte').click()
    page.get_by_role('button', name='Adicionar jogada').click()
    jump(1200)
    page.get_by_role('button', name='Começar recorte').click()
    expect(chips).to_have_count(3)
    expect(chips.nth(2)).to_have_attribute('aria-pressed', 'true')
    page.screenshot(path=report / f'jogadas-corte-atual-{"desktop" if wide else "celular"}.png')
    assert seen['blocks'] == [0, 600, 1200], seen['blocks']
    # Back to the first play, changed, without leaving the editor or downloading again.
    chips.nth(0).click()
    shows(page, 0)
    page.get_by_role('slider', name='Início da jogada').press('Shift+ArrowRight')
    shows(page, 5)
    save = page.get_by_role('button', name='Salvar jogada 1')
    expect(save).to_be_enabled()
    page.screenshot(path=report / f'jogadas-editando-{"desktop" if wide else "celular"}.png')
    if wide:
        expect(page.locator('.checkoutSubmit')).to_be_disabled()
    page.get_by_role('button', name='Desfazer').click()
    shows(page, 0)
    total(page, '5,00')
    page.get_by_role('slider', name='Início da jogada').press('Shift+ArrowRight')
    save.click()
    total(page, '4,58')
    expect(chips.nth(0)).to_contain_text('0:25')
    # The change is kept when another play is opened without saving.
    chips.nth(1).click()
    shows(page, 600)
    page.get_by_role('slider', name='Início da jogada').press('Shift+ArrowRight')
    chips.nth(0).click()
    shows(page, 5)
    total(page, '4,17')
    expect(chips.nth(1)).to_contain_text('0:25')
    # And the cut that was under way comes back as it was.
    page.get_by_role('button', name='Voltar ao corte atual').click()
    shows(page, 1200)
    expect(page.locator('.selectionSummary')).to_contain_text('0:30')
    page.get_by_role('button', name='Adicionar jogada').click()
    total(page, '6,67')
    chips.nth(1).click()
    page.get_by_role('button', name='Excluir jogada 2').click()
    expect(chips).to_have_count(2)
    total(page, '4,58')
    assert seen['blocks'] == [0, 600, 1200], f'Alternar jogadas baixou vídeo de novo: {seen["blocks"]}'
    # An overlapping change is refused on the spot and never reaches the purchase.
    chips.nth(0).click()
    seek.fill('100')
    page.get_by_role('button', name='Começar recorte').click()
    start = page.get_by_role('slider', name='Início da jogada')
    for _ in range(15):
        start.press('Shift+ArrowLeft')
    expect(page.locator('#overlap-warning')).to_be_visible()
    expect(page.get_by_role('button', name='Adicionar jogada')).to_be_disabled()
    page.get_by_role('button', name='Descartar recorte').click()
    # Playing an earlier play starts at its beginning, from memory, and stops at its end.
    chips.nth(1).click()
    shows(page, 1200)
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    suite.wait_media_property(page, video, '(v) => !v.paused && v.currentTime > 1200.3 && v.currentTime < 1206')
    state = page.evaluate(READ)
    assert sum(b - a for a, b in state['buffered']) <= 151, state['buffered']
    if not wide:
        page.get_by_role('button', name='Continuar').click()
    expect(page.locator('.cartClip')).to_have_count(2)
    page.screenshot(path=report / f'jogadas-compra-{"desktop" if wide else "celular"}.png')
    assert not seen['errors'], seen['errors']


MEASURING = False


def main():
    global MEASURING
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--dist', type=Path, default=suite.ROOT / 'frontend' / 'dist')
    parser.add_argument('--only', choices=['celular', 'pausa', 'desktop', 'progressivo', 'jogadas', 'jogadas-desktop'], nargs='+', help='repete somente estes cenários')
    parser.add_argument('--measure', action='store_true', help='só mede o carregamento, sem exigir o resultado novo')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    MEASURING = args.measure
    args.report.mkdir(parents=True)
    failed = False
    with tempfile.TemporaryDirectory(prefix='rejogada-alcas-') as tmp, sync_playwright() as p:
        storage = Path(tmp) / 'storage'
        fixture(storage)
        browser = p.chromium.launch(executable_path=args.chromium) if args.chromium else p.chromium.launch()
        with suite.server(storage, args.dist) as base:
            cases = (('celular', handles, p.devices['Pixel 7']), ('pausa', pausing, p.devices['Pixel 7']), ('desktop', distant, {'viewport': {'width': 1440, 'height': 900}}),
                     ('progressivo', progressive, p.devices['Pixel 7']), ('jogadas', several, p.devices['Pixel 7']), ('jogadas-desktop', several, {'viewport': {'width': 1440, 'height': 900}}))
            for name, case, options in (c for c in cases if c[0] in (args.only or [c[0]])):
                context = browser.new_context(**options, locale='pt-BR', timezone_id='America/Fortaleza')
                suite.no_external_requests(context, base)
                page = context.new_page()
                try:
                    case(page, base, args.report)
                    print(f'OK alcas-{name}', flush=True)
                except Exception:
                    failed = True
                    traceback.print_exc()
                    (args.report / f'falha-{name}.txt').write_text(traceback.format_exc())
                    page.screenshot(path=args.report / f'falha-{name}.png')
                context.close()
        browser.close()
    return failed


if __name__ == '__main__':
    sys.exit(main())
