"""Sends the one e-mail this service has: a short-lived code to open a purchase.

Off by default. Neither an address nor a code is ever logged.
"""
from datetime import UTC, datetime
import http.client
import json
import logging
import os
from pathlib import Path
import re
import ssl
import tempfile
import urllib.error
import urllib.request

LOG = logging.getLogger(__name__)
TEST_FILE = '.email-teste.txt'
SUBJECT = 'Seu código para recuperar a compra'
SENDER = re.compile(r'(?:[^<>"\r\n]{1,60} <[^<>\s@]{1,64}@[^<>\s@]{3,190}>|[^<>\s@]{1,64}@[^<>\s@]{3,190})')


class MailError(RuntimeError):
    pass


def message(code, minutes):
    # No link on purpose: customers should never learn to follow one from an e-mail.
    text = (f'Seu código é {code}\n\nDigite-o na página da Rejogada para abrir sua compra. '
            f'Ele vale por {minutes} minutos.\n\nSe você não pediu este código, ignore esta mensagem.')
    page = (f'<div style="font-family:Arial,sans-serif;color:#0b1712;font-size:16px;line-height:1.5;max-width:440px">'
            f'<p>Seu código é</p><p style="font-size:34px;font-weight:700;letter-spacing:6px;margin:12px 0">{code}</p>'
            f'<p>Digite-o na página da Rejogada para abrir sua compra. Ele vale por {minutes} minutos.</p>'
            f'<p style="color:#58645d;font-size:14px">Se você não pediu este código, ignore esta mensagem.</p></div>')
    return text, page


class TestMailer:
    """Nothing leaves the computer: the last message is kept in a private local file."""
    __test__ = False

    def __init__(self, storage: Path):
        self.path = storage / TEST_FILE

    def send(self, to, code, minutes, key):
        text, _ = message(code, minutes)
        try:
            fd, name = tempfile.mkstemp(prefix='.email-teste-', dir=self.path.parent)  # 0600
            with os.fdopen(fd, 'w') as f:
                f.write(f'{datetime.now(UTC).isoformat(timespec="seconds")}\nPara: {to}\nAssunto: {SUBJECT}\n\n{text}\n')
            os.replace(name, self.path)
        except OSError:
            raise MailError('test mailbox unavailable') from None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class ResendMailer:
    url = 'https://api.resend.com/emails'

    def __init__(self, token, sender):
        if not re.fullmatch(r're_[A-Za-z0-9_]{10,200}', token) or not SENDER.fullmatch(sender):
            raise ValueError('Invalid e-mail configuration')
        self._token, self.sender = token, sender

    def send(self, to, code, minutes, key):
        text, page = message(code, minutes)
        data = json.dumps({'from': self.sender, 'to': [to], 'subject': SUBJECT, 'text': text, 'html': page}).encode()
        for attempt in range(2):
            try:
                return self._post(data, key)
            except urllib.error.HTTPError as exc:
                LOG.warning('E-mail provider returned HTTP %s', exc.code)
                if exc.code < 500 or attempt:
                    raise MailError('refused') from None
            except (OSError, ValueError, http.client.HTTPException) as exc:
                LOG.warning('E-mail provider unreachable (%s)', type(exc).__name__)
                if attempt:
                    raise MailError('unreachable') from None

    def _post(self, data, key):
        # The same key in the second try: the provider never delivers it twice.
        request = urllib.request.Request(self.url, data=data, headers={
            'Authorization': 'Bearer ' + self._token, 'Content-Type': 'application/json',
            'Idempotency-Key': key, 'User-Agent': 'transactional-mail/1.0'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                             urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        with opener.open(request, timeout=8) as response:
            response.read(65536)


def make_mailer(storage: Path, *, live: bool):
    """None keeps recovery by e-mail off. A mistake here never takes the site down."""
    kind = os.getenv('ARENA_EMAIL_PROVIDER', 'disabled')
    if kind == 'disabled':
        return None
    if kind == 'test':
        if not live:
            return TestMailer(storage)
        LOG.error('The test mailbox is refused with real payments; recovery by e-mail stays off')
        return None
    if kind == 'resend':
        try:
            return ResendMailer(os.getenv('ARENA_EMAIL_API_KEY', ''), os.getenv('ARENA_EMAIL_FROM', ''))
        except ValueError:
            pass
    LOG.error('Invalid e-mail configuration; recovery by e-mail stays off')
    return None
