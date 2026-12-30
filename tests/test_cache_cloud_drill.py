from datetime import UTC, datetime
import time
from backend.orders import OrderStore
from backend.r2_cache import Config, R2Cache
from recorder.cache_cloud_drill import exercise
from test_r2_speculative import FakeS3


def test_entire_cache_drill_with_fake_transport(tmp_path):
    clock=[time.time()]
    sdk=FakeS3()
    cloud=R2Cache(tmp_path,Config('a'*32,'rejogada-homologacao',preview_limit=2*len(b'rejogada-cache-drill-0123456789')),sdk,clock=lambda:clock[0])
    checks=[]
    exercise(cloud,OrderStore(tmp_path/'orders.sqlite3'),tmp_path,clock,checks)
    assert len(checks)>=25 and all(c['passed'] for c in checks)
    assert not sdk.files
