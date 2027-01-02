"""Customer service on the site and its private side."""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend import support
from backend.admin_auth import provision
from backend.admin_server import create_admin_app
from test_legal import shop  # noqa: F401

ORIGIN = {'origin': 'http://testserver'}


def ask(client, kind='duvida', message='Meu vídeo não abriu', key=None, **extra):
    headers = extra.pop('headers', {})
    return client.post('/api/support', headers=headers, json={'key': str(key or uuid4()), 'kind': kind, 'message': message} | extra)


def test_request_gets_a_protocol_at_once_and_repeating_opens_no_other(shop):  # noqa: F811
    key = uuid4()
    first = ask(shop, key=key)
    assert first.status_code == 201 and ask(shop, key=key).json() == first.json()
    protocol = first.json()['protocol']
    for typed in (protocol, protocol.lower(), protocol.replace('-', ' ')):
        assert shop.post('/api/support/status', json={'protocol': typed}).json()['message'] == 'Meu vídeo não abriu'
    assert shop.post('/api/support/status', json={'protocol': 'AAAA-AAAA-AAAA'}).status_code == 404
    assert shop.get('/api/support/status').status_code in (404, 405)


def test_cancellation_is_tied_only_to_an_order_of_who_asks(shop):  # noqa: F811
    url, headers = shop.new()
    order = url.rsplit('/', 1)[1]
    mine = ask(shop, 'cancelamento', 'Desisto', order_id=order, headers=headers)
    assert mine.status_code == 201 and mine.json()['order_id'] == order
    for other in ({}, {'X-Order-Token': str(uuid4())}):
        assert ask(shop, 'cancelamento', 'Desisto', order_id=order, headers=other).status_code == 404
    # Registering changes nothing in the order: a person decides.
    assert shop.get(url, headers=headers).json()['status'] == 'pending_payment'


@pytest.mark.parametrize('body', [{'kind': 'x'}, {'message': ''}, {'message': '   '}, {'message': 'x' * 1501}, {'email': 'a@b.com'}])
def test_invalid_requests(shop, body):  # noqa: F811
    assert shop.post('/api/support', json={'key': str(uuid4()), 'kind': 'duvida', 'message': 'oi'} | body).status_code == 422


def test_floods_stop_without_closing_the_door_to_buyers(shop):  # noqa: F811
    assert [ask(shop).status_code for _ in range(6)] == [201] * 5 + [429]
    url, headers = shop.new()
    order = url.rsplit('/', 1)[1]
    assert [ask(shop, order_id=order, headers=headers).status_code for _ in range(6)] == [201] * 5 + [429]


def test_panel_answers_once_and_the_customer_reads_it(shop, tmp_path):  # noqa: F811
    protocol = ask(shop, 'reclamacao', '<b>ruim</b>').json()['protocol']
    provision(tmp_path, 'correct horse battery staple')
    panel = TestClient(create_admin_app(tmp_path, testing=True))
    assert panel.get('/api/admin/support').status_code == 401
    assert panel.post('/api/admin/support/1/answer', json={'answer': 'x'}, headers=ORIGIN).status_code == 401
    assert panel.post('/api/admin/login', json={'password': 'correct horse battery staple'}, headers=ORIGIN).status_code == 200
    assert panel.get('/api/admin/overview').json()['support']['open'] == 1
    item = panel.get('/api/admin/support').json()['items'][0]
    assert item['protocol'] == protocol
    answer = lambda text: panel.post(f"/api/admin/support/{item['id']}/answer", json={'answer': text}, headers=ORIGIN).status_code
    assert panel.post(f"/api/admin/support/{item['id']}/answer", json={'answer': 'x'}).status_code == 403  # other site
    assert answer('   ') == 422 and answer('Vamos devolver o valor.') == 200 and answer('Outra') == 409
    found = shop.post('/api/support/status', json={'protocol': protocol}).json()
    assert found['answer'] == 'Vamos devolver o valor.' and found['answered_at']
    assert panel.get('/api/admin/overview').json()['support'] == {'open': 0, 'oldest_at': None}


def test_open_requests_come_first_and_oldest_first(shop):  # noqa: F811
    for n in range(3):
        ask(shop, message=str(n))
    with shop.store.connection() as db:
        assert support.answer(db, 1, 'ok')
        assert [i['message'] for i in support.page(db, 1)['items']] == ['1', '2', '0']
