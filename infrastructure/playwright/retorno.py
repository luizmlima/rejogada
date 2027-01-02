#!/usr/bin/env python3
"""After the payment: the customer leaves, loses the connection, comes back or uses another
device. Synthetic Pix provider; nothing here reaches Mercado Pago.

Chromium on a computer: it shows what the page and the server do, not how the download
manager of a real Android or iPhone behaves.
"""
import argparse
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import re
import tempfile
import time

import homologar as base_suite  # clears inherited production configuration first
from backend.orders import OrderStore
from backend.pilot_server import create_pilot_app
from checkout_pix import Provider, choose
from playwright.sync_api import expect, sync_playwright

READY = 'Disponível para download'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    base_suite.os.environ['ARENA_EMAIL_PROVIDER'] = 'resend'  # real Pix refuses the test mailbox; never contacted here
    base_suite.os.environ.update(ARENA_EMAIL_API_KEY='re_' + 'x' * 20, ARENA_EMAIL_FROM='Rejogada <codigo@example.com>')
    provider, passed = Provider(), []
    base_suite.create_pilot_app = lambda dist, storage, **_: create_pilot_app(
        dist, storage, test_payments=False, pix_provider=provider, pix_webhook_secret='synthetic-signature-secret', legal=base_suite.approved_documents())
    with tempfile.TemporaryDirectory(prefix='rejogada-retorno-') as tmp:
        storage = Path(tmp) / 'storage'
        base_suite.fixture(storage)
        with base_suite.server(storage, base_suite.ROOT / 'frontend' / 'dist') as base, sync_playwright() as pw:
            store = OrderStore(storage / 'database' / 'orders.sqlite3')

            def rows(sql, *values):
                with store.connection() as db:
                    return [tuple(r) for r in db.execute(sql, values)]

            def delivered(identifier):
                deadline = time.monotonic() + 90
                while rows('SELECT status FROM orders WHERE id=?', identifier) != [('ready',)]:
                    assert time.monotonic() < deadline, 'O servidor não concluiu a compra sozinho.'
                    time.sleep(.2)

            def ready(page, timeout=20000):
                expect(page.get_by_role('heading', name=READY)).to_be_visible(timeout=timeout)
                expect(page.locator('a.nativeDownload')).to_have_attribute('href', re.compile('/api/downloads/'), timeout=15000)

            def case(name):
                passed.append(name)
                print('OK', name, flush=True)

            browser = pw.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))
            phone = {**pw.devices['Pixel 7'], 'locale': 'pt-BR'}

            def visit(device=phone):
                context, downloads = browser.new_context(**device), []
                base_suite.no_external_requests(context, base)
                context.on('page', lambda page: page.on('download', downloads.append))
                return context, downloads

            def buy(context):
                provider.paid = False
                page = context.new_page()
                choose(page, base, []).click()
                expect(page.get_by_label('Pix Copia e Cola')).to_be_visible(timeout=20000)
                return page, rows('SELECT id FROM orders ORDER BY created_at DESC LIMIT 1')[0][0]

            # 1. The browser discards the page in the bank's app; then it is closed for good.
            context, downloads = visit()
            page, identifier = buy(context)
            page.close()
            page = context.new_page()
            page.goto(base + '/')
            expect(page.get_by_label('Pix Copia e Cola')).to_be_visible(timeout=20000)
            page.close()
            provider.paid = True
            delivered(identifier)
            case('página fechada: o servidor confirmou e exportou')
            page = context.new_page()
            page.goto(base + '/')
            ready(page)
            expect(page.get_by_text('Pedimos ao navegador para baixar o vídeo.', exact=False)).to_be_visible()
            expect(page.get_by_text(re.compile(r'restam 1 h \d+ min'))).to_be_visible()
            page.wait_for_timeout(1000)
            assert len(downloads) == 1, downloads
            file = args.report / 'automatico.mp4'
            downloads[0].save_as(file)
            assert abs(base_suite.probe_video(file).duration - 30) < .3
            page.screenshot(path=args.report / 'pronto-celular.png', full_page=True)
            case('ao voltar: pedido reaberto e um download automático')
            page.reload()
            ready(page)
            other = context.new_page()
            other.goto(base + '/')
            ready(other)
            page.wait_for_timeout(1500)
            assert len(downloads) == 1, 'Download automático repetido.'
            with other.expect_download() as again:
                other.locator('a.nativeDownload').click()
            assert again.value.failure() is None
            other.reload()
            expect(other.get_by_role('heading', name='Encontre sua partida')).to_be_visible(timeout=15000)
            expect(other.get_by_role('region', name='Pedido')).to_have_count(0)
            case('recarregar e outra aba não repetem; baixar de novo continua possível')
            token = page.evaluate("JSON.parse(localStorage['arena-replay.checkout.v1'])[0].token")
            assert token not in page.evaluate("localStorage['arena-replay.downloads.v1']")
            context.close()

            # 2. Another browser, by the link alone: no account, no charge, no surprise download.
            context, downloads = visit({'viewport': {'width': 1280, 'height': 900}, 'locale': 'pt-BR'})
            page = context.new_page()
            page.goto(f'{base}/#recuperar={token}')
            ready(page)
            assert token not in page.url and token not in page.evaluate('location.hash')
            page.wait_for_timeout(1000)
            assert not downloads, downloads
            with page.expect_download() as chosen:
                page.locator('a.nativeDownload').click()
            assert chosen.value.failure() is None
            page.screenshot(path=args.report / 'pronto-computador.png', full_page=True)
            case('link de versões anteriores ainda abre em outro navegador')

            # 3. The two hours start when the video is ready and end for every device.
            def ready_since(**ago):
                with store.connection() as db:
                    db.execute('UPDATE orders SET ready_at=? WHERE id=?', ((datetime.now(UTC) - timedelta(**ago)).isoformat(), identifier))
            ready_since(hours=1, minutes=54, seconds=30)
            page.reload()
            page.goto(f'{base}/#recuperar={token}')
            expect(page.get_by_text('restam 5 min', exact=False)).to_be_visible(timeout=15000)
            ready_since(hours=2, seconds=1)
            page.get_by_text('Detalhes do pedido').click()
            page.get_by_role('button', name='Atualizar status').click()
            expect(page.get_by_text('O prazo de 2 horas para baixar este vídeo terminou.', exact=False)).to_be_visible(timeout=15000)
            expect(page.locator('a.nativeDownload')).to_have_count(0)
            context.close()
            case('tempo restante e fim do prazo')

            # 4. Two tabs waiting, connection lost during the payment.
            context, downloads = visit()
            page, identifier = buy(context)
            second = context.new_page()
            second.goto(base + '/')
            expect(second.get_by_label('Pix Copia e Cola')).to_be_visible(timeout=20000)
            context.set_offline(True)
            provider.paid = True
            delivered(identifier)
            page.wait_for_timeout(6000)  # a failed query in between must not end the polling
            begun = time.monotonic()
            context.set_offline(False)
            ready(page, 4000)
            returned = time.monotonic() - begun
            ready(second)
            page.wait_for_timeout(1500)
            assert len(downloads) == 1, downloads
            context.close()
            case(f'conexão de volta: estado atual em {returned:.1f} s, um download com duas abas')

            # 5. Opening the page without connection does not lose the purchase.
            context, downloads = visit()
            page, identifier = buy(context)
            failing = re.compile(r'/api/orders/[0-9a-f-]{36}$')
            context.route(failing, lambda route: route.abort())
            page.reload()
            expect(page.get_by_role('heading', name='Pedido salvo, consulta indisponível')).to_be_visible(timeout=20000)
            context.unroute(failing)
            page.evaluate("dispatchEvent(new Event('online'))")
            expect(page.get_by_label('Pix Copia e Cola')).to_be_visible(timeout=5000)

            # 6. What is said while the video is prepared (state shown by the page only).
            def preparing(route):
                answer = route.fetch()
                route.fulfill(response=answer, json=answer.json() | {'status': 'processing'})
            context.route(failing, preparing)
            expect(page.get_by_text('Pode guardar o celular e continuar jogando.')).to_be_visible(timeout=15000)
            expect(page.locator('.purchase').get_by_text('use Recuperar compra com o e-mail do pagamento', exact=False)).to_be_visible()
            expect(page.get_by_label('Link privado')).to_have_count(0)
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
            page.screenshot(path=args.report / 'preparando-celular.png', full_page=True)
            context.close()
            case('sem conexão ao abrir; aviso durante o preparo')

            assert provider.creates == 3 and rows('SELECT COUNT(*) FROM orders') == [(3,)], 'Cobrança ou pedido a mais.'
            browser.close()
    (args.report / 'resultado.json').write_text(json.dumps({'retorno': passed, 'synthetic': True}, ensure_ascii=False))
    print('OK retorno')


if __name__ == '__main__':
    main()
