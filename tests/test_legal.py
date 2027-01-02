"""No purchase without the acceptance, the proof of it, and the documents a customer can keep."""
import re
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from aceite import ACCEPTED, accepted, approved
from backend import legal
from backend.main import create_app
from backend.orders import OrderStore
from backend.pix_live import LivePixService
from backend.pix_sandbox import PixError
from test_pix_live import EMAIL, SECRET, Fake, order  # noqa: F401

QUOTE = {'duration_seconds': 30, 'price_cents': 250, 'currency': 'BRL'}


@pytest.fixture
def shop(tmp_path):
    client = TestClient(create_app(tmp_path, test_payments=True))
    store = OrderStore(tmp_path / 'database' / 'orders.sqlite3')

    def new():
        token = uuid4()
        made = store.create(token, {'court': 'court01', 'n': str(token), 'mode': 'replay', 'delivery': 'combined', 'ranges': []}, QUOTE)
        return f"/api/orders/{made['id']}", {'X-Order-Token': str(token)}
    client.store, client.new = store, new
    return client


WRONG = [None, {}, {'accepted': None}, {'accepted': {'termos': 'x', 'privacidade': 'y'}},
         {'accepted': accepted() | {'termos': '0' * 24}}, {'accepted': accepted() | {'privacidade': '0' * 24}},
         {'accepted': {'termos': accepted()['privacidade'], 'privacidade': accepted()['termos']}}]


@pytest.mark.parametrize('body', WRONG)
def test_simulated_payment_needs_the_documents_in_force(shop, body):
    url, headers = shop.new()
    answer = shop.post(url + '/simulate-payment', headers=headers, json=body)
    assert answer.status_code == 428 and 'aceite' in answer.json()['detail']
    found = shop.get(url, headers=headers).json()
    assert found['status'] == 'pending_payment' and 'acceptance' not in found
    # The same order is still payable once the box is ticked.
    assert shop.post(url + '/simulate-payment', headers=headers, json=ACCEPTED).json()['status'] == 'paid'


@pytest.mark.parametrize('body', [{'accepted': True}, {'accepted': {'termos': accepted()['termos']}}, {'accepted': accepted() | {'extra': 1}}])
def test_malformed_acceptance_is_refused(shop, body):
    url, headers = shop.new()
    assert shop.post(url + '/simulate-payment', headers=headers, json=body).status_code == 422
    assert shop.get(url, headers=headers).json()['status'] == 'pending_payment'


def live_site(tmp_path, monkeypatch, provider, documents):
    monkeypatch.setattr('backend.main.worker', lambda storage, store, stop, *args: stop.wait())
    monkeypatch.setattr('backend.pix_live.LivePixService.loop', lambda self, storage, stop: stop.wait())
    return TestClient(create_app(tmp_path, test_payments=False, public_mode=False, pix_provider=provider,
                                 pix_webhook_secret=SECRET, legal=documents))


@pytest.mark.parametrize('body', WRONG[1:])
def test_no_real_charge_without_acceptance(order, tmp_path, monkeypatch, body):  # noqa: F811
    store, oid, token = order
    provider, documents = Fake(str(oid), accept_new=True), approved()
    path, headers = f'/api/orders/{oid}', {'X-Order-Token': str(token)}
    with live_site(tmp_path, monkeypatch, provider, documents) as client:
        assert client.post(path + '/pix', json=body | {'email': EMAIL}, headers=headers).status_code == 428
        assert not provider.calls  # nothing ever reached the provider
        with store.connection() as db:
            assert not db.execute('SELECT COUNT(*) FROM pix_live').fetchone()[0]
            assert not db.execute('SELECT payment_hold FROM orders').fetchone()[0] and legal.acceptance(db, oid) is None
        good = {'email': EMAIL, 'accepted': accepted(documents)}
        paid = client.post(path + '/pix', json=good, headers=headers)
        assert paid.status_code == 200 and paid.json()['acceptance']['terms'] == accepted(documents)['termos']
        # Asking again repeats the same charge, with the first acceptance.
        again = client.post(path + '/pix', json=body | {'email': EMAIL}, headers=headers).json()
        assert again['acceptance'] == paid.json()['acceptance']
        assert sum(c[0] == '/v1/orders' for c in provider.calls) <= 1


def test_preliminary_documents_block_real_pix_even_when_accepted(order, tmp_path, monkeypatch):  # noqa: F811
    store, oid, token = order
    provider = Fake(str(oid), accept_new=True)
    with live_site(tmp_path, monkeypatch, provider, None) as client:
        assert client.get('/api/checkout/config').json()['pix_accept_new'] is False
        answer = client.post(f'/api/orders/{oid}/pix', json=ACCEPTED | {'email': EMAIL}, headers={'X-Order-Token': str(token)})
        assert answer.status_code == 428 and not provider.calls


def test_payment_service_itself_refuses_without_a_record(order):  # noqa: F811
    """A new route that forgot the acceptance would still not charge."""
    store, oid, token = order
    provider = Fake(str(oid), accept_new=True)
    service = LivePixService(store, provider)
    service.needs_terms = True
    for bind in (None, lambda db, identifier: None):
        with pytest.raises(PixError, match='aceite'):
            service.start(oid, token, EMAIL, bind)
    assert not provider.calls
    with store.connection() as db:
        assert not db.execute('SELECT COUNT(*) FROM pix_live').fetchone()[0]


def test_record_has_version_time_and_order_and_keeps_the_text(shop):
    url, headers = shop.new()
    shop.post(url + '/simulate-payment', headers=headers, json=ACCEPTED)
    record = shop.get(url, headers=headers).json()['acceptance']
    assert record['terms'] == accepted()['termos'] and record['privacy'] == accepted()['privacidade']
    assert record['terms_version'] and record['accepted_at'].endswith('+00:00')
    with shop.store.connection() as db:
        row = db.execute('SELECT order_id FROM order_acceptances').fetchone()
        assert url.endswith(row[0])
        assert db.execute('SELECT COUNT(*) FROM legal_documents').fetchone()[0] == 2


def test_accepted_text_survives_a_new_version(shop, tmp_path):
    url, headers = shop.new()
    shop.post(url + '/simulate-payment', headers=headers, json=ACCEPTED)
    later = TestClient(create_app(tmp_path, test_payments=True, legal=approved()))
    record = later.get(url, headers=headers).json()['acceptance']
    old = later.get(f"/termos/{record['terms']}")
    assert old.status_code == 200 and 'Versão preliminar' in old.text and record['terms'] in old.text
    assert 'Versão preliminar' not in later.get('/termos').text
    # An open page that still shows the earlier text cannot pay with it.
    url, headers = shop.new()
    assert later.post(url + '/simulate-payment', headers=headers, json=ACCEPTED).status_code == 428


def test_pages_can_be_read_and_saved_and_are_marked_as_drafts(shop):
    for kind in legal.KINDS:
        page = shop.get('/' + kind)
        assert page.status_code == 200 and 'Versão preliminar' in page.text and '[A PREENCHER' in page.text
        assert "default-src 'none'" in page.headers['content-security-policy'] and '<script' not in page.text
        saved = shop.get(f'/{kind}/{accepted()[kind]}', params={'salvar': '1'})
        assert saved.headers['content-disposition'].startswith('attachment;') and '<nav>' not in saved.text
    for bad in ('/termos/' + '0' * 24, '/termos/' + accepted()['privacidade']):
        assert shop.get(bad).status_code == 404
    assert shop.get('/termos/..%2f').status_code in (404, 422)


def test_document_text_is_escaped_and_definitive_has_no_blanks():
    head = 'titulo: T\nversao: 1\nsituacao: '
    page = legal.Document('termos', head + 'preliminar\n\n<script>x</script> **forte**').page()
    assert '<script>' not in page and '<strong>forte</strong>' in page
    with pytest.raises(ValueError):
        legal.Document('termos', head + 'definitivo\n\n[A PREENCHER: nome]')
    with pytest.raises(ValueError):
        legal.Document('termos', 'titulo: T\nversao: 1\n\ntexto')


def test_repository_documents_are_not_approved_by_accident():
    """Publishing a definitive text is the owner's decision: change this line together with it."""
    assert legal.Legal().draft


def test_every_payment_route_was_considered(shop):
    paths = {r.path for r in shop.app.routes if 'POST' in getattr(r, 'methods', ())}
    assert {p for p in paths if re.search('pay|pix|charge', p)} == {
        '/api/orders/{identifier}/pix', '/api/pix/webhook', '/api/orders/{identifier}/simulate-payment'}
