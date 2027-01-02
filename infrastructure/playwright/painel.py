#!/usr/bin/env python3
"""Private panel with a full set of synthetic data: real numbers, states, alerts.

Writes only to a temporary directory. No real payment, camera or R2 is used:
the metrics files are the same ones each service writes in production.
"""
import argparse
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import random
import re
import tempfile
from threading import Event, Thread
from uuid import uuid4

import homologar as suite  # clears inherited production configuration first
from playwright.sync_api import expect, sync_playwright

from backend.media_delivery import write_metrics
from backend import support
from backend.orders import OrderStore
from backend.usage import USAGE_FILE
from recorder import health, maintenance
from recorder.continuous import ARENA_ZONE
from recorder.settings import Settings, save_settings

COURTS = health.COURTS


def money(cents):
    return f'{cents // 100:,}'.replace(',', '.') + f',{cents % 100:02d}'


def sales(storage, now):
    """Returns today's and the 30-day totals the panel must show."""
    store, rng = OrderStore(storage / 'database' / 'orders.sqlite3'), random.Random(7)
    today = now.astimezone(ARENA_ZONE).date()
    expected = {'today': 0, 'range': 0, 'refunded': 0, 'paid': 0}
    with store.connection() as db:
        db.execute("""CREATE TABLE pix_live (order_id TEXT PRIMARY KEY, provider_id TEXT UNIQUE, payment_id TEXT UNIQUE,
            state TEXT NOT NULL, qr TEXT, image TEXT, started_at TEXT NOT NULL)""")

        def add(created, status, cents, court, *, source='unknown', refund='none', ready=None, pix=None):
            identifier = str(uuid4())
            selection = {'court': court, 'mode': 'replay', 'delivery': 'combined', 'ranges': []}
            db.execute("""INSERT INTO orders(id,token_hash,selection,duration_seconds,price_cents,currency,status,created_at,ready_at,payment_hold,payment_source,refund_state)
                VALUES (?,?,?,?,?,'BRL',?,?,?,?,?,?)""", (identifier, uuid4().hex, OrderStore.canonical(selection), cents * 60 / 500, cents, status,
                created.isoformat(), ready and ready.isoformat(), int(bool(pix) and status == 'pending_payment'), source, refund))
            if pix:
                db.execute('INSERT INTO pix_live(order_id,provider_id,state,started_at) VALUES (?,?,?,?)', (identifier, 'ORD' + uuid4().hex.upper(), pix, created.isoformat()))
            if source == 'pix_live':
                day = created.astimezone(ARENA_ZONE).date()
                expected['today'] += cents * (day == today)
                if day > today - timedelta(days=30):
                    expected['range'] += cents
                    expected['paid'] += 1
                    expected['refunded'] += cents * (refund == 'confirmed')

        for back in range(1, 150):
            created = now - timedelta(days=back)
            for _ in range(rng.randint(2, 7) + 4 * (created.weekday() >= 4)):
                add(created, 'expired', rng.choice((250, 250, 350, 500, 500, 750, 5000)), rng.choices(COURTS, (5, 4, 3, 2))[0],
                    source='pix_live', ready=created + timedelta(minutes=2), pix='approved')
            if back % 3 == 0:
                add(created, 'expired', 250, 'court02', pix='review')
                add(created, 'expired', 500, 'court01')
        # Everything below was created moments ago, so it belongs to today.
        for cents, court in ((250, 'court01'), (500, 'court02'), (5000, 'court01'), (350, 'court03')):
            add(now, 'ready', cents, court, source='pix_live', ready=now, pix='approved')
        add(now, 'paid', 250, 'court04', source='pix_live', pix='approved')
        add(now, 'processing', 250, 'court04', source='pix_live', pix='approved')
        add(now, 'failed', 500, 'court01', source='pix_live', refund='confirmed', pix='approved')
        add(now, 'failed', 250, 'court02', source='pix_live', refund='submitted', pix='approved')
        add(now, 'pending_payment', 250, 'court03', pix='pending')
        add(now, 'pending_payment', 250, 'court03')
        add(now, 'paid', 9900, 'court04', source='simulated')
    return expected


def operation(storage, now):
    """A schedule that contains this moment, whatever the time of the run."""
    at = lambda hours: f'{(now + timedelta(hours=hours)).astimezone(ARENA_ZONE):%H:%M}'
    save_settings(storage, Settings(start=at(-5), weekend_start=at(-5), end=at(3), maintenance=at(5)))
    opening = now - timedelta(hours=5)
    for index, court in enumerate(COURTS):
        folder = storage / 'recordings' / court / f'{opening.astimezone(ARENA_ZONE):%Y-%m-%d}' / f'{opening:%Y%m%dT%H%M%S.%fZ}-0123abcd'
        folder.mkdir(parents=True)
        minutes = range(0, 180 if index == 2 else 299)
        (folder / 'segments.csv').write_text(''.join(f'{n:06d}.ts,{n * 60},{(n + 1) * 60}\n' for n in minutes))
        for n in minutes:
            (folder / f'{n:06d}.ts').write_bytes(b'x')
    broken = storage / 'recordings' / 'court02' / f'{opening.astimezone(ARENA_ZONE):%Y-%m-%d}' / 'quebrada'
    broken.mkdir()
    (broken / 'segments.csv').write_text('invalido\n')
    (storage / '.maintenance-last-success').write_text(f'{now.astimezone(ARENA_ZONE):%Y-%m-%d}\n')
    rng, days = random.Random(3), {}
    for back in range(20):
        hits, misses = rng.randint(120, 260), rng.randint(25, 70)
        days[(now.astimezone(ARENA_ZONE).date() - timedelta(days=back)).isoformat()] = {
            'preview_hits': hits, 'preview_misses': misses, 'r2_preview_responses': int(hits * .85), 'local_preview_responses': misses + int(hits * .15),
            'r2_download_responses': 14, 'local_download_responses': 5, 'r2_preview_fallbacks': 1, 'local_preview_bytes': misses * 2_000_000,
            'local_download_bytes': 90_000_000, 'r2_upload_bytes': 6_100_000_000, 'r2_class_a': 3400, 'r2_peak_bytes': 7_400_000_000}
    (storage / USAGE_FILE).write_text(json.dumps({'days': days}))


def provider(storage, stop):
    """Answers the panel's requests as the API does, with a refused charge."""
    store = OrderStore(storage / 'database' / 'orders.sqlite3')
    while not stop.wait(1):
        with store.connection() as db:
            for (oid,) in db.execute('SELECT order_id FROM payment_checks WHERE requested_at IS NOT NULL AND answered_at IS NULL').fetchall():
                now = datetime.now(UTC).isoformat()
                db.execute("UPDATE orders SET status='expired',payment_hold=0 WHERE id=?", (oid,))
                db.execute("""UPDATE payment_checks SET outcome='refused',detail='failed/failed/failed/processing_error',checked_at=?,answer='refused',answered_at=?
                    WHERE order_id=?""", (now, now, oid))
                for event in ('payment_refused', 'payment_check_refused'):
                    store.event(db, oid, event)


def payments(page, storage, report):
    """Each situation reads as itself; consulting tells what happened; provider alerts."""
    now, store = datetime.now(UTC), OrderStore(storage / 'database' / 'orders.sqlite3')
    with store.connection() as db:
        held = db.execute("SELECT id FROM orders WHERE status='pending_payment' AND payment_hold=1").fetchone()[0]
        ready = db.execute("SELECT id FROM orders WHERE status='ready' LIMIT 1").fetchone()[0]
        old = (now - timedelta(hours=3)).isoformat()
        db.execute("UPDATE pix_live SET state='review',started_at=? WHERE order_id=?", (old, held))
        db.execute("INSERT INTO payment_checks(order_id,outcome,detail,checked_at) VALUES (?,'analysis','processing/in_process/processing/in_process',?)", (held, now.isoformat()))
        db.execute("INSERT INTO payment_checks(order_id,outcome,checked_at,alert,alert_at) VALUES (?,'disputed',?,'disputed',?)", (ready, now.isoformat(), now.isoformat()))
        db.execute("INSERT INTO provider_health VALUES (1,'auth',?,?)", (now.isoformat(), now.isoformat()))
    page.set_viewport_size({'width': 1440, 'height': 900})
    page.get_by_role('button', name='Visão geral', exact=True).click()
    page.get_by_role('button', name='Atualizar').click()
    expect(page.locator('#alerts')).to_contain_text('não está aceitando a credencial')
    expect(page.locator('#attention')).to_contain_text('Pagamento contestado')
    expect(page.locator('#attention')).to_contain_text('Pagamento em análise')
    fits(page)
    page.screenshot(path=report / '7-pagamentos-atencao.png', full_page=True)
    page.locator('#attention .order', has_text='Pagamento em análise').get_by_role('button').click()
    detail = page.locator('#detail')
    expect(detail).to_contain_text('Pagamento em análise')
    page.screenshot(path=report / '8-consultar-pagamento.png')
    detail.get_by_role('button', name='Consultar pagamento').click()
    expect(detail.get_by_role('button', name='Consultando…')).to_be_disabled()
    expect(page.locator('#detailStatus')).to_contain_text('O pagamento foi recusado e nada foi recebido', timeout=15000)
    expect(detail).to_contain_text('Motivo informado: erro no processamento')
    expect(detail).to_contain_text('Resultado da consulta: recusado')
    expect(detail.get_by_role('button', name='Consultar pagamento')).to_have_count(0)
    text = detail.inner_text()
    assert not re.search(r'refused|failed|processing_error|payment_|review', text), text
    page.locator('#detail').screenshot(path=report / '9-resultado-consulta.png')
    page.set_viewport_size({'width': 390, 'height': 844})
    fits(page)
    page.locator('#detail').screenshot(path=report / 'mobile-8-resultado.png')
    page.set_viewport_size({'width': 1440, 'height': 900})
    page.get_by_role('button', name='Limpar').click()
    for name in ('Pagamento recusado', 'Reembolsado', 'Reembolso em andamento', 'Pagamento contestado'):
        expect(page.locator('#orders .tag', has_text=name).first).to_be_visible()
    page.set_viewport_size({'width': 390, 'height': 844})
    page.wait_for_timeout(250)
    fits(page)
    page.locator('#orders').screenshot(path=report / 'mobile-7-pedidos.png')
    with store.connection() as db:
        db.execute('DELETE FROM provider_health')


def heartbeat(storage, state, stop):
    """What the site, recorder and maintenance write by themselves."""
    while not stop.is_set():
        now = datetime.now(UTC)
        health.publish(storage, dict.fromkeys(COURTS, 'recording') | {'court03': state['court03']}, now)
        maintenance.publish_health(storage, 'already_done', now)
        if state['site']:
            group = {'bytes': 4_200_000, 'active': 1, 'completed': 40, 'interrupted': 2, 'limit_mbps': 24, 'stream_mbps': 3, 'mbps': 2.4}
            write_metrics(storage, {'updated_at': now.timestamp(), 'started_at': now.timestamp() - 3600, 'groups': {'preview': group, 'download': group},
                'encoder': {'mode': 'vaapi', 'hardware': 412, 'software': 0, 'fallback': 0, 'failed': 0, 'last_result': 'hardware', 'device_present': True},
                'r2': {'synced': True, 'synced_at': now.timestamp() - 90, 'preview_bytes': state['r2'], 'preview_objects': 3520, 'preview_limit_bytes': 9_000_000_000,
                       'next_expiry': now.timestamp() + 1200, 'order_bytes': 184_000_000, 'order_objects': 11, 'order_limit_bytes': 1_000_000_000,
                       'upload_mbps': 8, 'uploads': 90, 'deletes': 70, 'errors': 0}})
        stop.wait(3)


def fits(page):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'), 'Rolagem horizontal na página.'


def panel(page, base, password, expected, state, report):
    errors, calls = [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('console', lambda m: errors.append(m.text) if m.type == 'error' and '401' not in m.text else None)
    page.on('request', lambda r: calls.append(r.url.split('/api/admin/')[-1]) if '/api/admin/' in r.url else None)
    page.goto(base + '/admin')
    page.locator('#password').fill(password)
    page.get_by_role('button', name='Entrar', exact=True).click()
    # Home: alerts first, then money. Only the recorder problem and one refund.
    expect(page.locator('#alerts')).to_contain_text('Quadra 03')
    expect(page.locator('#attentionCount')).to_have_text('2 itens')
    expect(page.locator('#todayRevenue')).to_contain_text(money(expected['today']))
    expect(page.locator('#homeChart svg')).to_be_visible()
    expect(page.locator('#homeStatus > *')).to_have_count(7)
    fits(page)
    page.screenshot(path=report / '1-visao-geral.png', full_page=True)
    page.locator('#homeChart .hit').last.hover()
    expect(page.locator('#homeChart .tooltip')).to_contain_text(money(expected['today']))
    # Tests never mix with real money.
    page.locator('#home').get_by_role('button', name='Testes').click()
    expect(page.locator('#todayRevenue')).to_contain_text('99,00')
    page.locator('#home').get_by_role('button', name='Pix real').click()

    page.get_by_role('button', name='Vendas', exact=True).click()
    expect(page.locator('#rangeGross')).to_contain_text(money(expected['range']))
    expect(page.locator('#rangePaid')).to_have_text(str(expected['paid']))
    expect(page.locator('#netRefunded')).to_contain_text(money(expected['refunded']))
    expect(page.locator('#netAfter')).to_contain_text(money(expected['range'] - expected['refunded']))
    expect(page.locator('#netFees')).to_have_text('Não disponível')
    expect(page.locator('#courtSales .bar-row')).to_have_count(4)
    page.wait_for_timeout(300)
    page.screenshot(path=report / '2-vendas.png', full_page=True)
    page.get_by_role('button', name='Por mês').click()
    page.locator('#salesChart summary').click()
    expect(page.locator('#salesChart table tr')).to_have_count(13)
    fits(page)
    page.screenshot(path=report / '3-vendas-por-mes.png', full_page=True)

    page.get_by_role('button', name='Pedidos', exact=True).click()
    page.get_by_role('button', name='Hoje', exact=True).click()
    page.locator('#filterPayment').select_option('live')
    page.locator('#filterRefund').select_option('pending')
    page.get_by_role('button', name='Filtrar pedidos').click()
    expect(page.locator('#orders .order')).to_have_count(1)
    expect(page.locator('#orders')).to_contain_text('Quadra 02')
    page.get_by_role('button', name='Limpar').click()
    expect(page.locator('#orders .order')).to_have_count(20)
    page.get_by_role('button', name='7 dias', exact=True).click()
    expect(page.locator('#orders')).to_contain_text('Entregue, prazo encerrado')
    page.screenshot(path=report / '4-pedidos.png')

    page.get_by_role('button', name='Operação', exact=True).click()
    expect(page.locator('#courts .meter')).to_have_count(4)
    expect(page.locator('#courts .court').nth(2)).to_contain_text(re.compile(r'(59|60)(,\d)?%'))
    expect(page.locator('#courts .court').nth(1)).to_contain_text('1 sessão danificada isolada')
    expect(page.locator('#services .good')).to_have_count(3)
    expect(page.locator('#encoder')).to_have_text('Ativada e funcionando.')
    fits(page)
    page.wait_for_timeout(300)
    page.screenshot(path=report / '5-operacao.png', full_page=True)

    page.get_by_role('button', name='Nuvem R2', exact=True).click()
    expect(page.locator('#cloudMeters')).to_contain_text('6,3 GB de 9 GB')
    expect(page.locator('#deliveryChart svg')).to_be_visible()
    expect(page.locator('#allowance .meter')).to_have_count(3)
    fits(page)
    page.wait_for_timeout(300)
    page.screenshot(path=report / '6-nuvem-r2.png', full_page=True)
    # Moving between sections reuses the last answers.
    asked = [c for c in calls if c.startswith(('sales', 'monitoring'))]
    for name in ('Visão geral', 'Operação', 'Nuvem R2', 'Vendas'):
        page.get_by_role('button', name=name, exact=True).click()
    page.wait_for_timeout(400)
    assert [c for c in calls if c.startswith(('sales', 'monitoring'))] == asked, calls
    assert len(asked) == len(set(asked)), asked

    # Limits and a silent site become alerts, without inventing current values.
    state['r2'] = 8_700_000_000
    page.wait_for_timeout(3500)
    page.get_by_role('button', name='Atualizar').click()
    page.get_by_role('button', name='Visão geral', exact=True).click()
    expect(page.locator('#alerts')).to_contain_text('96,7% do limite')
    state['site'] = False
    old = datetime.now(UTC).timestamp() - 600
    page.wait_for_timeout(3500)
    write_metrics(state['storage'], {'updated_at': old})
    page.get_by_role('button', name='Atualizar').click()
    expect(page.locator('#alerts')).to_contain_text('Sem comunicação desde')
    page.get_by_role('button', name='Nuvem R2', exact=True).click()
    expect(page.locator('#cloudTag')).to_have_text('Sem dados')
    state['site'] = True
    state['r2'] = 6_300_000_000
    page.wait_for_timeout(3500)
    page.get_by_role('button', name='Atualizar').click()
    expect(page.locator('#cloudTag')).to_have_text('Conectada')

    page.set_viewport_size({'width': 390, 'height': 844})
    for number, name in enumerate(('Visão geral', 'Vendas', 'Pedidos', 'Operação', 'Nuvem R2', 'Configurações'), 1):
        page.get_by_role('button', name=name, exact=True).click()
        page.wait_for_timeout(250)
        fits(page)
        small = page.evaluate("""() => [...document.querySelectorAll('main button,main input,main select')].filter(e => e.checkVisibility())
          .map(e => [e.innerText || e.id, e.getBoundingClientRect().height]).filter(([, h]) => h < 32)""")
        assert not small, small
        page.screenshot(path=report / f'mobile-{number}.png', full_page=name != 'Pedidos')
    payments(page, state['storage'], report)
    page.get_by_role('button', name='Sair', exact=True).click()
    expect(page.locator('#login')).to_be_visible()
    # Signing out leaves no business data in the page.
    left = page.evaluate("document.querySelector('#dashboard').textContent")
    assert money(expected['range']) not in left and 'R$' not in left, left
    for path in ('sales', 'monitoring', 'overview'):
        assert page.request.get(f'{base}/api/admin/{path}').status == 401
    assert not errors, errors


def service(page, base, password, storage, report):
    """A customer's request reaches the panel, is answered once and leaves the attention list."""
    with OrderStore(storage / 'database' / 'orders.sqlite3').connection() as db:
        order = db.execute('SELECT id FROM orders').fetchone()[0]
        support.Desk().open(db, str(uuid4()), 'cancelamento', 'Quero desistir. <img src=x>', order, 'teste')
    page.goto(base + '/admin')
    page.locator('#password').fill(password)
    page.get_by_role('button', name='Entrar').click()
    expect(page.locator('#alerts')).to_contain_text('1 solicitação sem resposta')
    page.locator('#navOrders').click()
    request = page.locator('#support .request')
    expect(request).to_contain_text('Quero desistir. <img src=x>')
    expect(page.locator('#supportCount')).to_have_text('1 sem resposta')
    request.get_by_label('Resposta ao cliente').fill('Reembolso solicitado no Mercado Pago.')
    page.screenshot(path=report / 'atendimento.png')
    page.once('dialog', lambda d: d.accept())
    request.get_by_role('button', name='Enviar resposta').click()
    expect(page.locator('#supportNotice')).to_have_text('Resposta enviada.')
    expect(request).to_contain_text('Reembolso solicitado no Mercado Pago.')
    expect(request.get_by_role('textbox')).to_have_count(0)
    expect(page.locator('#alerts')).not_to_contain_text('sem resposta')
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    page.screenshot(path=report / 'atendimento-celular.png')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium')
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--scale', type=float, default=1)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix='rejogada-painel-') as tmp, sync_playwright() as pw:
        storage, password, now = Path(tmp) / 'admin', uuid4().hex, datetime.now(UTC)
        suite.provision(storage, password)
        expected = sales(storage, now)
        operation(storage, now)
        state, stop = {'court03': 'stalled', 'r2': 6_300_000_000, 'site': True, 'storage': storage}, Event()
        writer = Thread(target=heartbeat, args=(storage, state, stop))
        writer.start()
        answers = Thread(target=provider, args=(storage, stop))
        answers.start()
        browser = pw.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))
        try:
            with suite.server(storage, suite.ROOT / 'frontend' / 'dist', admin=True) as base:
                context = browser.new_context(locale='pt-BR', viewport={'width': 1440, 'height': 900}, device_scale_factor=args.scale)
                suite.no_external_requests(context, base)
                panel(context.new_page(), base, password, expected, state, args.report)
                service(context.new_page(), base, password, storage, args.report)
                print('OK painel', flush=True)
        finally:
            stop.set()
            writer.join()
            answers.join()
            browser.close()
    (args.report / 'resultado.json').write_text(json.dumps({'painel': 'passed', 'synthetic': True}))


if __name__ == '__main__':
    main()
