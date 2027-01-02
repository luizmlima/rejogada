#!/usr/bin/env python3
"""Isolated browser acceptance checks. Never connects to the running arena."""
import argparse
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import json
import fcntl
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from urllib.parse import urlsplit
from uuid import uuid4

# Separate bucket, opt-in only. Never inherit the live bucket.
R2_TEST_BUCKET = 'rejogada-homologacao'
R2_TEST_PORT = 8765
R2_TEST_KEYS = ('ARENA_R2_ACCOUNT', 'ARENA_R2_BUCKET', 'ARENA_R2_ACCESS_KEY', 'ARENA_R2_SECRET_KEY')
R2_TEST_ENV = {k: os.environ[k] for k in R2_TEST_KEYS if k in os.environ} if '--r2-test' in sys.argv else {}
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
# Never inherit production mode, mount paths, payment credentials or GPU config.
for key in tuple(os.environ):
    if key.startswith(('ARENA_', 'MERCADO_PAGO_', 'MERCADOPAGO_', 'MP_')):
        del os.environ[key]
os.environ['ARENA_VIDEO_ENCODER'] = 'cpu'
os.environ['ARENA_EMAIL_PROVIDER'] = 'test'  # a private file; nothing is sent

import uvicorn
from playwright.sync_api import sync_playwright, expect
from backend.legal import Legal
from backend.pilot_server import create_pilot_app
from backend.admin_server import create_admin_app
from backend.admin_auth import provision
from backend.orders import OrderStore
from backend.r2_cache import make_cache, PREFIX
from recorder.settings import load_settings
from recorder.catalog import load_catalog
from video_worker import probe_video


def fixture(storage):
    # An exact past clock-hour, independent of the machine's local timezone.
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    session = storage / 'recordings' / 'court01' / start.date().isoformat() / f'{start:%Y%m%dT%H%M%S.%fZ}-12345678'
    session.mkdir(parents=True)
    source = session / '000000.ts'
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                    'testsrc2=size=320x180:rate=30', '-t', '60', '-an', '-c:v', 'libx264',
                    '-threads', '2', '-preset', 'ultrafast', '-g', '30', '-pix_fmt', 'yuv420p',
                    '-f', 'mpegts', str(source)], check=True, timeout=90)
    # One virtual hour; generate only 60 seconds of source and reuse it as test input.
    for i in range(1, 60):
        shutil.copyfile(source, session / f'{i:06d}.ts')
    (session / 'segments.csv').write_text(''.join(f'{i:06d}.ts,{i*60},{(i+1)*60}\n' for i in range(60)))
    segments = load_catalog(storage / 'recordings', 'court01')
    assert len(segments) == 60 and segments[0].start == start and segments[-1].end == start + timedelta(seconds=3600), segments
    return start


@contextmanager
def server(storage, dist, *, admin=False):
    # Pre-bind an ephemeral port; no collision with the live API on port 8000.
    sock = socket.socket()
    sock.bind(('127.0.0.1', R2_TEST_PORT if not admin and cloud_testing() else 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    app = create_admin_app(storage, local_port=port) if admin else create_pilot_app(dist, storage, test_payments=True)
    service = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning', access_log=False))
    thread = threading.Thread(target=service.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while not service.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                raise RuntimeError('Servidor isolado não iniciou.')
            time.sleep(.1)
        yield f'http://127.0.0.1:{port}'
    finally:
        service.should_exit = True
        thread.join(30)
        sock.close()
        if thread.is_alive():
            raise RuntimeError('Servidor isolado não encerrou normalmente.')


def safe_error(message):
    # Do not include presigned URL query strings in exported diagnostics.
    return re.sub(r"\?[^\s\"'<>]+", '?[redacted]', message)


def cloud_testing():
    return os.getenv('ARENA_R2_ENABLED') == '1' and os.getenv('ARENA_R2_BUCKET') == R2_TEST_BUCKET


def cloud_group(url):
    if not cloud_testing():
        return None
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc != os.environ['ARENA_R2_ACCOUNT']+'.r2.cloudflarestorage.com':
        return None
    for group in ('previews', 'orders'):
        if parsed.path.startswith('/'+R2_TEST_BUCKET+'/'+PREFIX+group+'/'):
            return group
    return None


@contextmanager
def cloud_fixture(report):
    if not cloud_testing():
        yield
        return
    lockdir = Path.home()/'.cache'/'rejogada'
    lockdir.mkdir(parents=True, exist_ok=True)
    with (lockdir/'r2-test.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with exclusive_cloud_fixture(report):
            yield


@contextmanager
def exclusive_cloud_fixture(report):
    cloud = make_cache(Path('.'))
    bucket = cloud.config.bucket
    if bucket != R2_TEST_BUCKET:
        raise RuntimeError('Bucket ativo proibido na homologação.')
    if cloud.client.list_objects_v2(Bucket=bucket, MaxKeys=1).get('Contents'):
        raise RuntimeError('Bucket de homologação não está vazio; nenhuma exclusão executada.')
    try:
        from backend.r2_probe import probe
        checks = probe(cloud, f'http://127.0.0.1:{R2_TEST_PORT}', prefix=PREFIX+'probe/')
        (report/'r2-preflight.json').write_text(json.dumps(checks, indent=2))
        yield
    finally:
        keys = [obj['Key'] for page in cloud.client.get_paginator('list_objects_v2').paginate(Bucket=bucket, Prefix=PREFIX)
                for obj in page.get('Contents', [])]
        for key in keys:
            cloud.client.delete_object(Bucket=bucket, Key=key)
        if cloud.client.list_objects_v2(Bucket=bucket, MaxKeys=1).get('Contents'):
            raise RuntimeError('Bucket de homologação não está vazio após o teste.')
        print(f'R2: {len(keys)} objetos sintéticos removidos.', flush=True)


EMAIL = 'comprador@example.com'


def fill_email(page, email=EMAIL):
    """The simulated checkout asks what the real one does."""
    page.get_by_label('E-mail para o pagamento').fill(email)
    agree(page)


def agree(page):
    """Never ticked beforehand: each purchase asks for it."""
    box = page.get_by_role('checkbox', name=re.compile('Aceito os Termos de Uso e Compra'))
    expect(box).not_to_be_checked()
    box.check()


def approved_documents():
    """The repository's texts as if approved, only for the synthetic real-Pix suites."""
    with tempfile.TemporaryDirectory() as folder:
        for kind, document in Legal().documents.items():
            text = re.sub(r'\[A (?:PREENCHER|REVISAR)[^\]]*\]', 'exemplo', document.text)
            (Path(folder) / f'{kind}.md').write_text(text.replace('situacao: preliminar', 'situacao: definitivo'))
        return Legal(Path(folder))


def no_external_requests(context, base, report=None, *, first_visit=False):
    if not first_visit:  # recuperacao.py covers the offer made to who arrives first
        context.add_init_script("try { localStorage.setItem('arena-replay.tutorial.v1', '1'); } catch {}")
    # Log only route category, HTTP code and browser error category; no URLs,
    # signatures, token headers, request payloads or account identifiers.
    def category(url):
        group = cloud_group(url)
        if group:
            return 'r2-'+group
        if url.startswith(base+'/api/previews/'):
            return 'api-preview-local' if 'local=1' in urlsplit(url).query.split('&') else 'api-preview'
        if url.startswith(base+'/api/downloads/'):
            return 'api-download-local' if 'local=1' in urlsplit(url).query.split('&') else 'api-download'
        return None

    def record(data):
        if report is not None and cloud_testing():
            with (report/'r2-network.jsonl').open('a') as out:
                out.write(json.dumps(data)+'\n')

    def received(response):
        group = category(response.url)
        if group:
            item = {'event':'response','route':group,'status':response.status}
            if group.startswith('r2-'):
                item['cors_origin_ok'] = response.headers.get('access-control-allow-origin') == base
            record(item)

    def failed(request):
        group = category(request.url)
        if group:
            reason = request.failure or ''
            match = re.fullmatch(r'net::ERR_[A-Z0-9_]+', reason)
            record({'event':'requestfailed','route':group,'reason':match.group(0) if match else 'other'})

    def console(message):
        if message.type == 'error':
            lower = message.text.lower()
            if 'cors' in lower or 'access-control-allow-origin' in lower:
                record({'event':'console','category':'cors'})
            elif 'content security policy' in lower or 'content-security-policy' in lower:
                record({'event':'console','category':'csp'})

    if report is not None and cloud_testing():
        context.on('response', received)
        context.on('requestfailed', failed)
        context.on('console', console)
    def route(request_route):
        url = request_route.request.url
        if urlsplit(url).scheme in ('data', 'blob') or url.startswith(base + '/') or (cloud_group(url) and urlsplit(base).port == R2_TEST_PORT):
            request_route.continue_()
        else:
            request_route.abort()
    context.route('**/*', route)


def open_site(page, base):
    response = page.goto(base + '/?court=court01', wait_until='domcontentloaded')
    assert response and response.ok
    expect(page.locator('.courts .court')).to_have_count(4)
    expect(page.get_by_role('button', name='Reproduzir', exact=True)).to_be_visible(timeout=20000)
    expect(page.locator('input[type=password]')).to_have_count(0)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2'), 'Página excede a largura da tela.'


def start_cut(page):
    """Opening the site selects nothing: a cut exists only after this tap."""
    expect(page.locator('.editorHandle')).to_have_count(0)
    expect(page.locator('.cartClip')).to_have_count(0)
    expect(page.locator('.selectionSummary')).to_have_count(0)
    expect(page.locator('.mobileCartBar')).to_have_count(0)
    page.get_by_role('button', name='Começar recorte').click()
    expect(page.locator('.selectionSummary')).to_contain_text('0:30')
    assert page.evaluate("document.querySelector('.selectionSummary').getBoundingClientRect().right <= document.documentElement.clientWidth"), 'O recorte excede a largura da tela.'
    expect(page.locator('.cartClip')).to_have_count(0)


def ask_code(page, storage, email=EMAIL):
    """Asks for a code in the open library and reads it in the test mailbox."""
    mailbox = storage / '.email-teste.txt'
    before = mailbox.read_text() if mailbox.exists() else ''
    page.get_by_label('E-mail usado no pagamento').fill(email)
    page.get_by_role('button', name='Receber código').click()
    expect(page.get_by_label('Código de 6 dígitos')).to_be_visible(timeout=15000)
    deadline = time.monotonic() + 10
    while not mailbox.exists() or mailbox.read_text() == before:
        assert time.monotonic() < deadline, 'Nenhuma mensagem na caixa de teste.'
        time.sleep(.05)
    return re.search(r'código é ([0-9]{6})', mailbox.read_text())[1]


def enter_code(page, code):
    page.get_by_label('Código de 6 dígitos').fill(code)  # the sixth digit confirms


def video_requests(page):
    requests = []
    def record(request):
        if request.method == 'POST' and urlsplit(request.url).path.endswith('/preview'):
            body = request.post_data_json
            requests.append(body)
    page.on('request', record)
    return requests


def verify_video_request(body, start, end):
    assert body.get('kind', 'video') == 'video', body
    assert datetime.fromisoformat(body['start']) == start, body
    assert datetime.fromisoformat(body['end']) == end, body


def wait_media_property(page, locator, predicate, *, timeout=45000):
    # wait_for_function evaluates a serialized string inside the document. The
    # production CSP disallows unsafe-eval; evaluate a function on the element
    # via Playwright instead, polling from Python without bypassing CSP.
    deadline = time.monotonic() + timeout / 1000
    while time.monotonic() < deadline:
        remaining = max(1, int((deadline - time.monotonic()) * 1000))
        if locator.count() and locator.evaluate(predicate, timeout=remaining):
            return
        page.wait_for_timeout(min(100, remaining))
    state = locator.evaluate("(el) => ({time: el.currentTime, ready: el.readyState, paused: el.paused, error: el.error?.code, width: el.naturalWidth})") if locator.count() else None
    raise AssertionError(f'Mídia não atingiu a condição {predicate}: {state}')


# Seconds loaded without a gap after the playhead; other kept blocks do not count.
AHEAD = "Array.from({length: v.buffered.length}, (_, i) => i).filter(i => v.buffered.start(i) <= v.currentTime + .1 && v.buffered.end(i) > v.currentTime).reduce((n, i) => v.buffered.end(i) - v.currentTime, 0)"


def player_case(page, base, start, report):
    transfers = []
    def finished(request):
        if cloud_group(request.url) == 'previews':
            response = request.response()
            if response and response.status in (200, 206):
                transfers.append({'status': response.status, 'elapsed_ms': round(request.timing['responseEnd'], 1)})
    if cloud_testing():
        page.on('requestfinished', finished)
    calls = video_requests(page)
    open_site(page, base)
    video = page.locator('.replayPlayer video')
    expect(video).to_be_visible(timeout=45000)
    wait_media_property(page, video, "(v) => v.readyState >= 2 && v.buffered.length > 0")
    assert len(calls) == 1, calls
    if cloud_testing():
        page.wait_for_timeout(300)
        assert transfers, 'Primeiro segmento não foi transferido pelo R2.'
    verify_video_request(calls[0], start, start + timedelta(seconds=30))
    wait_media_property(page, video, "(v) => Math.abs(v.duration - 3600) < .3 && v.buffered.end(v.buffered.length-1) <= 30.1")
    start_cut(page)
    expect(page.locator('.selectionSummary b')).to_have_text(re.compile(r'R\$\s*2,50'))
    old_src = video.get_attribute('src')
    video.evaluate("(v) => {v.dataset.continuity = 'original';}")
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    wait_media_property(page, video, "(v) => v.currentTime > 0.15 && !v.paused")
    video.evaluate('(v) => {v.currentTime = 29.2;}')
    wait_media_property(page, video, "(v) => v.paused && v.currentTime >= 29.8", timeout=10000)
    assert len(calls) == 1, 'A seleção de 30 s solicitou dados fora do recorte.'
    end = page.get_by_role('slider', name='Fim da jogada')
    for _ in range(8):
        end.press('Shift+ArrowRight')
    expect(end).to_have_attribute('aria-valuenow', '70')
    expect(page.locator('.selectionSummary b')).to_have_text(re.compile(r'R\$\s*5,83'))
    # The paused player follows the handle: one shared block, only the one it stands on.
    wait_media_property(page, video, "(v) => v.paused && !v.seeking && v.currentTime > 69.9 && v.currentTime < 70 && v.readyState >= 2", timeout=90000)
    page.wait_for_timeout(500)
    assert len(calls) == 2, calls
    verify_video_request(calls[1], start + timedelta(seconds=60), start + timedelta(seconds=90))
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    wait_media_property(page, video, "(v) => v.currentTime < 5 && !v.paused")
    wait_media_property(page, video, "(v) => v.buffered.length > 0 && v.buffered.start(0) < .2 && v.buffered.end(0) >= 59.8", timeout=90000)
    assert len(calls) == 3, calls
    verify_video_request(calls[2], start + timedelta(seconds=30), start + timedelta(seconds=60))
    video.evaluate('(v) => {v.currentTime = 28.8;}')
    wait_media_property(page, video, "(v) => v.currentTime > 30.5 && !v.paused", timeout=10000)
    expect(video).to_have_attribute('src', old_src)
    expect(video).to_have_attribute('data-continuity', 'original')
    # Playback reuses the block the handle brought; nothing is downloaded twice.
    wait_media_property(page, video, "(v) => v.buffered.length > 0 && v.buffered.end(v.buffered.length-1) >= 69.8", timeout=90000)
    assert len(calls) == 3, calls
    page.get_by_role('button', name='Pausar', exact=True).click()
    count = len(calls)
    page.wait_for_timeout(1200)
    assert len(calls) == count, 'Pausa solicitou um bloco extra.'
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    video.evaluate('(v) => {v.currentTime = 69.2;}')
    wait_media_property(page, video, "(v) => v.paused && v.currentTime >= 69.8", timeout=10000)
    assert len(calls) == count, 'Reprodução passou do fim selecionado.'
    # Virtual duration stays equal to the recording, while a distant seek requests one block.
    seek = page.get_by_role('slider', name='Buscar horário na gravação')
    expect(seek).to_have_attribute('max', '3600')
    wait_media_property(page, video, "(v) => Math.abs(v.duration - 3600) < .3")
    seek.press('End')
    wait_media_property(page, video, "(v) => v.readyState >= 2 && v.buffered.length > 0 && v.buffered.end(v.buffered.length-1) >= 3599.8 && v.currentTime >= 3598", timeout=90000)
    assert len(calls) == count+1, calls
    verify_video_request(calls[-1], start + timedelta(seconds=3570), start + timedelta(seconds=3600))
    expect(page.get_by_role('slider', name='Início da jogada')).to_have_attribute('aria-valuenow', '3570')
    expect(page.get_by_role('slider', name='Fim da jogada')).to_have_attribute('aria-valuenow', '3600')
    # Seeking back uses what is still in memory, which stays bounded.
    count = len(calls)
    seek.press('Home')
    wait_media_property(page, video, "(v) => v.readyState >= 2 && v.buffered.start(0) < .2 && v.currentTime < .2", timeout=90000)
    page.wait_for_timeout(500)
    assert len(calls) == count, 'Voltar a um trecho carregado baixou o bloco de novo.'
    assert video.evaluate("(v) => Array.from({length: v.buffered.length}, (_, i) => v.buffered.end(i) - v.buffered.start(i)).reduce((a, b) => a + b) <= 120.5"), 'Memória acima do limite.'
    count = len(calls)
    seek.press('ArrowRight')
    wait_media_property(page, video, "(v) => v.currentTime >= .9 && v.currentTime < 1.2")
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    wait_media_property(page, video, "(v) => !v.paused && v.currentTime >= 1")
    page.get_by_role('button', name='Pausar', exact=True).click()
    assert len(calls) == count, 'Busca dentro do buffer baixou outro bloco.'
    # A longer cut does not load anything until playback is requested.
    for _ in range(30):
        end.press('Shift+ArrowRight')
    expect(end).to_have_attribute('aria-valuenow', '180')
    assert len(calls) == count, calls
    page.get_by_role('button', name='Reproduzir', exact=True).click()
    wait_media_property(page, video, f"(v) => !v.paused && v.currentTime + {AHEAD} >= 59.8", timeout=90000)
    assert video.evaluate(f"(v) => {AHEAD} <= 90.3"), 'Buffer à frente excedeu 90 s.'
    # Advance near the end of the existing buffer, then verify the rolling
    # window. No request may cover more than 30 seconds or exceed the cut.
    video.evaluate('(v) => {v.currentTime = 59.2;}')
    wait_media_property(page, video, "(v) => !v.paused && v.currentTime >= 60.1 && v.buffered.length > 0 && v.buffered.start(0) >= 29.8 && v.buffered.start(0) < 60", timeout=90000)
    assert video.evaluate(f"(v) => {AHEAD} <= 90.3"), 'Janela móvel excedeu 90 s.'
    for body in calls[count:]:
        a, b = (datetime.fromisoformat(body[k]) for k in ('start', 'end'))
        assert start <= a < b <= start + timedelta(seconds=180), body
        assert b-a <= timedelta(seconds=30), body
    page.get_by_role('button', name='Pausar', exact=True).click()
    count = len(calls)
    page.wait_for_timeout(500)
    assert len(calls) == count, calls
    page.screenshot(path=report / 'mobile-player.png', full_page=True)
    # Small screens show one step at a time; the court picker is the first.
    page.get_by_role('button', name='Encontrar', exact=True).click()
    page.locator('.courts .court').nth(1).click()
    expect(page.get_by_text('Ainda não há gravações nesta quadra.', exact=False)).to_be_visible(timeout=20000)
    expect(video).to_have_count(0)
    assert len(calls) == count, calls
    if cloud_testing():
        (report/'r2-transfers.json').write_text(json.dumps(transfers, indent=2))


def purchase_case(page, base, report, browser, context_args, storage=None):
    calls = video_requests(page)
    open_site(page, base)
    # The editor opens with nothing selected and loads only the first block.
    wait_media_property(page, page.locator('.replayPlayer video'), "(v) => v.readyState >= 2")
    initial_calls = len(calls)
    assert initial_calls == 1, calls
    a, b = (datetime.fromisoformat(calls[0][k]) for k in ('start', 'end'))
    assert b-a == timedelta(seconds=30), calls
    start_cut(page)
    page.get_by_role('button', name=re.compile('Adicionar jogada')).click()
    expect(page.locator('.price')).to_have_text(re.compile(r'R\$\s*2,50'))
    expect(page.locator('.cartClip')).to_have_count(1)
    expect(page.get_by_role('button', name='✓ Jogada adicionada')).to_be_disabled()
    assert len(calls) == initial_calls, 'Adicionar ao carrinho solicitou vídeo extra.'
    quality = 'social' if context_args.get('is_mobile') else 'original'
    quality_label = 'Otimizada para redes sociais' if quality == 'social' else 'Alta qualidade'
    if context_args.get('is_mobile'):
        expect(page.locator('.mobileCartBar')).to_be_visible()
        page.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
        assert len(calls) == initial_calls, 'Mudar de etapa solicitou vídeo extra.'
    page.get_by_text('Opções de entrega', exact=False).click()
    page.get_by_label(quality_label, exact=False).check()
    # One stable submit action on all screen sizes. The sticky mobile bar only
    # navigates to the cart and never replaces the checkout button.
    submit = page.locator('#arena-checkout-form button[type=submit]')
    expect(submit).to_be_visible()
    expect(page.locator('.mobileCartBar button[type=submit]')).to_have_count(0)
    expect(submit).to_be_disabled()
    buyer = quality + '-' + EMAIL  # one address waits between two codes
    fill_email(page, buyer)
    with page.expect_response(lambda r: r.request.method == 'POST' and urlsplit(r.url).path.endswith('/orders')) as created:
        submit.click()
    response = created.value
    assert response.status == 201, response.status
    order = response.json()
    assert response.request.post_data_json.get('quality') == quality, 'Qualidade incorreta no pedido enviado.'
    # A API omite o perfil padrão por compatibilidade com pedidos antigos.
    assert order['price_cents'] == 250 and order['duration_seconds'] == 30 and order.get('quality', 'original') == quality, order
    pre_file = None
    if os.getenv('ARENA_SPECULATIVE_EXPORT') == '1':
        token = response.request.headers['x-order-token']
        endpoint = base + '/api/orders/' + order['id'] + '/files'
        assert page.request.get(endpoint, headers={'X-Order-Token':token}).status == 409
        store = OrderStore(storage/'database'/'orders.sqlite3')
        deadline = time.monotonic()+90
        while time.monotonic()<deadline:
            with store.connection() as db:
                row = db.execute('SELECT state FROM speculative WHERE order_id=?',(order['id'],)).fetchone()
            if row and row[0]=='done':
                pre_file = storage/'exports'/'orders'/order['id']/'melhores-momentos.mp4'
                before = pre_file.stat().st_mtime_ns
                break
            page.wait_for_timeout(300)
        assert pre_file is not None, 'Exportação antecipada não concluída.'
        if cloud_testing():
            cloud = make_cache(storage)
            key = cloud.order_key(order['id'], pre_file)
            deadline = time.monotonic()+90
            uploaded = False
            while time.monotonic()<deadline:
                try:
                    remote = cloud.client.head_object(Bucket=cloud.config.bucket, Key=key)
                    uploaded = remote['ContentLength']==pre_file.stat().st_size
                    if uploaded:
                        break
                except Exception:
                    pass
                page.wait_for_timeout(500)
            assert uploaded, 'Exportação antecipada não chegou ao R2 antes do pagamento.'
            from backend.r2_probe import verify_anonymous_denied
            verify_anonymous_denied(f'{cloud.config.endpoint}/{cloud.config.bucket}/{key}')
        assert page.request.get(endpoint, headers={'X-Order-Token':token}).status == 409
    paid_at = time.monotonic()
    page.get_by_role('button', name='Simular pagamento').click()
    expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=120000)
    if pre_file is not None:
        assert pre_file.stat().st_mtime_ns == before, 'O vídeo foi codificado novamente após o pagamento.'
        (report/'pre-export.json').write_text(json.dumps({'prepared_before_payment':True,'reused':True,'payment_to_visible_s':round(time.monotonic()-paid_at,3)}))
    # Nothing to keep any more; links saved from earlier versions must still open.
    expect(page.get_by_text(re.compile('link privado|código de recuperação', re.I))).to_have_count(0)
    link = base + '/#recuperar=' + response.request.headers['x-order-token']
    page.screenshot(path=report / 'compra-concluida.png', full_page=True)
    # A clean browser context cannot inherit the first browser's storage or cookies.
    other = browser.new_context(**context_args)
    try:
        no_external_requests(other, base, report)
        p = other.new_page()
        p.goto(base + '/')
        p.locator('.libraryToggle').click()
        code = ask_code(p, storage, buyer)
        enter_code(p, f'{(int(code) + 1) % 10**6:06}')
        expect(p.get_by_text('Código incorreto ou vencido.')).to_be_visible(timeout=15000)
        enter_code(p, code)
        expect(p.get_by_role('heading', name='Suas compras')).to_be_visible(timeout=20000)
        # Pedidos prontos consultam os arquivos automaticamente.
        native = p.locator('a.nativeDownload')
        expect(native).to_be_visible(timeout=15000)
        if cloud_testing():
            result = native.evaluate("""async (a) => {
              const t = performance.now();
              const r = await fetch(a.href, {referrerPolicy:'no-referrer', signal:AbortSignal.timeout(90000)});
              const u = new URL(r.url);
              const bytes = (await r.arrayBuffer()).byteLength;
              return {ok:r.ok, host:u.host, path:u.pathname, bytes, elapsed_ms:performance.now()-t};
            }""")
            assert result['ok'] and result['bytes']>0, 'Download R2 no navegador falhou.'
            assert cloud_group('https://'+result['host']+result['path'])=='orders', 'Download utilizou fallback local.'
            (report/'r2-download.json').write_text(json.dumps({'bytes':result['bytes'], 'elapsed_ms':round(result['elapsed_ms'],1), 'remote':True, 'uploaded_before_payment':True}, indent=2))
        with p.expect_download(timeout=90000) as download:
            native.click()
        file = report / 'video-sintetico.mp4'
        download.value.save_as(file)
        assert abs(probe_video(file).duration - 30) < .3, 'Duração incorreta no arquivo salvo.'
        file.unlink()
        p.screenshot(path=report / 'recuperacao.png', full_page=True)
    except Exception:
        try:
            p.screenshot(path=report / 'falha-recuperacao.png', full_page=True, timeout=5000)
        except Exception:
            pass
        raise
    finally:
        other.close()
    third = browser.new_context(**context_args)
    try:
        no_external_requests(third, base, report)
        p = third.new_page()
        p.goto(link)
        # Offered by earlier versions: it still opens the order by itself.
        expect(p.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=20000)
        assert urlsplit(p.url).fragment == 'meus-videos'
    except Exception:
        try:
            p.screenshot(path=report / 'falha-link-privado.png', full_page=True, timeout=5000)
        except Exception:
            pass
        raise
    finally:
        third.close()



def admin_case(page, base, report, storage, password, expected_order):
    # Actual private app, with the same loopback and CSRF checks as production.
    with page.expect_response(lambda r: urlsplit(r.url).path == '/api/admin/overview') as initial:
        response = page.goto(base + '/admin', wait_until='domcontentloaded')
    assert response and response.ok and initial.value.status == 401
    expect(page.locator('#notice')).to_contain_text('Sessão expirada.')
    expect(page.locator('#login')).to_be_visible()
    expect(page.locator('#dashboard')).to_be_hidden()
    assert page.request.get(base + '/api/admin/overview').status == 401
    # Wrong password through the actual UI.
    page.locator('#password').fill('senha-ficticia-incorreta-123')
    page.get_by_role('button', name='Entrar', exact=True).click()
    expect(page.locator('#notice')).to_contain_text('Senha inválida.')
    page.locator('#password').fill(password)
    page.get_by_role('button', name='Entrar', exact=True).click()
    expect(page.locator('#dashboard')).to_be_visible(timeout=20000)
    expect(page.locator('#total')).to_have_text('2')
    expect(page.locator('#courts').locator(':scope > *')).to_have_count(4)
    expect(page.locator('#diskText')).to_contain_text('GB')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
    page.screenshot(path=report / 'visao-geral.png', full_page=True)
    page.get_by_role('button', name='Operação', exact=True).click()
    expect(page.locator('#courts').locator(':scope > *').first).to_be_visible()
    page.screenshot(path=report / 'operacao.png', full_page=True)
    page.get_by_role('button', name='Pedidos', exact=True).click()
    expect(page.locator('#orders .order')).to_have_count(2)
    page.locator('#filterCourt').select_option('court01')
    page.get_by_role('button', name='Filtrar pedidos').click()
    expect(page.locator('#orders .order')).to_have_count(1)
    page.get_by_role('button', name='Ver detalhes').click()
    expect(page.locator('#detailBody')).to_contain_text(expected_order)
    expect(page.locator('#detailBody')).to_contain_text('30 s')
    page.screenshot(path=report / 'pedidos.png', full_page=True)
    page.get_by_role('button', name='Configurações', exact=True).click()
    expect(page.locator('#start')).to_have_value('17:00')
    expect(page.locator('#weekendStart')).to_have_value('15:00')
    page.locator('#start').fill('17:30')
    page.locator('#weekendStart').fill('15:30')
    page.get_by_role('button', name='Salvar horários').click()
    expect(page.locator('#settingsNotice')).to_contain_text('Horários salvos.')
    assert load_settings(storage).start == '17:30'
    assert load_settings(storage).weekend_start == '15:30'
    # Check persistence after a full reload, not just local DOM state.
    page.reload(wait_until='domcontentloaded')
    expect(page.locator('#dashboard')).to_be_visible(timeout=20000)
    page.get_by_role('button', name='Configurações', exact=True).click()
    expect(page.locator('#start')).to_have_value('17:30')
    expect(page.locator('#weekendStart')).to_have_value('15:30')
    page.screenshot(path=report / 'configuracoes.png', full_page=True)
    page.get_by_role('button', name='Sair', exact=True).click()
    expect(page.locator('#login')).to_be_visible()
    expect(page.locator('#dashboard')).to_be_hidden()
    assert page.request.get(base + '/api/admin/overview').status == 401


def run_admin(browser, root, dist, report, results):
    name = 'desktop-admin'
    output = report / name
    output.mkdir()
    context = browser.new_context(viewport={'width': 1440, 'height': 900}, locale='pt-BR')
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    try:
        storage = root / 'admin-storage'
        password = uuid4().hex
        provision(storage, password)
        store = OrderStore(storage / 'database' / 'orders.sqlite3')
        orders = []
        for court in ('court01', 'court02'):
            orders.append(store.create(uuid4(), {'court': court, 'mode': 'replay', 'delivery': 'combined', 'ranges': []},
                                      {'duration_seconds': 30, 'price_cents': 250, 'currency': 'BRL'}))
        with server(storage, dist, admin=True) as base:
            no_external_requests(context, base)
            admin_case(page, base, output, storage, password, orders[0]['id'])
            assert not errors, errors
        results.append({'test': name, 'status': 'passed'})
        print(f'OK {name}', flush=True)
    except Exception:
        results.append({'test': name, 'status': 'failed', 'error': safe_error(traceback.format_exc()), 'page_errors': [safe_error(e) for e in errors]})
        print(f'FALHOU {name}', flush=True)
        try:
            page.screenshot(path=output / 'falha.png', full_page=True, timeout=5000)
        except Exception:
            pass
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium', help='Optional path to installed Chromium executable')
    parser.add_argument('--report', type=Path, required=True, help='New directory for report and screenshots')
    parser.add_argument('--r2-test', action='store_true', help='Dedicated empty private rejogada-homologacao bucket only')
    parser.add_argument('--optimized', action='store_true', help='Exercise the optional optimized API profile')
    parser.add_argument('--speculative', action='store_true', help='Verify private rendering before simulated approval')
    parser.add_argument('--encoder', choices=['cpu','vaapi'], default='cpu', help='Isolated CPU or VAAPI with CPU fallback')
    args = parser.parse_args()
    if args.r2_test:
        if set(R2_TEST_ENV) != set(R2_TEST_KEYS) or R2_TEST_ENV['ARENA_R2_BUCKET'] != R2_TEST_BUCKET:
            parser.error('Configure credenciais exclusivas do bucket rejogada-homologacao; bucket ativo proibido.')
        if not args.speculative:
            parser.error('--r2-test requer --speculative.')
        os.environ.update(R2_TEST_ENV, ARENA_R2_ENABLED='1', ARENA_R2_PREVIEW_BYTES='100000000',
                          ARENA_R2_ORDER_BYTES='100000000', ARENA_R2_UPLOAD_MBPS='8')
    os.environ['ARENA_VIDEO_ENCODER'] = args.encoder
    os.environ['ARENA_SPECULATIVE_EXPORT'] = '1' if args.speculative else '0'
    if args.optimized:
        # The profile the venue really runs, except what the command line chose above.
        profile = Path(__file__).resolve().parents[1] / 'systemd' / 'homologada.env'
        for line in profile.read_text().splitlines():
            if line.startswith('ARENA_'):
                os.environ.setdefault(*line.split('=', 1))
    dist = ROOT / 'frontend' / 'dist'
    if not (dist / 'index.html').is_file() or not (dist / 'assets').is_dir():
        parser.error('Frontend sem build: execute npm run build em frontend antes do teste.')
    report = args.report.resolve()
    if Path(str(report) + '.zip').exists():
        parser.error('O ZIP do relatório já existe: escolha outro nome.')
    report.mkdir(parents=True, exist_ok=False)
    (report / "perfil.json").write_text(json.dumps({"r2_test": args.r2_test, "optimized": args.optimized, "speculative": args.speculative, "encoder_requested": args.encoder, "secondary": False, "synthetic": True}, indent=2))
    results = []
    try:
        with cloud_fixture(report), tempfile.TemporaryDirectory(prefix='rejogada-playwright-') as tmp:
            storage = Path(tmp) / 'storage'
            start = fixture(storage)
            with server(storage, dist) as base, sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, **({'executable_path': args.chromium} if args.chromium else {}))
                try:
                    for name, fn, kwargs in [
                        ('mobile-player', player_case, {**pw.devices['Pixel 7'], 'locale': 'pt-BR'}),
                        ('desktop-compra', purchase_case, {'viewport': {'width': 1440, 'height': 900}, 'locale': 'pt-BR'}),
                        ('mobile-compra', purchase_case, {**pw.devices['Pixel 7'], 'locale': 'pt-BR'}),
                    ]:
                        print(f'Executando {name}', flush=True)
                        context = browser.new_context(**kwargs)
                        output = report / name
                        output.mkdir()
                        no_external_requests(context, base, output)
                        page = context.new_page()
                        errors = []
                        page.on('pageerror', lambda e: errors.append(str(e)))
                        try:
                            if fn is player_case:
                                fn(page, base, start, output)
                            else:
                                fn(page, base, output, browser, kwargs, storage)
                            assert not errors, errors
                            results.append({'test': name, 'status': 'passed'})
                            print(f'OK {name}', flush=True)
                        except Exception:
                            results.append({'test': name, 'status': 'failed', 'error': safe_error(traceback.format_exc()), 'page_errors': [safe_error(e) for e in errors]})
                            print(f'FALHOU {name}', flush=True)
                            try:
                                page.screenshot(path=output / 'falha.png', full_page=True, timeout=5000)
                            except Exception:
                                pass
                        finally:
                            context.close()
                    print('Executando desktop-admin', flush=True)
                    run_admin(browser, Path(tmp), dist, report, results)
                finally:
                    browser.close()
    except Exception:
        results.append({'test': 'setup-or-teardown', 'status': 'failed', 'error': safe_error(traceback.format_exc())})
    (report / 'resultado.json').write_text(json.dumps(results, indent=2, ensure_ascii=False))
    shutil.make_archive(str(report), 'zip', root_dir=report)
    print(f'Relatório: {report}.zip', flush=True)
    return 0 if len(results) == 4 and all(r['status'] == 'passed' for r in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
