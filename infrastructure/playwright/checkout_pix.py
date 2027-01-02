#!/usr/bin/env python3
"""One-tap Pix checkout with a synthetic production-shaped provider.

Complements homologar.py, whose scenarios use simulated payments. Nothing here
reaches Mercado Pago: the provider below answers in memory.
"""
import argparse
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlsplit

import homologar as base_suite  # clears inherited production configuration first
from backend.orders import OrderStore
from backend.pix_live import MercadoPagoProduction
from backend.pix_sandbox import PixError
from backend.pilot_server import create_pilot_app
from playwright.sync_api import expect, sync_playwright

SELLER, APPLICATION = '12345', '67890'
EMAIL = 'comprador@example.com'


class Provider(MercadoPagoProduction):
    def __init__(self):
        super().__init__('APP_USR' + 'x' * 20, SELLER, APPLICATION, accept_new=True)
        self.references, self.paid, self.creates, self.lose_next, self.refused = {}, False, 0, False, False

    def _request(self, path, body=None, key=None):
        if path == '/v1/orders':
            self.creates += 1
            identifier = f'ORD01J49MMW3SSBK5PSV3DFR{self.creates:05}'
            self.references[identifier] = key
            if self.lose_next:
                raise PixError('synthetic lost response')
            return {'id': identifier}
        if path.startswith('/v1/orders?'):
            return {'data': [], 'paging': {'total': '0'}}  # reference search still unaware
        identifier = path.rsplit('/', 1)[1]
        status, detail, paid = ('processed', 'accredited', '2.50') if self.paid else ('action_required', 'waiting_transfer', '0.00')
        status, detail = ('failed', 'failed') if self.refused else (status, detail)
        return {'id': identifier, 'external_reference': self.references[identifier], 'country_code': 'BRA', 'type': 'online',
                'currency_id': 'BRL', 'user_id': SELLER, 'integration_data': {'application_id': APPLICATION},
                'total_amount': '2.50', 'total_paid_amount': paid, 'status': status, 'status_detail': detail,
                'transactions': {'payments': [{'id': 'PAY' + identifier[3:], 'amount': '2.50', 'paid_amount': paid,
                    'status': status, 'status_detail': detail, 'payment_method': {'id': 'pix', 'type': 'bank_transfer',
                    'qr_code': '000201synthetic', 'ticket_url': 'https://www.mercadopago.com.br/payments/example/ticket'}}]}}


def choose(page, base, posts):
    page.on('request', lambda r: posts.append(urlsplit(r.url).path) if r.method == 'POST' and '/orders' in r.url else None)
    base_suite.open_site(page, base)
    expect(page.locator('footer')).to_contain_text('Pagamento por Pix.')
    expect(page.locator('body')).not_to_contain_text('Ambiente de teste')
    base_suite.start_cut(page)
    page.get_by_role('button', name=re.compile('Adicionar jogada')).click()
    page.locator('.mobileCartBar').get_by_role('button', name='Continuar').click()
    submit = page.locator('#arena-checkout-form button[type=submit]')
    expect(submit).to_have_text('Pagar com Pix')
    expect(submit).to_be_disabled()  # needs the e-mail required by the provider
    page.get_by_label('E-mail para o pagamento').fill(EMAIL)
    expect(submit).to_be_disabled()  # and the acceptance of the terms
    base_suite.agree(page)
    expect(submit).to_be_enabled()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
    return submit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    base_suite.os.environ['ARENA_SPECULATIVE_EXPORT'] = '1'
    provider = Provider()
    base_suite.create_pilot_app = lambda dist, storage, **_: create_pilot_app(
        dist, storage, test_payments=False, pix_provider=provider, pix_webhook_secret='synthetic-signature-secret', legal=base_suite.approved_documents())
    with tempfile.TemporaryDirectory(prefix='rejogada-pix-') as tmp:
        storage = Path(tmp) / 'storage'
        base_suite.fixture(storage)
        with base_suite.server(storage, base_suite.ROOT / 'frontend' / 'dist') as base, sync_playwright() as pw:
            store = OrderStore(storage / 'database' / 'orders.sqlite3')
            def rows(sql):
                with store.connection() as db:
                    return [tuple(r) for r in db.execute(sql)]
            browser = pw.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))
            device = {**pw.devices['Pixel 7'], 'locale': 'pt-BR'}

            context = browser.new_context(**device); base_suite.no_external_requests(context, base)
            page, posts, errors = context.new_page(), [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            submit = choose(page, base, posts)
            page.screenshot(path=args.report / 'antes-de-pagar.png', full_page=True)
            assert not posts and rows('SELECT COUNT(*) FROM orders') == [(0,)], 'Pedido criado antes de Pagar com Pix.'
            submit.dblclick()
            expect(page.get_by_label('Pix Copia e Cola')).to_be_visible(timeout=20000)
            identifier = rows('SELECT id FROM orders')[0][0]
            assert posts == ['/api/courts/court01/orders', f'/api/orders/{identifier}/pix'] and provider.creates == 1, posts
            page.screenshot(path=args.report / 'pix-gerado.png', full_page=True)
            context.grant_permissions(['clipboard-read', 'clipboard-write'])
            page.get_by_role('button', name='Copiar código Pix').click()
            expect(page.get_by_role('button', name='Código copiado')).to_be_visible()
            assert page.evaluate('navigator.clipboard.readText()') == '000201synthetic'
            expect(page.get_by_text('Pague até', exact=False)).to_be_visible()
            assert EMAIL not in page.evaluate('JSON.stringify({...localStorage,...sessionStorage})')
            deadline = time.monotonic() + 60
            while rows('SELECT state FROM speculative') != [('done',)]:
                assert time.monotonic() < deadline, 'Exportação antecipada não concluída durante o pagamento.'
                page.wait_for_timeout(200)
            assert rows('SELECT status FROM orders') == [('pending_payment',)]
            token = page.evaluate("Object.values(localStorage).map(v=>v.match(/[0-9a-f]{8}-[0-9a-f-]{27}/)?.[0]).find(Boolean)")
            assert page.request.get(f'{base}/api/orders/{identifier}/files', headers={'X-Order-Token': token}).status == 409
            provider.paid = True
            expect(page.get_by_role('heading', name='Disponível para download')).to_be_visible(timeout=60000)
            assert provider.creates == 1 and not errors, errors
            context.close()

            # Refused by the provider: the order closes by itself and says nothing was charged.
            provider.paid = False
            context = browser.new_context(**device); base_suite.no_external_requests(context, base)
            page = context.new_page()
            choose(page, base, []).click()
            expect(page.get_by_label('Pix Copia e Cola')).to_be_visible(timeout=20000)
            provider.refused = True
            expect(page.get_by_text('O pagamento foi recusado. Nada foi cobrado.', exact=False)).to_be_visible(timeout=30000)
            page.screenshot(path=args.report / 'recusado.png', full_page=True)
            assert provider.creates == 2 and rows("SELECT payment_hold FROM orders WHERE status='expired'") == [(0,)]
            provider.refused = False
            context.close()

            # Lost response: the buyer is told to wait and cannot charge twice.
            provider.paid, provider.lose_next = False, True
            context = browser.new_context(**device); base_suite.no_external_requests(context, base)
            page, posts = context.new_page(), []
            choose(page, base, posts).click()
            expect(page.get_by_text('não crie outra cobrança', exact=False).first).to_be_visible(timeout=20000)
            expect(page.get_by_role('button', name='Pagar com Pix')).to_have_count(0)
            page.screenshot(path=args.report / 'resultado-incerto.png', full_page=True)
            assert provider.creates == 3 and rows('SELECT COUNT(*) FROM orders') == [(3,)]
            assert rows("SELECT payment_hold FROM orders WHERE status='pending_payment'") == [(1,)]
            context.close(); browser.close()
    (args.report / 'resultado.json').write_text(json.dumps({'checkout_pix': 'passed', 'synthetic': True}))
    print('OK checkout-pix')


if __name__ == '__main__':
    main()
