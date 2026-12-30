from uuid import uuid4
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.orders import OrderStore


def test_recover_existing_order_without_account(tmp_path):
    app = create_app(tmp_path)
    store = OrderStore(tmp_path / 'database' / 'orders.sqlite3')
    token = uuid4()
    selection = {'court':'court01','mode':'replay','delivery':'combined','ranges':[]}
    order = store.create(token, selection, {'duration_seconds':30,'price_cents':250,'currency':'BRL'})
    client = TestClient(app)
    response = client.post('/api/orders/recover', headers={'X-Order-Token':str(token)})
    assert response.status_code == 200, response.text
    assert response.json() == order
    assert 'no-store' in response.headers['cache-control']
    assert str(token) not in response.text
    for wrong in (uuid4(), order['id']):
        assert client.post('/api/orders/recover', headers={'X-Order-Token':str(wrong)}).status_code == 404
    assert client.post('/api/orders/recover').status_code == 422
    assert TestClient(create_app(tmp_path, public_mode=True)).post('/api/orders/recover',headers={'X-Order-Token':str(token)}).status_code == 404
    assert store.get(token, token) is None
