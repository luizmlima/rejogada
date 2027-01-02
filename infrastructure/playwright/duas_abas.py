#!/usr/bin/env python3
"""Two tabs waiting for the same purchase: one automatic download, and the button always works.

First only the decision, hundreds of simultaneous times, next to the former one (lock shared
by the tabs plus localStorage), which has to fail for this check to mean anything. Then the
real page. Synthetic Pix provider; nothing here reaches Mercado Pago.

--dist: another build, for instance the previous version, to see the page itself fail.
"""
import argparse
import json
from pathlib import Path
import tempfile
import time

import homologar as base_suite  # clears inherited production configuration first
from backend.orders import OrderStore
from backend.pilot_server import create_pilot_app
from checkout_pix import Provider, choose
from playwright.sync_api import expect, sync_playwright
from starlette.responses import Response

READY = 'Disponível para download'
MODULE = (base_suite.ROOT / 'frontend' / 'src' / 'autoDownload.mjs').read_text()
AT = 'const until=async at=>{while(Date.now()<at)await new Promise(r=>setTimeout(r));};'
DECIDE = '''async ([name,rounds,at])=>{''' + AT + '''
 const m=await import('/decisao.mjs'),won=[];
 const former=id=>navigator.locks.request('old',()=>{if(m.downloadStates(localStorage)[id]!=='waiting')return false;
  localStorage.setItem(m.DOWNLOADS_KEY,JSON.stringify({...m.downloadStates(localStorage),[id]:'tried'}));return true;});
 const current=id=>m.claimDownload(localStorage,id);
 for(let i=0;i<rounds;i++){const id=name+i;m.awaitDownload(localStorage,id);await until(at+i*30);won.push(await (name==='antiga'?former:current)(id));}
 return won;}'''
# Counts what the page asks the browser to download, without downloading it again.
COUNT = '''()=>{window.asked=[];HTMLAnchorElement.prototype.click=function(){window.asked.push(this.href);};}'''
AGAIN = '''async ([ids,at])=>{''' + AT + '''
 localStorage.setItem('arena-replay.downloads.v1',JSON.stringify(Object.fromEntries(ids.map(id=>[id,'waiting']))));
 await until(at);document.dispatchEvent(new Event('visibilitychange'));}'''
FORGET = '''()=>new Promise(done=>{const o=indexedDB.open('arena-replay-downloads',1);o.onupgradeneeded=()=>o.result.createObjectStore('orders');
 o.onsuccess=()=>{const t=o.result.transaction('orders','readwrite');t.objectStore('orders').clear();t.oncomplete=()=>{o.result.close();done();};};})'''


def together(pages, script, *values):
    """The same script in every tab at once: started in all of them, then collected."""
    at = int(time.time() * 1000) + 120
    for page in pages:
        page.evaluate(f'values=>{{window.result=({script})(values);}}', [*values, at])
    return [page.evaluate('()=>window.result') for page in pages]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--chromium')
    parser.add_argument('--dist', type=Path, default=base_suite.ROOT / 'frontend' / 'dist')
    parser.add_argument('--rounds', type=int, default=100)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    base_suite.os.environ.update(ARENA_EMAIL_PROVIDER='resend', ARENA_EMAIL_API_KEY='re_' + 'x' * 20, ARENA_EMAIL_FROM='Rejogada <codigo@example.com>')
    provider, result = Provider(), {'sintetico': True}
    refusing, refused = [True], []

    def app(dist, storage, **_):
        made = create_pilot_app(dist, storage, test_payments=False, pix_provider=provider, pix_webhook_secret='synthetic-signature-secret',
                                legal=base_suite.approved_documents())

        @made.middleware('http')
        async def downloads(request, call_next):
            if refusing[0] and request.url.path.startswith('/api/downloads/'):
                refused.append(request.url.path)
                return Response(status_code=503)
            return await call_next(request)
        return made
    base_suite.create_pilot_app = app
    with tempfile.TemporaryDirectory(prefix='rejogada-abas-') as tmp:
        storage = Path(tmp) / 'storage'
        base_suite.fixture(storage)
        with base_suite.server(storage, args.dist) as base, sync_playwright() as pw:
            store = OrderStore(storage / 'database' / 'orders.sqlite3')
            browser = pw.chromium.launch(**({'executable_path': args.chromium} if args.chromium else {}))

            # 1. Only the decision.
            context = browser.new_context()
            context.route('**/abas', lambda r: r.fulfill(content_type='text/html', body='<p>'))
            context.route('**/decisao.mjs', lambda r: r.fulfill(content_type='text/javascript', body=MODULE))
            tabs = [context.new_page() for _ in range(2)]
            for tab in tabs:
                tab.goto(base + '/abas')
            for name in ('antiga', 'nova'):
                won = [sum(pair) for pair in zip(*together(tabs, DECIDE, name, 300))]
                result[name] = {'disputas': len(won), 'repetidos': sum(n > 1 for n in won), 'nenhum': sum(n == 0 for n in won)}
                print(name, result[name], flush=True)
            context.close()
            assert result['antiga']['repetidos'], 'A disputa não foi reproduzida: esta execução não prova nada.'
            assert result['nova']['repetidos'] == result['nova']['nenhum'] == 0

            # 2. The real page: the automatic attempt fails, the button does not.
            context = browser.new_context(**pw.devices['Pixel 7'], locale='pt-BR')
            base_suite.no_external_requests(context, base)

            def buy(context):
                provider.paid = False
                page = context.new_page()
                choose(page, base, []).click()
                expect(page.get_by_label('Pix Copia e Cola')).to_be_visible(timeout=20000)
                with store.connection() as db:
                    return page, db.execute('SELECT id FROM orders ORDER BY created_at DESC LIMIT 1').fetchone()[0]

            def ready(page):
                expect(page.get_by_role('heading', name=READY)).to_be_visible(timeout=60000)
                expect(page.locator('a.nativeDownload')).to_have_attribute('href', base_suite.re.compile('/api/downloads/'), timeout=15000)

            first, one = buy(context)
            second = context.new_page()
            second.goto(base + '/')
            expect(second.get_by_label('Pix Copia e Cola')).to_be_visible(timeout=20000)
            provider.paid = True
            ready(first); ready(second)
            first.wait_for_timeout(1500)
            refusing[0] = False
            result['tentativas_recusadas'] = len(refused)
            for page in (first, second):
                with page.expect_download() as chosen:
                    page.locator('a.nativeDownload').click()
                assert chosen.value.failure() is None
            print('tentativa automática recusada pelo servidor:', len(refused), '· botão funcionou nas duas abas', flush=True)

            # 3. The real page again and again: both tabs become visible at the same instant.
            def rounds(pages, ids, count):
                seen = []
                for page in pages:
                    page.evaluate(COUNT)
                for _ in range(count):
                    pages[0].evaluate(FORGET)
                    for page in pages:
                        page.evaluate('()=>{window.asked=[]}')
                    together(pages, AGAIN, ids)
                    pages[0].wait_for_timeout(60)
                    seen.append([len(page.evaluate('()=>window.asked')) for page in pages])
                return seen
            same = rounds([first, second], [one], args.rounds)
            result['mesma_compra'] = {'disputas': len(same), 'repetidos': sum(sum(n) > 1 for n in same), 'nenhum': sum(sum(n) == 0 for n in same)}
            print('mesma compra, duas abas:', result['mesma_compra'], flush=True)

            # 4. Another purchase in the other tab: each one has its own download.
            second.close()
            device = browser.new_context(**pw.devices['Pixel 7'], locale='pt-BR')
            page, two = buy(device)
            token = page.evaluate("JSON.parse(localStorage['arena-replay.checkout.v1'])[0].token")
            device.close()
            assert two != one
            provider.paid = True
            other = context.new_page()
            other.goto(f'{base}/#recuperar={token}')
            ready(other)
            apart = rounds([first, other], [one, two], 15)
            result['compras_diferentes'] = {'disputas': len(apart), 'um_em_cada_aba': sum(n == [1, 1] for n in apart)}
            print('compras diferentes:', result['compras_diferentes'], flush=True)
            browser.close()
    (args.report / 'resultado.json').write_text(json.dumps(result, ensure_ascii=False, indent=1) + '\n')
    assert len(refused) == 1, refused
    assert result['mesma_compra']['repetidos'] == result['mesma_compra']['nenhum'] == 0
    assert result['compras_diferentes']['um_em_cada_aba'] == 15, apart
    print('OK duas abas')


if __name__ == '__main__':
    main()
