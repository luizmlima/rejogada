"""Isolation of the measurements with the real R2: only the empty homologation bucket."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re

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
