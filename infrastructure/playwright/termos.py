#!/usr/bin/env python3
"""Terms and privacy pages, the acceptance that precedes any payment and the service page.

Synthetic recording and simulated payments: nothing leaves this computer.
"""
import argparse
import os
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(Path(__file__).parent))
import homologar as suite
from homologar import expect, sync_playwright
from backend.legal import Legal
from backend.orders import OrderStore

DEVICES = {'celular': ('Pixel 7', {}), 'iphone': ('iPhone 13', {}), 'computador': (None, {'viewport': {'width': 1440, 'height': 900}})}


def fits(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), 'A página passou da largura da tela.'


def opened(page, link, heading):
    """Opens beside the purchase, never over it."""
    with page.context.expect_page() as tab:
        link.click()
    other = tab.value
    expect(other.get_by_role('heading', name=heading, level=1)).to_be_visible()
    fits(other)
    return other


def flow(browser, pw, device, base, storage, report):
    name, options = DEVICES[device]
    context = browser.new_context(**({**pw.devices[name]} if name else {}) | options | {'locale': 'pt-BR', 'accept_downloads': True})
    suite.no_external_requests(context, base)
    page, errors, paid = context.new_page(), [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', lambda r: paid.append(r.post_data_json) if r.url.endswith('/simulate-payment') else None)
    suite.open_site(page, base)
    footer = page.locator('footer')
    if not footer.is_visible():  # a phone that found a single recording starts at the cut
        page.get_by_role('button', name='Encontrar', exact=True).click()
    footer.scroll_into_view_if_needed()
    page.screenshot(path=report / f'{device}-1-rodape.png')
    for link, heading in (('Termos', 'Termos de Uso e Compra'), ('Privacidade', 'Política de Privacidade'), ('Atendimento', 'Atendimento')):
        other = opened(page, footer.get_by_role('link', name=link, exact=True), heading)
        if link != 'Atendimento':
            expect(other.get_by_text('Versão preliminar.')).to_be_visible()
            other.screenshot(path=report / f'{device}-2-{link.lower()}.png')
        other.close()

    if device != 'computador' and not page.locator('.cutter').is_visible():
        page.locator('.hours button').first.click()
    suite.start_cut(page)
    page.get_by_role('button', name=re.compile('Adicionar jogada')).click()
    if device != 'computador':
        page.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
    submit = page.locator('#arena-checkout-form button[type=submit]')
    box = page.get_by_role('checkbox', name=re.compile('Aceito os Termos'))
    page.get_by_label('E-mail para o pagamento').fill(suite.EMAIL)
    expect(box).not_to_be_checked()
    expect(submit).to_be_disabled()
    fits(page)
    page.screenshot(path=report / f'{device}-3-sem-aceite.png', full_page=True)
    # Reading the document neither ticks the box nor loses the purchase.
    opened(page, page.locator('.terms').get_by_role('link', name='Termos de Uso e Compra'), 'Termos de Uso e Compra').close()
    expect(box).not_to_be_checked()
    expect(page.get_by_label('E-mail para o pagamento')).to_have_value(suite.EMAIL)
    expect(page.locator('.cartClip, .cartRow').first).to_be_visible()
    expect(submit).to_be_disabled()
    size = page.locator('.terms').bounding_box()
    assert size['height'] >= 44, 'Alvo de toque pequeno.'
    box.focus()
    page.keyboard.press('Space')
    expect(box).to_be_checked()
    expect(submit).to_be_enabled()
    page.screenshot(path=report / f'{device}-4-com-aceite.png', full_page=True)
    box.uncheck()
    expect(submit).to_be_disabled()
    box.check()
    submit.click()
    pay = page.get_by_role('button', name='Simular pagamento')
    expect(pay).to_be_enabled()
    # The same acceptance follows to the confirmation, and can still be taken back.
    box.uncheck()
    expect(pay).to_be_disabled()
    box.check()
    # A version published meanwhile is never taken as accepted.
    page.route('**/simulate-payment', lambda route: route.continue_(post_data={'email': suite.EMAIL, 'accepted': {'termos': '0' * 24, 'privacidade': '0' * 24}}))
    pay.click()
    expect(page.get_by_text('Os termos mudaram desde que você abriu o site', exact=False)).to_be_visible()
    page.unroute('**/simulate-payment')
    pay.click()
    expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=120000)
    legal = Legal().current()
    assert paid[-1]['accepted'] == {k: legal[k] for k in ('termos', 'privacidade')}

    page.locator('.orderSummary').get_by_text('Detalhes do pedido').click()
    expect(page.get_by_text(re.compile('Termos aceitos em'))).to_be_visible()
    fits(page)
    page.screenshot(path=report / f'{device}-5-detalhes.png', full_page=True)
    opened(page, page.get_by_role('link', name='Ler termos'), 'Termos de Uso e Compra').close()
    with page.expect_download() as saved:
        page.get_by_role('link', name='Salvar termos').click()
    copy = Path(saved.value.path()).read_text(encoding='utf-8')
    assert legal['termos'] in copy and saved.value.suggested_filename.endswith('.html')

    store = OrderStore(storage / 'database' / 'orders.sqlite3')
    with store.connection() as db:
        order, terms, at = db.execute('SELECT order_id,terms,accepted_at FROM order_acceptances ORDER BY accepted_at DESC').fetchone()
        assert terms == legal['termos'] and at

    service = opened(page, page.locator('.orderSummary .support').get_by_role('link', name='Abra o Atendimento.'), 'Atendimento')
    service.on('pageerror', lambda e: errors.append(str(e)))
    expect(service.get_by_label('Compra')).to_have_value(order)
    title, form = service.get_by_role('heading', level=1).bounding_box(), service.locator('form').first.bounding_box()
    assert form['y'] >= title['y'] + title['height'] and abs(form['x'] - title['x']) < 2, 'O formulário não está abaixo do título.'
    service.get_by_label('Assunto').select_option('cancelamento')
    send = service.get_by_role('button', name='Enviar')
    expect(send).to_be_disabled()
    service.get_by_label('Mensagem').fill('Quero desistir da compra.')
    service.screenshot(path=report / f'{device}-6-atendimento.png', full_page=True)
    send.click()
    expect(service.get_by_role('heading', name='Recebemos sua solicitação')).to_be_focused()
    expect(service.get_by_text('Aguardando resposta')).to_be_visible()
    with store.connection() as db:
        protocol, tied = db.execute('SELECT protocol,order_id FROM support_requests ORDER BY id DESC').fetchone()
        assert tied == order
        db.execute("UPDATE support_requests SET answer='Reembolso feito.', answered_at=created_at WHERE protocol=?", (protocol,))
    service.reload()
    expect(service.get_by_text('Reembolso feito.')).to_be_visible()
    fits(service)
    service.screenshot(path=report / f'{device}-7-resposta.png', full_page=True)
    context.close()
    # On another device, only with the protocol.
    context = browser.new_context(locale='pt-BR')
    suite.no_external_requests(context, base)
    page = context.new_page()
    page.goto(base + '/atendimento')
    page.get_by_text('Consultar por protocolo').click()
    page.get_by_label('Protocolo').fill('AAAA-AAAA-AAAA')
    page.get_by_role('button', name='Consultar', exact=True).click()
    expect(page.get_by_text('Protocolo não encontrado. Confira os caracteres.')).to_be_visible()
    page.get_by_label('Protocolo').fill(protocol.lower())
    page.get_by_role('button', name='Consultar', exact=True).click()
    expect(page.get_by_text('Reembolso feito.')).to_be_visible()
    context.close()
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--device', choices=DEVICES, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    os.environ['ARENA_INSTAGRAM_URL'] = 'https://www.instagram.com/perfil.exemplo/'
    with tempfile.TemporaryDirectory(prefix='rejogada-termos-') as tmp:
        storage = Path(tmp) / 'storage'
        suite.fixture(storage)
        with suite.server(storage, ROOT / 'frontend' / 'dist') as base, sync_playwright() as pw:
            browser = pw.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))
            flow(browser, pw, args.device, base, storage, args.report)
            browser.close()
    print('OK termos', args.device)


if __name__ == '__main__':
    main()
