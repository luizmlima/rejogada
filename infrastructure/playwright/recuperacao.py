#!/usr/bin/env python3
"""First-visit tutorial, recovery by e-mail, the two-hour notice and customer service.

Test mailbox, synthetic recording and simulated payments: nothing leaves this computer.
"""
import argparse
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

import homologar as suite
from backend import recovery as limits
from backend.orders import OrderStore
from playwright.sync_api import expect, sync_playwright

INSTAGRAM = 'https://www.instagram.com/perfil.exemplo/'
NOTICE = 'Seus vídeos ficarão disponíveis para download por 2 horas após estarem prontos.'
EMPTY = 'Não encontramos compras disponíveis para este e-mail. Os vídeos ficam disponíveis por 2 horas após estarem prontos.'
DEVICES = ('celular', 'computador')


def options(pw, device):
    if device == 'celular':
        return {**pw.devices['Pixel 7'], 'locale': 'pt-BR'}
    return {'viewport': {'width': 1440, 'height': 900}, 'locale': 'pt-BR', 'device_scale_factor': 2}


def fits(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), 'Conteúdo mais largo que a tela.'


def tutorial_case(visit, base, report, device):
    """Shown once, one idea at a time, without touching the page behind it."""
    context = visit(first=True)
    page, calls = context.new_page(), []
    page.on('request', lambda r: calls.append((r.method, r.url)) if '/api/' in r.url else None)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(base + '/')
    offer = page.locator('.welcome')
    expect(offer.get_by_role('heading', name='Primeira vez por aqui?')).to_be_visible()
    expect(offer).to_contain_text('Aprenda a encontrar e recortar suas melhores jogadas.')
    expect(page.locator('.hours button').first).to_be_visible(timeout=20000)
    fits(page)
    if device == 'computador':
        expect(page.get_by_role('button', name='Reproduzir', exact=True)).to_be_visible(timeout=45000)
        suite.wait_media_property(page, page.locator('.replayPlayer video'), '(v) => v.readyState >= 2')
    page.wait_for_load_state('networkidle')  # the page's own pictures of the timeline
    page.screenshot(path=report / f'{device}-1-primeira-visita.png')
    before = len(calls)
    stored = "JSON.stringify([{...sessionStorage}, Object.keys(localStorage).sort(), history.length, location.href])"
    state = page.evaluate(stored)
    offer.get_by_role('button', name='Mostrar como funciona').click()
    dialog = page.get_by_role('dialog')
    for number, (title, shown, hidden) in enumerate([
            ('Encontre sua jogada', '.editorOverviewBar', '.editorHandle, .playChips'),
            ('Recorte seu vídeo', '.editorHandle-end', '.editorOverview, .playChips'),
            ('Adicione outras jogadas', '.playChips', '.editorTimeline')], 1):
        expect(dialog.get_by_role('heading', name=title)).to_be_focused()
        expect(dialog.locator(shown)).to_be_visible()
        for extra in dialog.locator(hidden).all():
            expect(extra).to_be_hidden()
        expect(dialog.get_by_label(f'Passo {number} de 3')).to_be_visible()
        page.wait_for_timeout(1900)
        page.screenshot(path=report / f'{device}-{number + 1}-tutorial.png')
        fits(page)
        if number == 2:
            page.wait_for_timeout(3600)  # the demonstration ends by itself
            expect(dialog.locator('.selectionSummary b')).to_have_text(re.compile(r'R\$\s*3,00'))
            handle = dialog.get_by_role('slider', name='Fim da jogada')
            handle.press('ArrowRight')
            expect(handle).to_have_attribute('aria-valuenow', '49')
            box = handle.bounding_box()
            page.mouse.move(box['x'] + 8, box['y'] + 30)
            page.mouse.down(); page.mouse.move(box['x'] - 60, box['y'] + 30, steps=5); page.mouse.up()
            assert int(handle.get_attribute('aria-valuenow')) < 46
            dialog.get_by_role('button', name='Voltar').click()
            expect(dialog.get_by_role('heading', name='Encontre sua jogada')).to_be_focused()
            dialog.get_by_role('button', name='Avançar').click()
        if number == 3:
            dialog.get_by_role('button', name=re.compile('^Abrir jogada 2')).click()
            dialog.get_by_role('button', name=re.compile('^Excluir jogada 2')).click()
            expect(dialog.locator('.playChips button')).to_have_count(2)
        else:
            dialog.get_by_role('button', name='Avançar').click()
    dialog.get_by_role('button', name='Começar').click()
    expect(dialog).to_have_count(0)
    assert len(calls) == before, calls[before:]
    assert page.evaluate(stored) == state, 'O tutorial alterou o estado da página.'
    page.reload()
    expect(page.locator('.hours button').first).to_be_visible(timeout=20000)
    expect(page.locator('.welcome')).to_have_count(0)

    # Help again, now with a real cut open: it must be found exactly as it was.
    if device == 'computador':
        page.get_by_role('button', name='Começar recorte').click()
        end = page.get_by_role('slider', name='Fim da jogada')
        end.press('ArrowRight')
        expect(end).to_have_attribute('aria-valuenow', '31')
        page.wait_for_timeout(1500)
        page.wait_for_load_state('networkidle')
        before = len(calls)
    help_button = page.get_by_role('button', name='Ver tutorial')
    help_button.focus()
    page.keyboard.press('Enter')
    expect(dialog.get_by_role('heading', name='Encontre sua jogada')).to_be_focused()
    for key in ('i', 'o', ' ', 'ArrowRight'):  # shortcuts of the editor behind it
        page.keyboard.press(key)
    for _ in range(12):  # the focus never leaves the dialog for the page
        page.keyboard.press('Tab')
        assert page.evaluate("document.activeElement === document.body || !!document.activeElement.closest('dialog')")
    page.keyboard.press('Escape')
    expect(dialog).to_have_count(0)
    expect(help_button).to_be_focused()
    if device == 'computador':
        expect(end).to_have_attribute('aria-valuenow', '31')
        expect(page.locator('.cartClip')).to_have_count(0)
        assert len(calls) == before, calls[before:]
    assert not errors, errors
    context.close()

    # The other answers, the smallest screen and no animation.
    for answer in ('botão', 'Escape', 'ignorar'):
        context = visit(first=True, reduced_motion='reduce', **({'viewport': {'width': 320, 'height': 568}} if device == 'celular' else {}))
        page = context.new_page()
        page.goto(base + '/')
        expect(page.locator('.welcome')).to_be_visible()
        fits(page)
        if answer == 'botão':
            page.get_by_role('button', name='Já sei utilizar').click()
        elif answer == 'Escape':
            page.keyboard.press('Escape')
        else:
            page.locator('.hours button').first.click(timeout=20000)
        if answer != 'ignorar' or device == 'celular':
            expect(page.locator('.welcome')).to_have_count(0)
        page.goto(base + '/')
        expect(page.locator('.hours button').first).to_be_visible(timeout=20000)
        expect(page.locator('.welcome')).to_have_count(0)
        if answer == 'botão':
            page.get_by_role('button', name='Ver tutorial').click()
            for name in ('Avançar', 'Avançar', 'Começar'):
                fits(page)
                expect(dialog_button := page.get_by_role('dialog').get_by_role('button', name=name)).to_be_in_viewport()
                dialog_button.click()
        context.close()

    # Storage blocked by the browser: the page still opens, without the offer.
    context = visit(first=True)
    context.add_init_script("for (const k of ['localStorage', 'sessionStorage']) Object.defineProperty(window, k, {get() { throw new DOMException('blocked', 'SecurityError'); }});")
    page = context.new_page()
    page.goto(base + '/')
    expect(page.locator('.hours button').first).to_be_visible(timeout=20000)
    expect(page.locator('.welcome')).to_have_count(0)
    page.get_by_role('button', name='Recuperar compra').click()
    expect(page.get_by_label('E-mail usado no pagamento')).to_be_visible()
    context.close()


def recovery_case(visit, base, report, device, storage):
    store = OrderStore(storage / 'database' / 'orders.sqlite3')
    mailbox = storage / '.email-teste.txt'

    def change(sql, *values):
        with store.connection() as db:
            db.execute(sql, values)

    context = visit()
    page = context.new_page()
    suite.open_site(page, base) if device == 'computador' else page.goto(base + '/?court=court01')
    suite.start_cut(page)
    page.get_by_role('button', name=re.compile('Adicionar jogada')).click()
    if device == 'celular':
        page.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
    submit = page.locator('#arena-checkout-form button[type=submit]')
    # A slip in the address is pointed out, without stopping the payment.
    address = page.get_by_label('E-mail para o pagamento')
    address.press_sequentially('ana@gmial.com', delay=20)
    hint = page.get_by_role('button', name=re.compile('Você quis dizer'))
    expect(hint).to_be_visible()
    expect(submit).to_be_enabled()
    fits(page)
    page.screenshot(path=report / f'{device}-5a-sugestao.png', full_page=True)
    hint.click()
    expect(address).to_have_value('ana@gmail.com')
    expect(hint).to_have_count(0)
    page.locator('.purchase').get_by_role('button', name='Privacidade').click()
    privacy = page.get_by_role('dialog', name='Privacidade')
    expect(privacy).to_contain_text('Aqui guardamos só um resumo codificado')
    expect(privacy).to_contain_text('Arena Exemplo')
    fits(page)
    page.wait_for_timeout(400)
    expect(privacy.get_by_role('heading', name='Privacidade')).to_be_in_viewport()
    expect(privacy.get_by_text('Seus direitos')).to_be_visible()
    page.screenshot(path=report / f'{device}-5b-privacidade.png')
    page.keyboard.press('Escape')
    expect(privacy).to_have_count(0)
    expect(address).to_have_value('ana@gmail.com')
    suite.fill_email(page)
    notice = page.get_by_text(NOTICE, exact=True)
    expect(notice).to_be_visible()
    gap = submit.bounding_box()['y'] - (notice.bounding_box()['y'] + notice.bounding_box()['height'])
    assert 0 <= gap <= 24, f'O aviso das duas horas não está junto do botão ({gap}).'
    expect(page.locator('.purchase .support')).to_have_count(0)
    fits(page)
    page.screenshot(path=report / f'{device}-5-antes-de-pagar.png', full_page=True)
    submit.click()
    expect(page.get_by_text(NOTICE, exact=True)).to_be_visible()
    pay = page.get_by_role('button', name='Simular pagamento')
    expect(pay).to_be_enabled()
    pay.click()
    expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=120000)
    expect(page.locator('a.nativeDownload')).to_be_visible(timeout=15000)
    expect(page.get_by_text(re.compile(r'restam 1 h \d+ min'))).to_be_visible()
    expect(page.get_by_text(re.compile('link privado|código de recuperação|guarde', re.I))).to_have_count(0)
    expect(page.get_by_role('region', name='Pedido').get_by_role('link', name='Fale conosco pelo Instagram.')).to_have_attribute('href', INSTAGRAM)
    page.screenshot(path=report / f'{device}-6-pronto.png', full_page=True)
    everything = page.evaluate('JSON.stringify({...localStorage, ...sessionStorage}) + document.cookie')
    assert suite.EMAIL not in everything
    with store.connection() as db:
        bought = db.execute('SELECT * FROM orders').fetchone()
        assert db.execute('SELECT COUNT(DISTINCT contact), COUNT(*) FROM order_contacts').fetchone()[:] == (1, 1)
        contact = db.execute('SELECT contact FROM order_contacts').fetchone()[0]
    # Same browser: nothing to confirm.
    page.reload()
    page.get_by_role('button', name='Meus vídeos', exact=True).click()
    page.locator('.libraryItem').first.click()
    expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=20000)
    # A second purchase with the same address.
    page.get_by_role('button', name='Fazer nova compra').click()
    if device == 'celular':
        page.locator('.hours button').first.click()
    expect(page.locator('.editorHandle')).to_have_count(0)
    page.get_by_role('button', name='Começar recorte').click()
    page.get_by_role('slider', name='Fim da jogada').press('Shift+ArrowRight')
    page.get_by_role('button', name=re.compile('Adicionar jogada')).click()
    if device == 'celular':
        page.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
    suite.fill_email(page)
    submit.click()
    page.get_by_role('button', name='Simular pagamento').click()
    expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=120000)
    context.close()

    # More purchases of the same address, still being prepared or already over.
    def another(status, **ago):
        identifier = str(uuid4())
        ready = (datetime.now(UTC) - timedelta(**ago)).isoformat() if ago else None
        change('''INSERT INTO orders (id,token_hash,selection,duration_seconds,price_cents,currency,status,created_at,ready_at,payment_source)
            VALUES (?,?,?,30,250,'BRL','pending_payment',?,?,'simulated')''', identifier, uuid4().hex, bought['selection'], datetime.now(UTC).isoformat(), ready)
        change('INSERT INTO order_contacts VALUES (?,?,?)', identifier, contact, datetime.now(UTC).isoformat())
        # Never 'paid': the worker of this server would take it.
        change('UPDATE orders SET status=? WHERE id=?', status, identifier)
        return identifier
    preparing = another('processing')
    over = another('ready', hours=2, seconds=5)

    context = visit()
    page = context.new_page()
    page.goto(base + '/')
    page.get_by_role('button', name='Recuperar compra').click()
    panel = page.get_by_role('region', name='Recuperar compra')
    expect(panel).to_be_visible()
    expect(page.locator('.videoLibrary').get_by_role('link', name='Fale conosco pelo Instagram.')).to_have_attribute('href', INSTAGRAM)
    button = page.get_by_role('button', name='Receber código')
    expect(button).to_be_disabled()
    fits(page)
    page.screenshot(path=report / f'{device}-7-recuperar.png', full_page=True)
    # Nobody learns from the page whether an address has purchases.
    code = suite.ask_code(page, storage, suite.EMAIL.upper())
    field = page.get_by_label('Código de 6 dígitos')
    expect(field).to_be_focused()
    expect(page.get_by_role('button', name=re.compile('Reenviar em'))).to_be_disabled()
    expect(page.get_by_text('Nenhum pedido neste aparelho')).to_be_hidden()
    page.screenshot(path=report / f'{device}-8-codigo.png', full_page=True)
    suite.enter_code(page, f'{(int(code) + 1) % 10**6:06}')
    expect(page.get_by_text('Código incorreto ou vencido.')).to_be_visible()
    expect(field).to_have_value('')
    context.close()
    context = visit()
    page = context.new_page()
    page.goto(base + '/')
    page.get_by_role('button', name='Meus vídeos', exact=True).click()
    page.get_by_label('E-mail usado no pagamento').fill(suite.EMAIL)
    page.get_by_role('button', name='Receber código').click()
    expect(page.get_by_text('Aguarde um instante para pedir outro código.')).to_be_visible()  # seconds after the first
    limits.RESEND_SECONDS = 0
    page.reload()
    page.get_by_role('button', name='Meus vídeos', exact=True).click()
    code = suite.ask_code(page, storage)
    page.reload()  # the phone discards the tab while the customer reads the e-mail
    expect(page.get_by_label('Código de 6 dígitos')).to_be_visible(timeout=15000)
    used = page.evaluate("JSON.parse(sessionStorage.getItem('arena-replay.recovery.v1')).challenge")
    suite.enter_code(page, f' {code[:3]} {code[3:]} ')
    expect(page.get_by_role('heading', name='Suas compras')).to_be_focused(timeout=15000)
    expect(page.locator('.recovered')).to_have_count(3)
    assert visit().request.post(f'{base}/api/recovery/verify', data={'challenge': used, 'code': code}).status == 400, 'Código reutilizado.'
    expect(page.locator('.recovered').filter(has_text='Preparando seus vídeos…')).to_have_count(1)
    expect(page.get_by_text(re.compile(r'Baixe até \d\d:\d\d \(restam 1 h \d+ min\)\.'))).to_have_count(2)
    save = page.locator('.recovered a.nativeDownload')
    expect(save).to_have_count(2, timeout=15000)
    fits(page)
    page.screenshot(path=report / f'{device}-9-compras.png', full_page=True)
    with page.expect_download() as download:
        save.last.click()  # the oldest purchase comes last
    file = report / 'recuperado.mp4'
    download.value.save_as(file)
    assert abs(suite.probe_video(file).duration - 30) < .3
    file.unlink()
    with store.connection() as db:
        assert db.execute('SELECT ready_at FROM orders WHERE id=?', (bought['id'],)).fetchone()[0] == bought['ready_at'], 'A recuperação mudou o prazo.'
    # Ready while the customer looks: it appears by itself.
    (storage / 'exports' / 'orders' / preparing).mkdir()
    for source in (storage / 'exports' / 'orders' / bought['id']).iterdir():
        (storage / 'exports' / 'orders' / preparing / source.name).write_bytes(source.read_bytes())
    change("UPDATE orders SET status='ready', ready_at=? WHERE id=?", datetime.now(UTC).isoformat(), preparing)
    expect(save).to_have_count(3, timeout=15000)
    # The session belongs to this browser and to these orders only.
    cookies = {c['name']: c for c in context.cookies()}
    cookie = cookies[limits.COOKIE]
    assert cookie['httpOnly'] and cookie['sameSite'] == 'Strict' and cookie['path'] == '/api/recovery', cookie
    assert limits.COOKIE not in page.evaluate('document.cookie') and cookie['value'] not in page.evaluate('JSON.stringify({...localStorage, ...sessionStorage})')
    assert context.request.get(f'{base}/api/recovery/orders/{over}/files').status == 404
    stranger = visit()
    assert stranger.request.get(f"{base}/api/recovery/orders/{bought['id']}/files").status == 401
    stranger.close()
    page.reload()
    page.get_by_role('button', name='Meus vídeos', exact=True).click()
    expect(page.locator('.recovered')).to_have_count(3, timeout=15000)
    # The end of the two hours ends it here too.
    change('UPDATE orders SET ready_at=?', (datetime.now(UTC) - timedelta(hours=2, seconds=1)).isoformat())
    page.reload()
    page.get_by_role('button', name='Meus vídeos', exact=True).click()
    expect(page.get_by_text('Nenhum vídeo disponível')).to_be_visible(timeout=15000)
    expect(page.get_by_text(EMPTY)).to_be_visible()
    expired = page.locator('.recovery').inner_text()
    page.screenshot(path=report / f'{device}-10-nenhum.png', full_page=True)
    page.get_by_role('button', name='Usar outro e-mail').click()
    button = page.get_by_role('button', name='Receber código')
    expect(button).to_be_visible()
    page.wait_for_timeout(300)
    assert context.request.get(f'{base}/api/recovery/orders').status == 401
    suite.enter_code(page, suite.ask_code(page, storage, 'nunca-comprou@example.com'))
    expect(page.get_by_text(EMPTY)).to_be_visible(timeout=15000)
    assert page.locator('.recovery').inner_text() == expired, 'Compra vencida e inexistente aparecem diferentes.'
    page.get_by_role('button', name='Usar outro e-mail').click()
    # The right code, after its time.
    life, limits.CODE_SECONDS = limits.CODE_SECONDS, 2
    code = suite.ask_code(page, storage, 'tarde@example.com')
    page.wait_for_timeout(2100)
    suite.enter_code(page, code)
    expect(page.get_by_text('Código incorreto ou vencido.')).to_be_visible()
    limits.CODE_SECONDS = life
    page.get_by_role('button', name='Trocar e-mail').click()
    # The provider is down: said on the page, and it can be tried again at once.
    mailbox.unlink(); mailbox.mkdir()
    page.get_by_label('E-mail usado no pagamento').fill('outra@example.com')
    button.click()
    expect(page.get_by_text('Não foi possível enviar o código agora. Tente novamente.')).to_be_visible(timeout=15000)
    page.screenshot(path=report / f'{device}-11-falha-no-envio.png', full_page=True)
    mailbox.rmdir()
    code = suite.ask_code(page, storage, 'outra@example.com')
    for _ in range(4):
        suite.enter_code(page, f'{(int(code) + 1) % 10**6:06}')
        expect(page.get_by_text('Código incorreto ou vencido.')).to_be_visible()
        expect(page.get_by_label('Código de 6 dígitos')).to_be_enabled()
    suite.enter_code(page, f'{(int(code) + 1) % 10**6:06}')
    expect(page.get_by_text('Muitas tentativas. Peça um novo código.')).to_be_visible()
    context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--device', choices=DEVICES, required=True)
    parser.add_argument('--part', choices=('tutorial', 'recuperacao'), help='Só uma parte, para rodar lado a lado')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    os.environ['ARENA_INSTAGRAM_URL'] = INSTAGRAM
    os.environ['ARENA_PRIVACY_CONTROLLER'] = 'Arena Exemplo'
    passed = []
    with tempfile.TemporaryDirectory(prefix='rejogada-recuperacao-') as tmp:
        storage = Path(tmp) / 'storage'
        suite.fixture(storage)
        with suite.server(storage, suite.ROOT / 'frontend' / 'dist') as base, sync_playwright() as pw:
            browser = pw.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))

            def visit(first=False, **changes):
                context = browser.new_context(**{**options(pw, args.device), **changes})
                suite.no_external_requests(context, base, first_visit=first)
                return context
            if args.part != 'recuperacao':
                tutorial_case(visit, base, args.report, args.device)
                passed.append('tutorial')
            if args.part != 'tutorial':
                recovery_case(visit, base, args.report, args.device, storage)
                passed.append('recuperacao')
            browser.close()
    (args.report / 'resultado.json').write_text(json.dumps({'device': args.device, 'passed': passed, 'synthetic': True}))
    print('OK', args.device, *passed)


if __name__ == '__main__':
    main()
