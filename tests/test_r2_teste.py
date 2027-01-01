from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'infrastructure' / 'benchmarks'))
import r2_teste as c

ENV=dict(ARENA_R2_ACCOUNT='a'*32, ARENA_R2_BUCKET=c.BUCKET,
         ARENA_R2_ACCESS_KEY='fake-access', ARENA_R2_SECRET_KEY='fake-secret')


def test_credentials_and_limits():
    result=c.test_environment(ENV|{'ARENA_R2_PREVIEW_BYTES':'9999999999','MP_TOKEN':'fake'})
    assert result['ARENA_R2_PREVIEW_BYTES']=='500000000'
    assert result['ARENA_R2_ORDER_BYTES']=='1000000000'
    assert 'MP_TOKEN' not in result
    for env in ({}, ENV|{'ARENA_R2_BUCKET':'rejogada-media'}, ENV|{'ARENA_R2_ACCOUNT':'bad'}, ENV|{'ARENA_R2_SECRET_KEY':''}):
        with pytest.raises(ValueError): c.test_environment(env)


def test_exclusive_bucket_refuses_nonempty_and_cleans_own_prefix(monkeypatch,tmp_path):
    from backend import r2_cache
    monkeypatch.setattr(Path,'home',lambda:tmp_path)
    client=MagicMock()
    cloud=SimpleNamespace(config=SimpleNamespace(bucket=c.BUCKET),client=client)
    monkeypatch.setattr(r2_cache,'make_cache',lambda _:cloud)
    client.list_objects_v2.return_value={'Contents':[{'Key':'unrelated'}]}
    with pytest.raises(RuntimeError,match='not empty'):
        with c.exclusive_bucket(ENV): pytest.fail('must not start')
    client.delete_object.assert_not_called()
    client.list_objects_v2.return_value={}
    client.get_paginator.return_value.paginate.return_value=[{'Contents':[{'Key':'rejogada-v1/previews/test'}]}]
    with c.exclusive_bucket(ENV): pass
    client.delete_object.assert_called_once_with(Bucket=c.BUCKET,Key='rejogada-v1/previews/test')
