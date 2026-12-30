from io import BytesIO
from email.message import Message
from urllib.error import HTTPError
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import MagicMock
import pytest
from recorder import benchmark_cloud as c
from recorder import benchmark as b

ACCOUNT='a'*32
ENV=dict(ARENA_R2_ACCOUNT=ACCOUNT, ARENA_R2_BUCKET=c.BUCKET,
         ARENA_R2_ACCESS_KEY='fake-access', ARENA_R2_SECRET_KEY='fake-secret')
URL=f'https://{ACCOUNT}.r2.cloudflarestorage.com/{c.BUCKET}/rejogada-v1/previews/test.mp4?signature=fake'


def test_credentials_and_limits():
    result=c.test_environment(ENV|{'ARENA_R2_PREVIEW_BYTES':'9999999999','MP_TOKEN':'fake'})
    assert result['ARENA_R2_PREVIEW_BYTES']=='500000000'
    assert result['ARENA_R2_ORDER_BYTES']=='1000000000'
    assert 'MP_TOKEN' not in result
    for env in ({}, ENV|{'ARENA_R2_BUCKET':'rejogada-media'}, ENV|{'ARENA_R2_ACCOUNT':'bad'}, ENV|{'ARENA_R2_SECRET_KEY':''}):
        with pytest.raises(ValueError): c.test_environment(env)


@pytest.mark.parametrize('url,group,expected', [(URL,'previews',True),(URL,'orders',False),
    (URL.replace(c.BUCKET,'rejogada-media'),'previews',False), (URL.replace('https:','http:'),'previews',False),
    (URL.replace('.com/','.com.evil/'),'previews',False),(URL.split('?')[0],'previews',False)])
def test_redirect_scope(url,group,expected):
    assert c.remote_url_allowed(url,ACCOUNT,group)==expected


class Response(BytesIO):
    status=200


def test_download_transport_and_no_credentials_forwarded(monkeypatch):
    opener=MagicMock()
    monkeypatch.setattr(c,'build_opener',lambda *a:opener)
    headers=Message();headers['Location']=URL
    opener.open.side_effect=[HTTPError('local',307,'redirect',headers,BytesIO()),Response(b'video')]
    assert c.download_media('http://127.0.0.1:8765','/api/previews/id?signature=local',ACCOUNT,'previews')==(5,'r2')
    assert opener.open.call_args_list[1].args[0].full_url==URL
    assert not opener.open.call_args_list[1].args[0].headers
    opener.open.side_effect=[Response(b'fallback')]
    assert c.download_media('http://127.0.0.1:8765','/api/previews/id',ACCOUNT,'previews')==(8,'local')


def test_unknown_redirect_rejected(monkeypatch):
    opener=MagicMock(); monkeypatch.setattr(c,'build_opener',lambda *a:opener)
    headers=Message(); headers['Location']='https://evil.example/?secret=secret'
    opener.open.side_effect=HTTPError('local',307,'redirect',headers,BytesIO())
    with pytest.raises(RuntimeError, match='Unexpected R2 redirect destination'):
        c.download_media('http://127.0.0.1:8765','/api/previews/id',ACCOUNT,'previews')
    assert opener.open.call_count==1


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


def test_default_profile_strips_r2_credentials(monkeypatch):
    for k,v in ENV.items(): monkeypatch.setenv(k,v)
    args=SimpleNamespace(encoder='cpu',optimized=False,dual_stream=False,r2_test=False)
    assert not any(k.startswith('ARENA_R2_') for k in b.benchmark_environment(args,'rtsp://local'))
    args.r2_test=True
    assert b.benchmark_environment(args,'rtsp://local')['ARENA_R2_BUCKET']==c.BUCKET


def test_media_retry_observable_and_redirect_still_checked(monkeypatch):
    opener=MagicMock(); monkeypatch.setattr(c,'build_opener',lambda *a:opener)
    sleep=MagicMock(); monkeypatch.setattr(c.time,'sleep',sleep)
    busy=Message();busy['Retry-After']='5'
    redirect=Message();redirect['Location']=URL
    opener.open.side_effect=[HTTPError('local',503,'busy',busy,BytesIO()),
        HTTPError('local',307,'redirect',redirect,BytesIO()),Response(b'video')]
    diagnostics={}
    assert c.download_media('http://127.0.0.1:8765','/api/previews/id',ACCOUNT,'previews',diagnostics=diagnostics)==(5,'r2')
    assert diagnostics=={'media_admission_retries':1,'media_admission_wait_s':5}
    sleep.assert_called_once_with(5.1)


@pytest.mark.parametrize('status,header',[(503,None),(403,'5'),(503,'invalid'),(503,'120')])
def test_media_retry_only_explicit_admission(monkeypatch,status,header):
    opener=MagicMock();monkeypatch.setattr(c,'build_opener',lambda *a:opener)
    headers=Message()
    if header is not None: headers['Retry-After']=header
    opener.open.side_effect=HTTPError('local',status,'failure',headers,BytesIO())
    with pytest.raises(RuntimeError,match=f'Local media HTTP {status}'):
        c.download_media('http://127.0.0.1:8765','/api/previews/id',ACCOUNT,'previews')
    assert opener.open.call_count==1
