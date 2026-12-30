"""Inspect live unresolved intents and optionally bind a verified existing provider order.
Never creates, cancels or refunds a payment. Run with the live API stopped.
"""
import argparse
from pathlib import Path
from uuid import UUID

from backend.fulfillment import worker_lease
from backend.orders import OrderStore
from backend.pix_live import environment, LivePixService
from backend.pix_sandbox import PixError
from recorder.storage_lock import storage_lock


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--storage',type=Path,default=Path('storage'))
    parser.add_argument('--bind-order',type=UUID)
    parser.add_argument('--provider-id')
    args=parser.parse_args()
    if bool(args.bind_order)!=bool(args.provider_id):
        parser.error('Both binding arguments are required')
    storage=args.storage.resolve(strict=True)
    path=storage/'database'/'orders.sqlite3'
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
        parser.error('Existing payment database required')
    provider,secret=environment()
    if provider is None or not secret:
        parser.error('Production credentials required')
    with worker_lease(storage),storage_lock(storage):
        service=LivePixService(OrderStore(path),provider)
        service.recover()
        if args.bind_order:
            try:
                service.bind_missing(str(args.bind_order),args.provider_id)
            except PixError:
                raise SystemExit('Binding not verified; source hold retained') from None
        with service.store.connection() as db:
            for row in db.execute('''SELECT o.id,o.status,o.payment_hold,p.state,p.provider_id,o.refund_state
                FROM orders o JOIN pix_live p ON o.id=p.order_id
                WHERE o.status='pending_payment' OR o.refund_state IN ('queued','submitted','review')'''):
                print(dict(row))
    print('Inspection complete; no new charge, cancellation or refund requested.')


if __name__=='__main__':
    main()
