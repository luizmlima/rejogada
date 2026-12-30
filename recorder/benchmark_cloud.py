"""Real R2 benchmark isolation and transport measurements (synthetic media only)."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BUCKET = 'rejogada-homologacao'
KEYS = ('ARENA_R2_ACCOUNT', 'ARENA_R2_BUCKET', 'ARENA_R2_ACCESS_KEY', 'ARENA_R2_SECRET_KEY')


def test_environment(source):
    if source.get('ARENA_R2_BUCKET') != BUCKET or not all(source.get(k) for k in KEYS):
        raise ValueError('Exclusive rejogada-homologacao credentials required; production bucket prohibited')
    if not re.fullmatch('[a-f0-9]{32}', source['ARENA_R2_ACCOUNT']):
        raise ValueError('Invalid R2 account')
    return {k: source[k] for k in KEYS} | {
        'ARENA_R2_ENABLED': '1', 'ARENA_R2_PREVIEW_BYTES': '500000000',
        'ARENA_R2_ORDER_BYTES': '1000000000', 'ARENA_R2_UPLOAD_MBPS': '8'}


@contextmanager
def exclusive_bucket(env):
    """Same local lock as Playwright; reject a nonempty bucket before deletion."""
    from backend.r2_cache import make_cache, PREFIX
    # Make the client with explicit test settings, then restore parent env.
    config = test_environment(env)
    lockdir = Path.home()/'.cache'/'rejogada'
    lockdir.mkdir(parents=True, exist_ok=True)
    with (lockdir/'r2-test.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = {k: os.environ.get(k) for k in config}
        try:
            os.environ.update(config)
            cloud = make_cache(Path('.'))
        finally:
            for k, value in previous.items():
                if value is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = value
        if cloud.config.bucket != BUCKET:
            raise RuntimeError('Production bucket prohibited')
        client = cloud.client
        if client.list_objects_v2(Bucket=BUCKET, MaxKeys=1).get('Contents'):
            raise RuntimeError('Test bucket is not empty; no deletion performed')
        try:
            yield
        finally:
            keys = [obj['Key'] for page in client.get_paginator('list_objects_v2').paginate(Bucket=BUCKET, Prefix=PREFIX)
                    for obj in page.get('Contents', [])]
            for key in keys:
                client.delete_object(Bucket=BUCKET, Key=key)
            if client.list_objects_v2(Bucket=BUCKET, MaxKeys=1).get('Contents'):
                raise RuntimeError('Test bucket is not empty after cleanup')
            print(f'R2 cleanup: {len(keys)} synthetic objects removed; bucket empty.', flush=True)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def remote_url_allowed(url, account, group):
    try:
        parsed = urlsplit(url)
        return (group in ('previews', 'orders') and parsed.scheme == 'https'
                and parsed.netloc == account+'.r2.cloudflarestorage.com'
                and parsed.path.startswith('/'+BUCKET+'/rejogada-v1/'+group+'/')
                and bool(parsed.query) and not parsed.fragment)
    except (ValueError, TypeError):
        return False


def download_media(base, path, account, group, *, timeout=120, diagnostics=None):
    """Observe the actual transport, never forward app tokens or follow unknown hosts.

    A local 200 means origin fallback. A 307 must lead to the designated private
    test bucket. No signed query strings are returned or included in errors.
    """
    required = '/api/previews/' if group == 'previews' else '/api/downloads/'
    if group not in ('previews', 'orders') or not path.startswith(required):
        raise ValueError('Unexpected application media path')
    opener = build_opener(NoRedirect())
    def consume(response):
        with response:
            if response.status != 200:
                raise RuntimeError(f'Unexpected media HTTP {response.status}')
            size = 0
            while data := response.read(256*1024):
                size += len(data)
            if not size:
                raise RuntimeError('Empty media response')
            return size
    try:
        # A local admission rejection is safe to retry. Keep it observable,
        # and never retry a partial body, remote failure or invalid ticket.
        budget = 90
        for attempt in range(5):
            try:
                return consume(opener.open(Request(base+path), timeout=timeout)), 'local'
            except HTTPError as exc:
                with exc:
                    location = exc.headers.get('Location', '')
                    delay = exc.headers.get('Retry-After', '')
                    if exc.code == 307:
                        if not remote_url_allowed(location, account, group):
                            raise RuntimeError('Unexpected R2 redirect destination') from None
                        break
                    if not (exc.code in (429,503) and delay.isdigit() and
                            1 <= int(delay) <= min(60,budget) and attempt < 4):
                        raise RuntimeError(f'Local media HTTP {exc.code}') from None
                    wait = int(delay)
                budget -= wait
                if diagnostics is not None:
                    diagnostics['media_admission_retries'] = diagnostics.get('media_admission_retries', 0)+1
                    diagnostics['media_admission_wait_s'] = diagnostics.get('media_admission_wait_s', 0)+wait
                time.sleep(wait+.1)
        # New request, no order token or application signature headers.
        try:
            return consume(opener.open(Request(location), timeout=timeout)), 'r2'
        except HTTPError as exc:
            with exc:
                raise RuntimeError(f'R2 media HTTP {exc.code}') from None
    except (URLError, OSError, TimeoutError):
        raise RuntimeError('Media network/transfer failure') from None
