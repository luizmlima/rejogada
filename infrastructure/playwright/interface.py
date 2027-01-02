#!/usr/bin/env python3
"""Interface behaviour of the redesigned site and panel, with synthetic video.

Complements homologar.py: touch targets, steps and system back, dragging without
extra bandwidth, desktop shortcuts, automatic link renewal and operator alerts.
"""
import argparse
import json
from pathlib import Path
import re
import tempfile
import time
from uuid import uuid4

import homologar as suite  # clears inherited production configuration first
from backend.usage import read_usage
from playwright.sync_api import expect, sync_playwright


def ready(page, base):
    calls, errors = suite.video_requests(page), []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' and 'Content Security' in m.text else None)
    suite.open_site(page, base)
    suite.wait_media_property(page, page.locator('.replayPlayer video'), '(v) => v.readyState >= 2')
    assert len(calls) == 1, calls
    return calls, errors


def mobile(page, base, report):
    calls, errors = ready(page, base)
    small = page.evaluate("""() => [...document.querySelectorAll('button,summary,[role=slider],a')].filter(e => e.checkVisibility())
      .map(e => [e.getAttribute('aria-label') || e.innerText, e.getBoundingClientRect()])
      .filter(([, b]) => b.width && (b.width < 43.5 || b.height < 43.5)).map(([n, b]) => [n, b.width, b.height])""")
    assert not small, f'Alvos de toque menores que 44px: {small}'
    suite.start_cut(page)
    end = page.get_by_role('slider', name='Fim da jogada')
    box = end.bounding_box()
    y = box['y'] + box['height'] / 2
    page.mouse.move(box['x'] + 8, y); page.mouse.down(); page.mouse.move(box['x'] + 58, y, steps=5)
    expect(page.locator('.dragTime')).to_be_visible()
    page.screenshot(path=report / 'arrastando.png')
    page.mouse.up()
    expect(page.locator('.dragTime')).to_have_count(0)
    expect(end).to_have_attribute('aria-valuenow', '40')
    # The handle left the loaded video: the paused player loads that one block.
    suite.wait_media_property(page, page.locator('.replayPlayer video'), '(v) => v.paused && !v.seeking && v.currentTime > 39.9 && v.currentTime < 40')
    assert len(calls) == 2, calls
    # The system back gesture returns to the court picker; nothing is fetched again.
    page.go_back()
    expect(page.get_by_role('heading', name='Encontre sua partida')).to_be_visible()
    page.screenshot(path=report / 'encontrar.png')
    page.locator('.hours button').first.click()
    expect(end).to_have_attribute('aria-valuenow', '40')
    page.get_by_role('button', name=re.compile('Adicionar jogada')).click()
    page.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
    expect(page.locator('#arena-checkout-form button[type=submit]')).to_be_in_viewport()
    page.get_by_role('button', name='Meus vídeos').click()
    expect(page.get_by_role('heading', name='Meus vídeos')).to_be_visible()
    page.get_by_role('button', name='Pagar', exact=True).click()
    expect(page.locator('.cartClip')).to_be_visible()
    assert len(calls) == 2 and not errors, (calls, errors)
    # Links expire while the page stays open: renewed without a tap or a new order.
    requests = []
    def files(route):
        response = route.fetch()
        data = response.json() if response.ok else None
        if data:
            requests.append(1)
            if len(requests) == 1:
                for item in data:
                    item['url'] = re.sub(r'expires=\d+', f'expires={int(time.time()) + 2}', item['url'])
        route.fulfill(response=response, json=data)
    page.route('**/api/orders/*/files', files)
    suite.fill_email(page)
    page.locator('#arena-checkout-form button[type=submit]').click()
    page.get_by_role('button', name='Simular pagamento').click()
    save = page.locator('a.nativeDownload')
    expect(save).to_be_visible(timeout=60000)
    stale = save.get_attribute('href')
    expect(save).not_to_have_attribute('href', stale or '', timeout=15000)
    page.wait_for_timeout(500)
    expect(save).to_have_attribute('href', re.compile('expires='))
    assert len(requests) == 2, requests
    with page.expect_download(timeout=30000):
        save.click()
    page.get_by_role('button', name='Fazer nova compra').click()
    expect(page.get_by_role('heading', name='Encontre sua partida')).to_be_visible()
    expect(page.locator('.mobileCartBar')).to_have_count(0)
    assert not errors, errors


def watching(page, calls):
    """One press of play crosses several 30-second blocks, loaded by themselves."""
    video, count = page.locator('.replayPlayer video'), len(calls)
    page.evaluate("""() => {
      const v = document.querySelector('.replayPlayer video');
      window.watched = {source: v.currentSrc, pauses: 0, ahead: 0};
      v.addEventListener('pause', () => window.watched.pauses++);
      const sample = () => {
        for (let i = 0; i < v.buffered.length; i++) if (v.buffered.start(i) <= v.currentTime + .1 && v.buffered.end(i) > v.currentTime)
          window.watched.ahead = Math.max(window.watched.ahead, v.buffered.end(i) - v.currentTime);
        requestAnimationFrame(sample);
      };
      sample();
    }""")
    page.wait_for_timeout(1500)
    assert len(calls) == count, 'Pausado, o editor pediu vídeo sem necessidade.'
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    # Only the wait is shortened: each boundary is crossed by normal playback.
    for boundary in (30, 60, 90, 120):
        suite.wait_media_property(page, video, f'(v) => !v.paused && v.buffered.length && v.buffered.end(v.buffered.length - 1) > {boundary} + 1', timeout=40000)
        video.evaluate(f'(v) => {{v.currentTime = {boundary} - .8;}}')
        suite.wait_media_property(page, video, f'(v) => !v.paused && v.currentTime > {boundary} + .5', timeout=30000)
    state = page.evaluate("({...window.watched, same: window.watched.source === document.querySelector('.replayPlayer video').currentSrc})")
    page.get_by_role('button', name='Pausar', exact=True).click()
    assert state['same'] and not state['pauses'], state
    assert state['ahead'] <= 90.5, state
    page.wait_for_timeout(1000)
    paused, asked = len(calls), len(calls) - count
    # 120.5 s watched plus at most 90 s ahead: up to seven blocks, each one once.
    assert 4 <= asked <= 7, asked
    page.wait_for_timeout(1500)
    assert len(calls) == paused, 'A pausa não interrompeu as buscas.'
    expect(page.locator('.editorHandle')).to_have_count(0)
    page.locator('.editorPlayhead').wait_for()
    assert page.evaluate("""() => {
      const a = document.querySelector('.editorPlayhead').getBoundingClientRect(), b = document.querySelector('.editorScroll').getBoundingClientRect();
      return a.left >= b.left && a.left <= b.right;
    }"""), 'A posição saiu da faixa visível.'


def session(page, base, report):
    """A visit starts empty; the purchase survives a reload, not a new session."""
    calls, errors = ready(page, base)
    old = page.evaluate("""() => {
      const now = new Date().toISOString();
      localStorage.setItem('arena-replay.cart.v1:court01', JSON.stringify([{start: now, end: now}]));
      localStorage.setItem('unrelated', 'keep');
      return Object.keys(localStorage).length;
    }""")
    page.reload()
    suite.wait_media_property(page, page.locator('.replayPlayer video'), '(v) => v.readyState >= 2')
    assert sorted(page.evaluate('Object.keys(localStorage)')) == ['arena-replay.tutorial.v1', 'unrelated'], old
    page.screenshot(path=report / 'sessao-nova.png')
    watching(page, calls)
    suite.start_cut(page)
    page.get_by_role('button', name='Descartar recorte').click()
    suite.start_cut(page)
    page.get_by_role('button', name=re.compile('Adicionar jogada')).click()
    expect(page.locator('.cartClip')).to_have_count(1)
    page.reload()
    expect(page.locator('.cartClip')).to_have_count(1)
    expect(page.locator('.price')).to_have_text(re.compile(r'2,50'))
    expect(page.locator('.editorHandle')).to_have_count(0)
    other = page.context.new_page()
    suite.open_site(other, base)
    expect(other.get_by_text('Nenhuma jogada ainda')).to_be_visible()
    suite.start_cut(other)
    assert not errors, errors


def desktop(page, base, report):
    calls, errors = ready(page, base)
    expect(page.get_by_role('button', name='Começar recorte')).to_be_in_viewport(ratio=1)
    start = page.get_by_role('slider', name='Início da jogada')
    for _ in range(2):
        page.keyboard.press('Shift+ArrowRight')
    expect(start).to_have_count(0)
    # The first I starts a 30-second cut at the current moment; the next adjusts it.
    page.keyboard.press('i')
    expect(start).to_have_attribute('aria-valuenow', '10')
    expect(page.get_by_role('slider', name='Fim da jogada')).to_have_attribute('aria-valuenow', '40')
    expect(page.get_by_role('button', name=re.compile('Adicionar jogada'))).to_be_in_viewport(ratio=1)
    expect(page.locator('.cartClip')).to_have_count(0)
    page.keyboard.press('ArrowRight'); page.keyboard.press('Shift+ArrowRight'); page.keyboard.press('o')
    expect(page.get_by_role('slider', name='Fim da jogada')).to_have_attribute('aria-valuenow', '16')
    page.keyboard.press('Space')
    expect(page.get_by_role('button', name='Pausar', exact=True)).to_be_visible()
    page.keyboard.press('Space')
    expect(page.get_by_role('button', name='Reproduzir', exact=True)).to_be_visible()
    # Pausing at once is not a playback failure.
    page.wait_for_timeout(500)
    expect(page.locator('.cutter [role=alert]')).to_have_count(0)
    # Typing in the purchase panel never reaches the player.
    page.get_by_role('button', name='Meus vídeos').click()
    page.get_by_label('E-mail usado no pagamento').press_sequentially('i o')
    expect(page.get_by_role('button', name='Reproduzir', exact=True)).to_be_visible()
    expect(start).to_have_attribute('aria-valuenow', '10')
    page.screenshot(path=report / 'desktop.png')
    assert not errors, errors


def admin(page, base, password, report):
    errors, state = [], {'inside': True}
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text) if 'Content Security' in m.text else None)
    def overview(route):
        response = route.fetch()
        data = response.json()
        if response.ok:
            data['defaults']['within_recording_window'] = state['inside']
            for index, camera in enumerate(data['cameras']):
                camera.update(status='offline' if index == 2 else 'recording' if state['inside'] else 'outside_window', recent_segment=index != 2 and state['inside'])
            data['disk'] = {'total_bytes': 10**12, 'used_bytes': 4 * 10**11, 'free_bytes': 6 * 10**11}
        route.fulfill(response=response, json=data)
    page.route('**/api/admin/overview', overview)
    page.goto(base + '/admin')
    page.locator('#password').fill(password)
    page.get_by_role('button', name='Entrar', exact=True).click()
    expect(page.locator('#alerts .danger')).to_have_count(1)
    expect(page.locator('#alerts')).to_contain_text('Quadra 03')
    expect(page.locator('#todayOrders')).to_have_text('0')
    page.screenshot(path=report / 'admin-alerta.png', full_page=True)
    # Outside recording hours an idle recorder is expected, not a failure.
    state['inside'] = False
    page.get_by_role('button', name='Atualizar').click()
    expect(page.locator('#attentionCount')).to_have_text('Tudo certo')
    page.get_by_role('button', name='Operação', exact=True).click()
    expect(page.locator('#courts .court')).to_have_count(4)
    expect(page.locator('#courts .danger')).to_have_count(0)
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    page.screenshot(path=report / 'admin-mobile.png', full_page=True)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    dist = suite.ROOT / 'frontend' / 'dist'
    with tempfile.TemporaryDirectory(prefix='rejogada-interface-') as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))
        def page(base, **options):
            context = browser.new_context(locale='pt-BR', **options)
            suite.no_external_requests(context, base)
            return context.new_page()
        storage = Path(tmp) / 'site'
        suite.fixture(storage)
        with suite.server(storage, dist) as base:
            mobile(page(base, **{**pw.devices['Pixel 7'], 'viewport': {'width': 390, 'height': 844}}), base, args.report)
            print('OK interface-mobile', flush=True)
            desktop(page(base, viewport={'width': 1440, 'height': 900}), base, args.report)
            print('OK interface-desktop', flush=True)
            session(page(base, viewport={'width': 1280, 'height': 800}), base, args.report)
            print('OK interface-sessao', flush=True)
        # The panel's counters come from this real traffic, written on shutdown.
        (counted,) = read_usage(storage).values()
        assert counted['preview_misses'] >= 3 and counted['preview_hits'] >= 1 and counted['local_download_responses'] >= 1, counted
        assert counted['local_preview_responses'] >= 3 and counted['local_download_bytes'] > 0, counted
        storage, password = Path(tmp) / 'admin', uuid4().hex
        suite.provision(storage, password)
        with suite.server(storage, dist, admin=True) as base:
            admin(page(base, viewport={'width': 1440, 'height': 900}), base, password, args.report)
            print('OK interface-admin', flush=True)
        browser.close()
    (args.report / 'resultado.json').write_text(json.dumps({'interface': 'passed', 'synthetic': True}))


if __name__ == '__main__':
    main()
