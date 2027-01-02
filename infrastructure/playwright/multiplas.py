#!/usr/bin/env python3
"""Several clips in one order: cart, price, deliveries, qualities and previews.

Synthetic 1080p recording, simulated payment and temporary storage only. Every
delivered file is probed, fully decoded and matched against the source frames.
--previews-only repeats the cart steps on another build (--dist), so that two
versions of the site can be compared with identical actions.
"""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import homologar as suite  # clears inherited production configuration first
from backend.admin import ARENA_ZONE
from playwright.sync_api import expect, sync_playwright

SIZE = (1920, 1080)
# Seconds from the start of the recorded hour. The third cut crosses a segment.
A, B, C_LONG, C = (0, 12), (605, 620), (1310, 1345), (1310, 1335)
FINAL = [A, B, C]
DELIVERIES = {'combined': 'Vídeo compilado', 'individual': 'Vídeos individuais', 'both': 'Receber ambos'}
QUALITIES = {'original': 'Alta qualidade', 'social': 'Otimizada para redes sociais'}
# Both devices together cover the six delivery and quality combinations.
PURCHASES = {'mobile': [('combined', 'social'), ('individual', 'original'), ('both', 'social')],
             'desktop': [('combined', 'original'), ('individual', 'social'), ('both', 'original')]}


def fixture(storage):
    """One recorded hour. Each minute repeats, so cuts use distinct seconds."""
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    session = storage / 'recordings' / 'court01' / start.date().isoformat() / f'{start:%Y%m%dT%H%M%S.%fZ}-12345678'
    session.mkdir(parents=True)
    source = session / '000000.ts'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', f'testsrc2=size={SIZE[0]}x{SIZE[1]}:rate=30',
                    '-t', '60', '-an', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '30', '-g', '30',
                    '-pix_fmt', 'yuv420p', '-f', 'mpegts', str(source)], check=True, timeout=90)
    for i in range(1, 60):
        (session / f'{i:06d}.ts').hardlink_to(source)
    (session / 'segments.csv').write_text(''.join(f'{i:06d}.ts,{i*60},{(i+1)*60}\n' for i in range(60)))
    assert len(suite.load_catalog(storage / 'recordings', 'court01')) == 60
    return start, source


def money(seconds):
    cents = (seconds * 500 * 2 + 60) // 120  # half up, as the server does
    return cents, re.compile(r'^R\$\s*' + f'{cents // 100},{cents % 100:02d}$')


class Site:
    def __init__(self, page, base, start):
        self.page, self.base, self.start = page, base, start
        self.previews, self.video_bytes, self.errors = suite.video_requests(page), [], []
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.on('dialog', lambda d: d.accept())
        def finished(request):
            if urlsplit(request.url).path.startswith('/api/previews/'):
                response = request.response()
                if response and response.ok:
                    self.video_bytes.append(int(response.headers.get('content-length', 0)))
        page.on('requestfinished', finished)

    def go(self, step):
        """Small screens show one step at a time; other layouts show everything."""
        button = self.page.locator('.steps').get_by_role('button', name=step, exact=True)
        if button.count() and button.is_visible():
            button.click()

    def settle(self):
        suite.wait_media_property(self.page, self.page.locator('.replayPlayer video'), '(v) => v.readyState >= 2')

    def handle(self, which, target):
        handle = self.page.locator(f'.editorHandle-{which}')
        for _ in range(80):
            delta = target - int(handle.get_attribute('aria-valuenow'))
            if not delta:
                return
            handle.press(('Shift+' if abs(delta) >= 5 else '') + ('ArrowRight' if delta > 0 else 'ArrowLeft'))
        raise AssertionError('Alça não alcançou o horário pedido.')

    def cut(self, wanted):
        """Move the editor to the cut and add it, requesting at most one block."""
        self.go('Cortar')
        before = len(self.previews)
        seek = self.page.get_by_role('slider', name='Buscar horário na gravação')
        def handles():
            return [int(h.get_attribute('aria-valuenow')) for h in self.page.locator('.editorHandle').all()]
        here = handles() or [int(seek.input_value())] * 2
        if here[0] != wanted[0] and not here[0] <= wanted[0] < here[1]:
            seek.fill(str(wanted[0]))
            self.settle()
        # Nothing is selected until asked; earlier versions opened with a cut.
        begin = self.page.get_by_role('button', name='Começar recorte')
        if begin.count():
            begin.click()
        here = handles()
        moved = len(self.previews)
        assert moved - before <= 1, 'Buscar um horário pediu mais de um bloco.'
        # Shrink or grow the end first so the handles never collide.
        self.handle('end', max(wanted[1], here[0] + 1) if here[0] == wanted[0] else wanted[1])
        self.handle('start', wanted[0])
        self.page.get_by_role('button', name=re.compile('Adicionar jogada')).click()
        expect(self.page.get_by_role('button', name='✓ Jogada adicionada')).to_be_disabled()
        self.page.wait_for_timeout(300)
        # The paused player follows the handles: at most the one shared block where
        # a handle stopped, never one per movement and never one already loaded.
        asked = [tuple(round((datetime.fromisoformat(p[k]) - self.start).total_seconds()) for k in ('start', 'end')) for p in self.previews[before:]]
        assert len(set(asked)) == len(asked) <= moved - before + 1, asked
        assert all(b - a == 30 and a % 30 == 0 and a <= wanted[1] and b >= wanted[0] for a, b in asked[moved - before:]), asked

    def cart(self, ranges):
        clips = self.page.locator('.cartClip')
        expect(clips).to_have_count(len(ranges))
        for i, (a, b) in enumerate(ranges):
            expect(clips.nth(i)).to_contain_text(f'Jogada {i + 1}')
            expect(clips.nth(i)).to_contain_text(f'{(b - a) // 60}:{(b - a) % 60:02d}')
            for n in (a, b):
                local = (self.start + timedelta(seconds=n)).astimezone(ARENA_ZONE)
                expect(clips.nth(i)).to_contain_text(f'{local:%H:%M:%S}')
        expect(self.page.locator('.price')).to_have_text(money(sum(b - a for a, b in ranges))[1])

    def shot(self, path):
        self.page.wait_for_timeout(250)
        self.page.screenshot(path=path, full_page=True)


def cart_steps(site, report, name):
    """Add three, check, edit, cancel an edit, remove one and put it back."""
    page, clips = site.page, site.page.locator('.cartClip')
    suite.open_site(page, site.base)
    site.settle()
    assert len(site.previews) == 1, site.previews
    for wanted in (A, B, C_LONG):
        site.cut(wanted)
    site.go('Pagar')
    site.cart([A, B, C_LONG])
    loaded = len(site.previews)
    # One block per place visited, plus the one where the end of the long cut stands.
    assert loaded == 4, f'Os três recortes deveriam pedir quatro blocos: {loaded}'
    site.shot(report / f'{name}-carrinho-tres-jogadas.png')

    # Checking a clip requests exactly that clip, once.
    clips.nth(1).get_by_role('button', name='Conferir').click()
    suite.wait_media_property(page, page.locator('.cartPreview video'), '(v) => v.readyState >= 2')
    assert len(site.previews) == loaded + 1, site.previews[loaded:]
    suite.verify_video_request(site.previews[-1], *(site.start + timedelta(seconds=n) for n in B))
    site.shot(report / f'{name}-conferir.png')
    clips.nth(1).get_by_role('button', name='Fechar').click()
    expect(page.locator('.cartPreview')).to_have_count(0)

    # Editing is virtual: no video, and cancelling keeps the original cut.
    def edit(which, times):
        clips.nth(2).get_by_role('button', name='Editar').click()
        for _ in range(times):
            page.locator('.cartEdit').get_by_role('slider', name=which).press('Shift+ArrowLeft')
    edit('Fim da jogada', 1)
    page.get_by_role('button', name='Cancelar', exact=True).click()
    site.cart([A, B, C_LONG])
    edit('Fim da jogada', 2)
    site.shot(report / f'{name}-editar.png')
    page.get_by_role('button', name='Salvar ajuste').click()
    site.cart(FINAL)

    clips.nth(1).get_by_role('button', name='Remover').click()
    site.cart([A, C])
    assert len(site.previews) == loaded + 1, 'Editar ou remover pediu vídeo.'
    site.cut(B)
    site.go('Pagar')
    site.cart(FINAL)  # chronological order, whatever the order of adding
    assert len(site.previews) == loaded + 2, site.previews
    site.page.wait_for_timeout(500)
    return {'preview_requests': len(site.previews), 'preview_responses': len(site.video_bytes), 'preview_bytes': sum(site.video_bytes)}


def references(source):
    """The middle frame of each of the 60 source seconds, in one pass."""
    raw = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', str(source), '-vf', "select='eq(mod(n,30),15)',scale=64:36,format=gray",
                          '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'], check=True, capture_output=True, timeout=90).stdout
    frames = [raw[i:i + 64 * 36] for i in range(0, len(raw), 64 * 36)]
    assert len(frames) == 60 and len(set(frames)) == 60, 'Referências ambíguas.'
    return frames


def grey(path, second):
    result = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', str(second), '-i', str(path), '-frames:v', '1',
                             '-vf', 'scale=64:36,format=gray', '-f', 'rawvideo', '-'], check=True, capture_output=True, timeout=60)
    assert len(result.stdout) == 64 * 36, 'Quadro ausente no arquivo entregue.'
    return result.stdout


def verify(path, ranges, quality, reference):
    """Duration and streams with FFprobe; full decode and content with FFmpeg."""
    length = sum(b - a for a, b in ranges)
    probe = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_streams', '-show_format', '-of', 'json', str(path)],
                                      check=True, capture_output=True, timeout=90).stdout)
    video, = [s for s in probe['streams'] if s['codec_type'] == 'video']
    duration, frames = float(probe['format']['duration']), int(video['nb_read_frames'])
    assert abs(duration - length) < .3, f'{path.name}: {duration} s, esperado {length} s'
    assert abs(frames - length * 30) <= 5, f'{path.name}: {frames} quadros'
    size = (video['width'], video['height'])
    assert video['codec_name'] == 'h264' and size == (SIZE if quality == 'original' else (1280, 720)), (video['codec_name'], size)
    decode = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(path), '-f', 'null', '-'], capture_output=True, text=True, timeout=120)
    assert decode.returncode == 0 and not decode.stderr.strip(), decode.stderr[:500]
    # The right moment, in the right order: compare the middle of each cut
    # with every source second and require the expected one to be the closest.
    offset = 0
    for a, b in ranges:
        middle = (b - a) // 2
        frame = grey(path, offset + middle + .5)
        distance = [sum(abs(x - y) for x, y in zip(frame, r)) for r in reference]
        best = distance.index(min(distance))
        assert best == (a + middle) % 60, f'{path.name}: trecho {best}, esperado {(a + middle) % 60}'
        offset += b - a
    return {'file': path.name, 'duration_s': round(duration, 3), 'expected_s': length, 'frames': frames,
            'resolution': '{}x{}'.format(*size), 'codec': video['codec_name'], 'bytes': path.stat().st_size, 'decoded': True, 'content_matched': True}


def purchase(site, delivery, quality, report, name, reference, orders):
    page = site.page
    before = len(site.previews)
    options = page.locator('.purchaseOptions')
    options.locator('summary').click()
    page.get_by_role('radio', name=re.compile('^' + DELIVERIES[delivery])).check()
    page.get_by_role('radio', name=re.compile('^' + QUALITIES[quality])).check()
    if not orders:
        site.shot(report / f'{name}-opcoes-de-entrega.png')
    suite.fill_email(page)
    with page.expect_response(lambda r: r.request.method == 'POST' and urlsplit(r.url).path.endswith('/orders')) as created:
        page.locator('#arena-checkout-form button[type=submit]').click()
    response, body = created.value, created.value.request.post_data_json
    order, total = response.json(), sum(b - a for a, b in FINAL)
    assert response.status == 201 and order['id'] not in orders, 'Era esperado um pedido novo.'
    orders.append(order['id'])
    assert (body['delivery'], body['quality'], len(body['ranges'])) == (delivery, quality, 3), body
    assert (order['price_cents'], order['duration_seconds']) == (money(total)[0], total), order
    page.get_by_role('button', name='Simular pagamento').click()
    expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=240000)
    expected = {}
    if delivery != 'individual':
        expected['melhores-momentos.mp4'] = FINAL
    if delivery != 'combined':
        expected.update({f'jogada-{i:02d}.mp4': [r] for i, r in enumerate(FINAL, 1)})
    links = page.locator('a.nativeDownload')
    expect(links).to_have_count(len(expected), timeout=20000)
    site.shot(report / f'{name}-entrega-{delivery}.png')
    files = []
    with tempfile.TemporaryDirectory(prefix='rejogada-arquivos-') as folder:
        for link in links.all():
            with page.expect_download(timeout=90000) as download:
                link.click()
            target = Path(folder) / download.value.suggested_filename
            download.value.save_as(target)
            files.append(verify(target, expected.pop(target.name), quality, reference))
    assert not expected, f'Arquivos não entregues: {list(expected)}'
    assert len(site.previews) == before, 'Comprar ou baixar pediu prévias.'
    return {'delivery': delivery, 'quality': quality, 'price_cents': order['price_cents'], 'files': files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--device', choices=list(PURCHASES), required=True)
    parser.add_argument('--dist', type=Path, default=suite.ROOT / 'frontend' / 'dist')
    parser.add_argument('--previews-only', action='store_true')
    parser.add_argument('--delivery', choices=list(DELIVERIES), help='Only this delivery, to run the parts side by side')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    name, result = args.device, {'device': args.device, 'synthetic': True, 'purchases': []}
    with tempfile.TemporaryDirectory(prefix='rejogada-multiplas-') as tmp:
        storage = Path(tmp) / 'storage'
        start, source = fixture(storage)
        reference = references(source)
        with suite.server(storage, args.dist) as base, sync_playwright() as pw:
            browser = pw.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))
            options = pw.devices['Pixel 7'] if name == 'mobile' else {'viewport': {'width': 1440, 'height': 900}, 'device_scale_factor': 2}
            context = browser.new_context(**{**options, 'locale': 'pt-BR'})
            suite.no_external_requests(context, base)
            page = context.new_page()
            site = Site(page, base, start)
            try:
                result['cart'] = cart_steps(site, args.report, name)
                print(f'OK {name}: carrinho', flush=True)
                orders = []
                for delivery, quality in [] if args.previews_only else [p for p in PURCHASES[name] if args.delivery in (None, p[0])]:
                    if orders:
                        page.get_by_role('button', name='Fazer nova compra').click()
                        expect(page.locator('.cartClip')).to_have_count(0)
                        expect(page.locator('.editorHandle')).to_have_count(0)
                        if name == 'mobile':
                            page.locator('.hours button').first.click()
                        for wanted in FINAL:
                            site.cut(wanted)
                        site.go('Pagar')
                        site.cart(FINAL)
                    result['purchases'].append(purchase(site, delivery, quality, args.report, name, reference, orders))
                    print(f'OK {name}: {delivery} / {quality}', flush=True)
                assert not site.errors, site.errors
            except Exception:
                page.screenshot(path=args.report / 'falha.png', full_page=True)
                raise
            browser.close()
    (args.report / 'resultado.json').write_text(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
