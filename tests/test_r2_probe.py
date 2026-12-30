from io import BytesIO
from unittest.mock import MagicMock
from urllib.error import HTTPError

import pytest

from backend import r2_probe


@pytest.mark.parametrize('status,body', [
    (401, b''), (403, b''), (404, b''),
    (400, b'<Error><Code>InvalidArgument</Code><Message>Authorization</Message></Error>'),
    (400, b'<Error><Code>InvalidArgument</Code><Message>Invalid Argument: Authorization</Message></Error>'),
])
def test_unsigned_rejection(monkeypatch, status, body):
    def request(url, timeout):
        raise HTTPError(url, status, 'error', {}, BytesIO(body))
    monkeypatch.setattr(r2_probe, 'urlopen', request)
    r2_probe.verify_anonymous_denied('https://example.invalid/bucket/probe')


@pytest.mark.parametrize('status,body', [
    (400, b'<Error><Code>InvalidArgument</Code><Message>Other argument</Message></Error>'),
    (400, b'<Error><Code>OtherError</Code><Message>Authorization</Message></Error>'),
    (400, b'not XML'), (429, b''), (500, b''),
])
def test_unexpected_error_is_not_a_pass(monkeypatch, status, body):
    def request(url, timeout):
        raise HTTPError(url, status, 'error', {}, BytesIO(body))
    monkeypatch.setattr(r2_probe, 'urlopen', request)
    with pytest.raises(RuntimeError, match=f'HTTP {status}'):
        r2_probe.verify_anonymous_denied('https://example.invalid/bucket/probe')


def test_anonymous_success_is_not_a_pass(monkeypatch):
    monkeypatch.setattr(r2_probe, 'urlopen', MagicMock())
    with pytest.raises(RuntimeError, match='unexpectedly allowed'):
        r2_probe.verify_anonymous_denied('https://example.invalid/bucket/probe')


class CorsResponse(BytesIO):
    def __init__(self, body, status, origin):
        super().__init__(body)
        self.status = status
        self.headers = {'Access-Control-Allow-Origin': origin,
                        'Access-Control-Expose-Headers': 'ETag, Content-Range'}


def test_signed_cors_checks_full_and_range(monkeypatch):
    origin = 'http://127.0.0.1:8765'
    payload = b'example'
    calls = []
    def open_request(request, timeout):
        assert request.get_header('Origin') == origin
        calls.append(request.get_header('Range'))
        return CorsResponse(payload[:4] if calls[-1] else payload, 206 if calls[-1] else 200, origin)
    monkeypatch.setattr(r2_probe, 'urlopen', open_request)
    assert len(r2_probe.verify_signed_cors('https://example.invalid/?secret=1', origin, payload)) == 2
    assert calls == [None, 'bytes=0-3']


def test_signed_cors_rejects_wrong_origin(monkeypatch):
    monkeypatch.setattr(r2_probe, 'urlopen', lambda *a, **kw: CorsResponse(b'example', 200, 'https://rejogada.com.br'))
    with pytest.raises(RuntimeError, match='CORS does not allow http://127.0.0.1:8765'):
        r2_probe.verify_signed_cors('https://example.invalid/?secret=1', 'http://127.0.0.1:8765', b'example')


def test_signed_cors_http_failure_does_not_include_signature(monkeypatch):
    def open_request(request, timeout):
        raise HTTPError(request.full_url, 403, 'error', {}, BytesIO(b''))
    monkeypatch.setattr(r2_probe, 'urlopen', open_request)
    with pytest.raises(RuntimeError, match='HTTP 403') as exc:
        r2_probe.verify_signed_cors('https://example.invalid/?secret=1', 'http://127.0.0.1:8765', b'example')
    assert 'secret' not in str(exc.value)
