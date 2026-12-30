"""Real test-bucket cache drill; advance only the injected application clock."""
import argparse
from dataclasses import replace
from datetime import UTC, datetime
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from backend.orders import OrderStore
from backend.r2_cache import R2Cache, make_cache, PREFIX
from backend.speculative import Speculative
from recorder.benchmark_cloud import BUCKET, exclusive_bucket, test_environment


def exercise(cloud, store, root, clock, checks):
    """Tiny synthetic bytes, real SDK operations, no production files or clocks."""
    payload = b'rejogada-cache-drill-0123456789'
    path = root/'preview.mp4'
    path.write_bytes(payload)
    anchor = int(clock[0])
    clock[0] = anchor
    hot, cold, edge = uuid4(), uuid4(), uuid4()
    start = lambda age: datetime.fromtimestamp(anchor-age, UTC)
    def check(name, result):
        checks.append({'check':name,'passed':bool(result)})
        if not result:
            raise RuntimeError('Cache check failed: '+name)
    def remote():
        return {o['Key'] for page in cloud.client.get_paginator('list_objects_v2').paginate(Bucket=BUCKET, Prefix=PREFIX)
                for o in page.get('Contents', [])}
    def keys(identifier):
        return {k for k in remote() if k.endswith('/'+str(identifier)+'.mp4')}
    def cleanup():
        result=cloud.cleanup(store)
        check('remote_cleanup_success', result is not None)
    check('hot_published_before_24h', cloud.publish_preview(hot,path,start(86390)))
    original=keys(hot)
    check('hot_deadline_from_recording_not_upload', original=={f'{PREFIX}previews/{anchor+10}/{hot}.mp4'})
    count=cloud.uploads
    check('hot_deduplicated', cloud.publish_preview(hot,path,start(86390),demand=True) and cloud.uploads==count)
    check('cold_not_prefetched', not cloud.publish_preview(cold,path,start(90000)) and not keys(cold))
    check('cold_uploaded_on_demand', cloud.publish_preview(cold,path,start(90000),demand=True))
    cold_keys=keys(cold)
    check('cold_15min_expiry', cold_keys=={f'{PREFIX}previews/{anchor+900}/{cold}.mp4'})
    check('storage_admission_cap', not cloud.publish_preview(uuid4(),path,start(1)) and len(remote())==2)
    clock[0]=anchor+10
    cleanup()
    check('hot_removed_at_24h', not keys(hot) and cloud.preview_url(hot,anchor+1000) is None)
    check('local_source_preserved', path.read_bytes()==payload)
    check('old_hot_rehydrated', cloud.publish_preview(hot,path,start(86390),demand=True))
    check('cold_hit_does_not_extend_ttl', cloud.publish_preview(cold,path,start(90000),demand=True) and keys(cold)==cold_keys)
    clock[0]=anchor+900
    cleanup()
    check('cold_removed_at_15min', not keys(cold))
    clock[0]=anchor+910
    cleanup()
    check('rehydrated_removed_at_15min', not keys(hot))
    # The recording is still just within the 48h window, then expires.
    edge_start=start(172800-920)
    check('48h_edge_allowed_on_demand', cloud.publish_preview(edge,path,edge_start,demand=True))
    check('cold_ttl_clamped_to_48h', keys(edge)=={f'{PREFIX}previews/{anchor+920}/{edge}.mp4'})
    clock[0]=anchor+920
    cleanup()
    check('48h_edge_deleted_and_denied', not keys(edge) and not cloud.publish_preview(edge,path,edge_start,demand=True))
    check('preview_objects_empty', not remote())
    # Reset the injected clock for the order test; order timestamps use actual wall time.
    clock[0]=time.time()
    token=uuid4()
    order=store.create(token,{'court':'court01','mode':'replay','delivery':'combined','ranges':[]},
                       {'duration_seconds':30,'price_cents':250,'currency':'BRL'})
    spec=Speculative(store)
    check('unpaid_preparation_admitted', spec.schedule(order) and spec.claim()['id']==order['id'])
    target=root/'exports'/'orders'/order['id']; target.mkdir(parents=True)
    exported=target/'melhores-momentos.mp4'; exported.write_bytes(payload)
    spec.done(order['id'])
    check('unpaid_private_object_uploaded', cloud.publish_order(order,[exported]) and len(remote())==1)
    cleanup()
    check('unpaid_object_retained_before_expiry', len(remote())==1)
    clock[0]+=901
    cleanup()
    spec.cleanup(root,datetime.fromtimestamp(clock[0],UTC))
    check('abandoned_cloud_and_local_removed', not remote() and not target.exists())
    check('same_unpaid_order_not_rearmed', not spec.schedule(order,datetime.fromtimestamp(clock[0],UTC)))
    # Late paid order can still be generated again; no payment state fabricated by cache.
    clock[0]=time.time()
    check('late_simulated_payment_accepted', bool(store.mark_test_paid(order['id'],token)))
    check('paid_order_claimed', store.claim()['id']==order['id'])
    target.mkdir();exported.write_bytes(payload)
    check('paid_object_uploaded', cloud.publish_order(order,[exported]))
    store.finish(order['id'],True)
    cleanup()
    check('paid_object_retained', len(remote())==1)
    clock[0]+=7201
    cleanup()
    check('paid_object_removed_after_two_hours', not remote())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report',type=Path,required=True)
    args=p.parse_args()
    checks=[]
    report={'synthetic':True,'clock':'injected; no system clock changes','checks':checks,'status':'failed'}
    try:
        config=test_environment(os.environ)
        with exclusive_bucket(config), TemporaryDirectory(prefix='rejogada-cache-drill-') as tmp:
            root=Path(tmp)
            os.environ.update(config)
            sdk=make_cache(root)
            if sdk.config.bucket!=BUCKET: raise RuntimeError('Test bucket required')
            clock=[time.time()]
            # Two tiny preview objects exercise admission without spending the real budget.
            limit=2*len(b'rejogada-cache-drill-0123456789')
            cloud=R2Cache(root,replace(sdk.config,preview_limit=limit),sdk.client,transfers=sdk.transfers,clock=lambda:clock[0])
            exercise(cloud,OrderStore(root/'orders.sqlite3'),root,clock,checks)
        report['status']='passed'
    except Exception as exc:
        report['error_type']=type(exc).__name__
        # Do not include SDK request data or signed URLs.
    finally:
        args.report.write_text(json.dumps(report,indent=2))
    print('Cache drill:',report['status'],len(checks),'checks',flush=True)
    return int(report['status']!='passed')


if __name__=='__main__':
    raise SystemExit(main())
