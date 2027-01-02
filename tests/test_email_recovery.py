"""Recovery by e-mail. Every mailbox here is a list in memory: nothing is ever sent."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
import logging
import sqlite3
import stat
import threading
import time
import urllib.error
from uuid import uuid4

from fastapi.testclient import TestClient
from aceite import ACCEPTED, accepted, approved
import pytest

from backend import mailer as mail
from backend import recovery as module
from backend.main import create_app
from backend.orders import OrderStore
from backend.recovery import COOKIE, Recovery, Refused, forget_contacts

EMAIL = 'Jogadora@Example.com'
SELECTION = {'court': 'court01', 'mode': 'replay', 'delivery': 'individual',
             'ranges': [{'start': '2026-12-20T20:00:00+00:00', 'end': '2026-12-20T20:00:30+00:00'}]}


class Mailbox:
    def __init__(self):
        self.sent, self.broken, self.keys = [], False, []

    def send(self, to, code, minutes, key):
        if self.broken:
            raise mail.MailError('refused')
        self.keys.append(key)
        self.sent.append((to, code))


class Arena:
    def __init__(self, storage, **options):
        self.storage, self.mailbox, self.now = storage, Mailbox(), time.time()
        self.app = create_app(storage, test_payments=True, mailer=self.mailbox, **options)
        self.store = OrderStore(storage / 'database' / 'orders.sqlite3')
        self.recovery = next(c.cell_contents for r in self.app.routes if getattr(r, 'path', '') == '/api/site'
                             for c in r.endpoint.__closure__ if isinstance(c.cell_contents, Recovery))
        self.recovery.clock = lambda: self.now
        self.client = self.browser()

    def browser(self):
        return TestClient(self.app)

    def buy(self, email=EMAIL, status='ready', ready_ago=timedelta()):
        """One purchase through the real simulated payment; then the state the worker would leave."""
        token = uuid4()
        order = self.store.create(token, SELECTION | {'n': str(token)}, {'duration_seconds': 30, 'price_cents': 250, 'currency': 'BRL'})
        answer = self.client.post(f"/api/orders/{order['id']}/simulate-payment", headers={'X-Order-Token': str(token)},
                                  json=ACCEPTED if email is None else ACCEPTED | {'email': email})
        assert answer.status_code == 200, answer.text
        ready = (datetime.now(UTC) - ready_ago).isoformat() if status == 'ready' else None
        with self.store.connection() as db:
            db.execute('UPDATE orders SET status=?, ready_at=? WHERE id=?', (status, ready, order['id']))
        folder = self.storage / 'exports' / 'orders' / order['id']
        folder.mkdir(parents=True)
        (folder / 'jogada-01.mp4').write_bytes(b'video')
        return order['id'], token

    def settle(self):
        deadline = time.monotonic() + 5
        while self.recovery.sending:
            assert time.monotonic() < deadline
            time.sleep(.005)

    def ask(self, email=EMAIL, client=None):
        answer = (client or self.client).post('/api/recovery/code', json={'email': email})
        self.settle()
        return answer

    def enter(self, client, email=EMAIL):
        challenge = self.ask(email, client).json()['challenge']
        return client.post('/api/recovery/verify', json={'challenge': challenge, 'code': self.mailbox.sent[-1][1]})


@pytest.fixture
def arena(tmp_path):
    return Arena(tmp_path)


def wrong(code):
    return f'{(int(code) + 1) % 10**6:06}'


def test_every_available_purchase_opens_in_another_browser(arena):
    first, _ = arena.buy()
    second, _ = arena.buy(' jogadora@example.com ')  # the same address, typed differently
    preparing, _ = arena.buy(status='processing')
    arena.buy('outra@example.com')
    other = arena.browser()
    answer = arena.enter(other, 'JOGADORA@example.com')
    assert answer.status_code == 200
    assert {o['id']: o['status'] for o in answer.json()} == {first: 'ready', second: 'ready', preparing: 'processing'}
    assert [o['id'] for o in answer.json()] == [preparing, second, first]
    assert 'token' not in answer.text and 'example' not in answer.text
    for identifier in (first, second):
        files = other.get(f'/api/recovery/orders/{identifier}/files').json()
        assert [f['name'] for f in files] == ['jogada-01.mp4']
        assert other.get(files[0]['url']).content == b'video'
    assert other.get(f'/api/recovery/orders/{preparing}/files').status_code == 409


def test_session_cookie_is_private_short_and_closable(arena):
    arena.buy()
    other = arena.browser()
    cookie = arena.enter(other).headers['set-cookie']
    for part in ('HttpOnly', 'SameSite=strict', 'Path=/api/recovery', 'Max-Age=3600'):
        assert part in cookie
    assert 'Secure' not in cookie  # plain local address
    challenge = arena.ask('outra@example.com').json()['challenge']
    behind_tunnel = arena.client.post('/api/recovery/verify', headers={'X-Forwarded-Proto': 'https'},
                                      json={'challenge': challenge, 'code': arena.mailbox.sent[-1][1]})
    assert 'Secure' in behind_tunnel.headers['set-cookie']
    assert len(other.get('/api/recovery/orders').json()) == 1
    stolen = dict(other.cookies)[COOKIE]
    assert other.post('/api/recovery/close').status_code == 204
    assert arena.browser().get('/api/recovery/orders', cookies={COOKIE: stolen}).status_code == 401


def test_session_ends_after_an_hour_and_does_not_slide(arena):
    arena.buy()
    other = arena.browser()
    arena.enter(other)
    session = dict(other.cookies)[COOKIE]
    arena.now += 59 * 60
    assert other.get('/api/recovery/orders', cookies={COOKIE: session}).status_code == 200
    arena.now += 61
    assert arena.browser().get('/api/recovery/orders', cookies={COOKIE: session}).status_code == 401


def test_nobody_opens_a_purchase_of_another_address(arena):
    mine, _ = arena.buy()
    theirs, _ = arena.buy('outra@example.com')
    other = arena.browser()
    assert other.get('/api/recovery/orders').status_code == 401
    assert other.get(f'/api/recovery/orders/{mine}/files').status_code == 401
    assert other.get('/api/recovery/orders', cookies={COOKIE: 'x' * 43}).status_code == 401
    arena.enter(other)
    assert other.get(f'/api/recovery/orders/{mine}/files').status_code == 200
    assert other.get(f'/api/recovery/orders/{theirs}/files').status_code == 404
    assert other.get(f'/api/recovery/orders/{uuid4()}/files').status_code == 404


def test_wrong_used_and_expired_codes(arena):
    arena.buy()
    challenge = arena.ask().json()['challenge']
    code = arena.mailbox.sent[-1][1]
    def check(value, challenge=challenge):
        return arena.client.post('/api/recovery/verify', json={'challenge': challenge, 'code': value})
    bad = check(wrong(code))
    assert bad.status_code == 400 and 'set-cookie' not in bad.headers
    assert check(code).status_code == 200
    again = check(code)
    assert again.status_code == 400 and again.json() == bad.json()
    arena.now += 61
    challenge = arena.ask().json()['challenge']
    arena.now += 5 * 60
    assert check(arena.mailbox.sent[-1][1], challenge).json() == bad.json()
    assert check(code, 'x' * 32).json() == bad.json()
    for invalid in ('12345', '1234567', 'abcdef', '１２３４５６', ' 12345', 123456):
        assert check(invalid).status_code == 422


def test_five_wrong_codes_kill_the_code_only(arena):
    arena.buy()
    challenge = arena.ask().json()['challenge']
    code = arena.mailbox.sent[-1][1]
    answers = [arena.client.post('/api/recovery/verify', json={'challenge': challenge, 'code': wrong(code)}).status_code for _ in range(5)]
    assert answers == [400] * 4 + [429]
    assert arena.client.post('/api/recovery/verify', json={'challenge': challenge, 'code': code}).status_code == 400
    # Whoever guesses burns their own code: the customer's next one still works.
    arena.now += 61
    assert arena.enter(arena.client).status_code == 200


def test_simultaneous_answers_open_one_session_and_requests_send_one_message(arena):
    arena.buy()
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: arena.browser().post('/api/recovery/code', json={'email': EMAIL}), range(8)))
    arena.settle()
    assert sorted(a.status_code for a in answers) == [202] + [429] * 7 and len(arena.mailbox.sent) == 1
    assert all(1 <= int(a.headers['retry-after']) <= 61 for a in answers if a.status_code == 429)
    challenge = next(a for a in answers if a.status_code == 202).json()['challenge']
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda _: arena.browser().post('/api/recovery/verify', json={
            'challenge': challenge, 'code': arena.mailbox.sent[0][1]}).status_code, range(8)))
    assert sorted(codes) == [200] + [400] * 7 and len(arena.recovery.sessions) == 1


def test_the_answer_never_tells_whether_there_are_purchases(arena):
    arena.buy()
    arena.buy('antiga@example.com', ready_ago=timedelta(hours=2, seconds=1))
    answers = [arena.ask(e) for e in (EMAIL, 'nunca@example.com', 'antiga@example.com')]
    assert [a.status_code for a in answers] == [202] * 3
    shapes = [a.json() | {'challenge': len(a.json()['challenge'])} for a in answers]
    assert shapes[0] == shapes[1] == shapes[2] and len(arena.mailbox.sent) == 3
    # After the code, an expired purchase and no purchase are the same empty list.
    arena.now += 61
    never, old = (arena.enter(arena.browser(), e) for e in ('nunca@example.com', 'antiga@example.com'))
    assert never.status_code == old.status_code == 200 and never.json() == old.json() == []


def test_limits_per_address_and_connection(tmp_path):
    arena = Arena(tmp_path, trust_cloudflare=True)
    def ask(email, ip):
        client = TestClient(arena.app, client=('127.0.0.1', 1))  # the tunnel
        answer = client.post('/api/recovery/code', json={'email': email}, headers={'CF-Connecting-IP': ip})
        arena.settle()
        return answer
    # One connection cannot spend every code of somebody else's address.
    for n in range(module.PER_ADDRESS):
        if n == module.PER_ADDRESS_ORIGIN:
            assert ask(EMAIL, '203.0.113.0').status_code == 429
        assert ask(EMAIL, '203.0.113.0' if n < module.PER_ADDRESS_ORIGIN else f'203.0.113.{n}').status_code == 202
        arena.now += 61
    assert ask(EMAIL, '203.0.113.99').status_code == 429
    for n in range(module.PER_ORIGIN):
        assert ask(f'pessoa{n}@example.com', '198.51.100.7').status_code == 202
    blocked = ask('mais@example.com', '198.51.100.7')
    assert blocked.status_code == 429 and int(blocked.headers['retry-after']) > 60
    assert ask('mais@example.com', '198.51.100.8').status_code == 202
    arena.now += 3601
    assert ask(EMAIL, '198.51.100.7').status_code == 202
    kept = repr(arena.recovery.asked)
    assert '198.51' not in kept and 'example' not in kept


def test_strangers_cannot_spend_the_messages_of_customers(arena):
    arena.buy()
    store, recovery = arena.store, arena.recovery
    for n in range(60):
        recovery.request(store, f'robo{n}@example.com', None)
        arena.settle()
    assert len(arena.mailbox.sent) == module.PER_DAY_UNKNOWN
    assert set(recovery.request(store, 'robo99@example.com', None)) == set(recovery.request(store, EMAIL, None))
    arena.settle()
    assert arena.mailbox.sent[-1][0] == EMAIL
    recovery.allowance.sent = module.PER_DAY
    arena.now += 61
    for email in (EMAIL, 'robo100@example.com'):
        with pytest.raises(Refused) as limit:
            recovery.request(store, email, None)
        assert limit.value.status == 503
    arena.now += 86400
    assert recovery.request(store, EMAIL, None)


def test_one_customer_cannot_spend_what_the_others_need(arena, monkeypatch):
    arena.buy()
    for n in range(module.PER_ADDRESS_DAY):
        assert arena.ask().status_code == 202
        arena.now += 721
    assert arena.ask().status_code == 429 and len(arena.mailbox.sent) == module.PER_ADDRESS_DAY
    # The end of the day's allowance goes to who received no code yet.
    arena.recovery.asked.clear()
    arena.buy('nova@example.com')
    assert arena.ask().status_code == 202
    arena.recovery.allowance.sent = module.PER_DAY - module.PER_DAY_FIRST
    arena.now += 61
    assert arena.ask().status_code == 503
    assert arena.ask('nova@example.com').status_code == 202
    assert arena.mailbox.sent[-1][0] == 'nova@example.com'


def test_the_free_allowance_survives_restarts_and_is_never_exceeded(tmp_path):
    arena = Arena(tmp_path)
    noon = datetime(2027, 1, 30, 12, tzinfo=UTC).timestamp()
    arena.now = noon
    arena.buy()
    arena.ask()
    arena.ask('nunca@example.com')
    path = tmp_path / 'config' / 'email-uso.json'
    assert json.loads(path.read_text()) == {'day': '2027-01-30', 'month': '2027-01', 'sent': 2, 'unknown': 1, 'sent_month': 2}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    again = Arena(tmp_path)
    again.now = noon + 3600
    again.ask()
    assert json.loads(path.read_text())['sent'] == 3
    # A full month stops everything until the next one, whatever the day.
    path.write_text(json.dumps({'day': '2027-01-30', 'month': '2027-01', 'sent': 0, 'unknown': 0, 'sent_month': module.PER_MONTH}))
    full = Arena(tmp_path)
    full.now = noon + 86400
    assert full.ask().status_code == 503 and not full.mailbox.sent
    full.now = datetime(2027, 2, 1, tzinfo=UTC).timestamp()
    assert full.ask().status_code == 202
    assert json.loads(path.read_text()) == {'day': '2027-02-01', 'month': '2027-02', 'sent': 1, 'unknown': 0, 'sent_month': 1}
    assert module.PER_DAY < 100 and module.PER_MONTH < 3000
    # A damaged count sends nothing, instead of starting again from zero.
    path.write_text('{')
    broken = Arena(tmp_path)
    assert broken.ask().status_code == 503 and not broken.mailbox.sent


def test_codes_asked_together_never_pass_the_daily_limit(arena, monkeypatch):
    monkeypatch.setattr(module, 'PER_DAY_UNKNOWN', 7)
    monkeypatch.setattr(module, 'QUEUE', 100)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: arena.recovery.request(arena.store, f'p{n}@example.com', None), range(40)))
    arena.settle()
    assert len(arena.mailbox.sent) == 7 == arena.recovery.allowance.unknown


def test_guessing_identifiers_or_links_opens_nothing(arena):
    mine, _ = arena.buy()
    theirs, token = arena.buy('outra@example.com')
    browser = arena.browser()
    arena.enter(browser)
    for path in (f'/api/recovery/orders/{theirs}/files', f'/api/orders/{theirs}', f'/api/orders/{theirs}/files'):
        assert browser.get(path, headers={'X-Order-Token': str(uuid4())}).status_code == 404, path
        assert browser.get(path).status_code in (404, 422), path
    good = browser.get(f'/api/recovery/orders/{mine}/files').json()[0]['url']
    assert browser.get(good).status_code == 200
    last = 'a' if good[-1] != 'a' else 'b'
    for bad in (good.replace(mine, theirs), good[:-1] + last, good.replace('expires=', 'expires=9'),
                good.replace('jogada-01', 'jogada-02'), good.split('&signature')[0]):
        assert browser.get(bad).status_code in (404, 422), bad
    # The end of the two hours also ends a link already given.
    with arena.store.connection() as db:
        db.execute('UPDATE orders SET ready_at=? WHERE id=?', ((datetime.now(UTC) - timedelta(hours=2, seconds=1)).isoformat(), mine))
    assert browser.get(good).status_code == 404


def test_a_message_that_fails_can_be_asked_again_at_once(arena, caplog):
    arena.buy()
    arena.mailbox.broken = True
    with caplog.at_level(logging.DEBUG):
        challenge = arena.ask().json()['challenge']
    assert arena.client.get(f'/api/recovery/code/{challenge}').json() == {'failed': True}
    assert arena.client.get(f"/api/recovery/code/{'x' * 32}").json() == {'failed': False}
    arena.mailbox.broken = False
    challenge = arena.ask().json()['challenge']
    assert arena.client.get(f'/api/recovery/code/{challenge}').json() == {'failed': False}
    assert len(arena.mailbox.sent) == 1
    assert 'example' not in caplog.text.lower() and 'not sent' in caplog.text


def test_a_slow_provider_does_not_hold_the_page(arena):
    release = threading.Event()
    arena.mailbox.send = lambda *a: release.wait(5)
    begun = time.monotonic()
    assert arena.client.post('/api/recovery/code', json={'email': EMAIL}).status_code == 202
    assert time.monotonic() - begun < 2
    release.set()
    arena.settle()


def test_neither_address_nor_code_is_stored_or_logged(arena, caplog):
    with caplog.at_level(logging.DEBUG):
        identifier, _ = arena.buy()
        other = arena.browser()
        arena.enter(other)
        other.get(f'/api/recovery/orders/{identifier}/files')
    code = arena.mailbox.sent[-1][1]
    assert 'example' not in caplog.text.lower() and code not in caplog.text
    assert code not in repr(arena.recovery.codes) + repr(arena.recovery.sessions)
    for path in arena.storage.rglob('*'):
        if path.is_file():
            assert b'example' not in path.read_bytes().lower(), path
    key = arena.storage / 'config' / 'recovery.key'
    assert stat.S_IMODE(key.stat().st_mode) == 0o600 and len(key.read_bytes()) == 32
    with arena.store.connection() as db:
        assert len(db.execute('SELECT contact FROM order_contacts').fetchone()[0]) == 64


def test_key_survives_a_restart_and_codes_do_not(arena):
    identifier, _ = arena.buy()
    challenge = arena.ask().json()['challenge']
    code = arena.mailbox.sent[-1][1]
    again = Arena(arena.storage)
    assert again.client.post('/api/recovery/verify', json={'challenge': challenge, 'code': code}).status_code == 400
    assert [o['id'] for o in again.enter(again.client).json()] == [identifier]


def test_recovery_never_extends_the_two_hours(arena):
    identifier, token = arena.buy(ready_ago=timedelta(hours=1, minutes=59, seconds=57))
    other = arena.browser()
    before = arena.enter(other).json()[0]['download_expires_at']
    url = other.get(f'/api/recovery/orders/{identifier}/files').json()[0]['url']
    assert other.get('/api/recovery/orders').json()[0]['download_expires_at'] == before
    with arena.store.connection() as db:
        db.execute('UPDATE orders SET ready_at=? WHERE id=?', ((datetime.now(UTC) - timedelta(hours=2)).isoformat(), identifier))
    assert other.get('/api/recovery/orders').json() == []
    assert other.get(f'/api/recovery/orders/{identifier}/files').status_code == 404
    assert other.get(url).status_code == 404
    assert arena.client.get(f'/api/orders/{identifier}/files', headers={'X-Order-Token': str(token)}).status_code == 410


def test_purchases_made_before_this_version_still_open(arena):
    identifier, token = arena.buy(None)  # no address reached the server
    headers = {'X-Order-Token': str(token)}
    assert arena.client.post('/api/orders/recover', headers=headers).json()['id'] == identifier
    assert arena.client.get(f'/api/orders/{identifier}/files', headers=headers).status_code == 200
    assert arena.enter(arena.client).json() == []


def test_a_failed_purchase_is_not_called_nonexistent(arena):
    identifier, _ = arena.buy(status='processing')
    arena.store.finish(identifier, False)
    with arena.store.connection() as db:
        db.execute("UPDATE orders SET refund_state='queued' WHERE id=?", (identifier,))
    assert [(o['status'], o['refund_state']) for o in arena.enter(arena.client).json()] == [('failed', 'queued')]


def test_only_a_payment_ties_the_address_and_only_once(arena):
    token = uuid4()
    order = arena.store.create(token, SELECTION, {'duration_seconds': 30, 'price_cents': 250, 'currency': 'BRL'})
    def pay(token, email):
        return arena.client.post(f"/api/orders/{order['id']}/simulate-payment", headers={'X-Order-Token': str(token)}, json=ACCEPTED | {'email': email})
    def contacts():
        with sqlite3.connect(arena.storage / 'database' / 'orders.sqlite3') as db:
            return db.execute('SELECT contact FROM order_contacts').fetchall() if db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='order_contacts'").fetchone() else []
    assert pay(uuid4(), 'intruso@example.com').status_code == 404 and contacts() == []
    assert pay(token, EMAIL).status_code == 200
    bound = contacts()
    assert pay(token, 'intruso@example.com').status_code == 200
    assert contacts() == bound == [(arena.recovery.contact(EMAIL),)]


def test_a_lost_key_folder_never_stops_a_payment(arena):
    (arena.storage / 'config').write_text('not a folder')
    identifier, token = arena.buy()
    assert arena.client.get(f'/api/orders/{identifier}', headers={'X-Order-Token': str(token)}).json()['status'] == 'ready'


def test_the_digest_leaves_with_the_purchase(arena):
    now = datetime.now(UTC)
    ready, _ = arena.buy()
    old, _ = arena.buy(ready_ago=timedelta(hours=3))
    refunded, _ = arena.buy(status='failed')
    unpaid, _ = arena.buy(status='expired')
    with arena.store.connection() as db:
        db.execute("UPDATE orders SET refund_state='confirmed', refund_at=? WHERE id=?", ((now - timedelta(hours=3)).isoformat(), refunded))
        forget_contacts(db, now)
        left = {r[0] for r in db.execute('SELECT order_id FROM order_contacts')}
        assert left == {ready, unpaid}  # a late Pix is still delivered for two days
        forget_contacts(db, now + timedelta(days=2, minutes=1))
        assert not db.execute('SELECT COUNT(*) FROM order_contacts').fetchone()[0]
        db.execute('DROP TABLE order_contacts')
        assert forget_contacts(db, now) == 0


def test_daily_maintenance_forgets_and_the_backup_has_no_key(arena):
    from recorder.maintenance import daily_tick
    from recorder.settings import Settings, save_settings
    arena.buy(ready_ago=timedelta(hours=3))
    save_settings(arena.storage, Settings())
    now = datetime.now(UTC).replace(hour=7, minute=5)
    assert daily_tick(arena.storage, now) == 'applied'
    with arena.store.connection() as db:
        assert not db.execute('SELECT COUNT(*) FROM order_contacts').fetchone()[0]
    assert not list((arena.storage / 'backups').rglob('*.key'))


def test_without_a_provider_or_in_public_mode_there_is_no_route(tmp_path):
    client = TestClient(create_app(tmp_path, test_payments=True))
    assert client.get('/api/site').json() == {'recovery': False, 'instagram': None, 'tutorial_video': None}
    public = TestClient(create_app(tmp_path, public_mode=True, mailer=Mailbox()))
    for client in (client, public):
        assert client.post('/api/recovery/code', json={'email': EMAIL}).status_code == 404
        assert client.get('/api/recovery/orders').status_code == 404


def test_only_the_pix_that_may_charge_ties_the_address(tmp_path):
    from tests.test_pix_live import Fake
    provider, documents = Fake('', accept_new=True), approved()
    app = create_app(tmp_path, pix_provider=provider, pix_webhook_secret='synthetic', mailer=Mailbox(), legal=documents)
    store, token = OrderStore(tmp_path / 'database' / 'orders.sqlite3'), uuid4()
    order = store.create(token, SELECTION, {'duration_seconds': 30, 'price_cents': 250, 'currency': 'BRL'})
    provider.ref, provider.creation_ambiguous = order['id'], True
    def contacts():
        with store.connection() as db:
            return [tuple(r) for r in db.execute("SELECT name FROM sqlite_master WHERE name='order_contacts'")] and \
                [tuple(r) for r in db.execute('SELECT order_id FROM order_contacts')]
    with TestClient(app) as client:
        def pay(**body):
            return client.post(f"/api/orders/{order['id']}/pix", headers={'X-Order-Token': str(token)},
                               json=body | {'accepted': accepted(documents)})
        assert pay(email='sem-arroba').status_code == 409 and contacts() == []
        # The answer was lost: a charge may exist, so the purchase must be findable.
        assert pay(email='buyer@example.com').status_code == 409 and contacts() == [(order['id'],)]
        assert sum(path == '/v1/orders' for path, *_ in provider.calls) == 1


@pytest.mark.parametrize('env,live,kind', [
    ({}, False, type(None)), ({'ARENA_EMAIL_PROVIDER': 'test'}, False, mail.TestMailer),
    ({'ARENA_EMAIL_PROVIDER': 'test'}, True, type(None)), ({'ARENA_EMAIL_PROVIDER': 'outro'}, False, type(None)),
    ({'ARENA_EMAIL_PROVIDER': 'resend'}, True, type(None)),
    ({'ARENA_EMAIL_PROVIDER': 'resend', 'ARENA_EMAIL_API_KEY': 're_' + 'x' * 20, 'ARENA_EMAIL_FROM': 'Rejogada <codigo@example.com>'}, True, mail.ResendMailer),
    ({'ARENA_EMAIL_PROVIDER': 'resend', 'ARENA_EMAIL_API_KEY': 're_' + 'x' * 20, 'ARENA_EMAIL_FROM': 'a@example.com\r\nBcc: b@example.com'}, True, type(None)),
])
def test_configuration(tmp_path, monkeypatch, caplog, env, live, kind):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert type(mail.make_mailer(tmp_path, live=live)) is kind
    assert 'xxxx' not in caplog.text and 'example' not in caplog.text


def test_test_mailbox_is_private_and_keeps_only_the_last(tmp_path):
    box = mail.TestMailer(tmp_path)
    box.send(EMAIL, '111111', 5, 'k')
    box.send(EMAIL, '222222', 5, 'k')
    file = tmp_path / mail.TEST_FILE
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert '222222' in file.read_text() and '111111' not in file.read_text()
    assert [p.name for p in tmp_path.iterdir()] == [mail.TEST_FILE]


def test_resend_request_and_single_retry(monkeypatch, caplog):
    sender = mail.ResendMailer('re_' + 'x' * 20, 'Rejogada <codigo@example.com>')
    calls, failures = [], []
    def post(data, key):
        calls.append((json.loads(data), key))
        if failures:
            raise failures.pop(0)
    monkeypatch.setattr(sender, '_post', post)
    http = lambda code: urllib.error.HTTPError('', code, '', {}, None)
    sender.send(EMAIL, '123456', 5, 'chave')
    body = calls[0][0]
    assert body['to'] == [EMAIL] and '123456' in body['text'] and '123456' not in body['subject'] and 'http' not in body['html']
    failures[:] = [http(500)]
    sender.send(EMAIL, '123456', 5, 'chave')
    assert len(calls) == 3 and len({key for _, key in calls}) == 1
    for errors, tries in (([http(422)], 1), ([TimeoutError(), TimeoutError()], 2)):
        calls.clear(); failures[:] = errors
        with pytest.raises(mail.MailError):
            sender.send(EMAIL, '123456', 5, 'chave')
        assert len(calls) == tries
    assert 'example' not in caplog.text.lower() and '123456' not in caplog.text


def test_public_links_are_shown_only_when_valid(tmp_path, monkeypatch):
    def site(instagram, video=''):
        monkeypatch.setenv('ARENA_INSTAGRAM_URL', instagram)
        monkeypatch.setenv('ARENA_TUTORIAL_VIDEO_URL', video)
        answer = TestClient(create_app(tmp_path)).get('/api/site').json()
        return answer['instagram'], answer['tutorial_video']
    assert site('https://www.instagram.com/perfil.exemplo', 'https://www.instagram.com/reel/AbC_12-3/') == (
        'https://www.instagram.com/perfil.exemplo', 'https://www.instagram.com/reel/AbC_12-3/')
    for bad in ('', 'instagram.com/x', 'javascript:alert(1)', 'https://instagram.com.evil.example/x', 'https://www.instagram.com/x?y="'):
        assert site(bad, bad) == (None, None)
