"""Consult one existing Pix charge and, only with --apply, reconcile its order.

Never creates, cancels or refunds a charge: the only provider request is an
authenticated GET. The order changes only through the same verified transition the
API uses, when the provider confirms approval or a final state without any payment.
Consulting is read-only and may run with the API active; --apply needs it stopped.
"""
import argparse
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sqlite3
from uuid import UUID

from backend.fulfillment import worker_lease
from backend.orders import OrderStore
from backend.pix_live import LivePixService, environment
from backend.pix_sandbox import PixError, provider_status, verified
from recorder.storage_lock import storage_lock

MEANING = {'approved': 'pagamento aprovado: o pedido seguirá para a exportação', 'closed': 'encerrada sem pagamento: o pedido será expirado',
           'pending': 'ainda aguardando pagamento: nada a aplicar', 'review': 'estado sem regra automática: nada será alterado',
           'unverified': 'a resposta não corresponde ao pedido: nada será alterado'}


def local(path, oid):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        return db.execute('''SELECT o.status,o.payment_hold,o.price_cents,p.state,p.provider_id,p.payment_id
                             FROM orders o JOIN pix_live p ON p.order_id=o.id WHERE o.id=?''', (oid,)).fetchone()


def show(title, row):
    print(f"{title}: pedido={row['status']} retenção={row['payment_hold']} pix={row['state']} vinculado={'sim' if row['provider_id'] else 'não'}")


def amount(value):
    try:
        return f'{Decimal(str(value)):.2f}'
    except (InvalidOperation, ValueError):
        return 'não informado'


def consult(provider, row, oid, provider_id):
    """(provider data, conclusion). Prints no buyer, QR, link or credential."""
    data = provider.get(provider_id)
    try:
        conclusion = verified(data, oid, row['price_cents'], provider_id, row['payment_id'], live_identity=provider.identity)[2]
    except PixError:
        conclusion = 'unverified'
    order_state, order_detail, payment_state, payment_detail = provider_status(data)
    data = data if isinstance(data, dict) else {}
    print(f'Mercado Pago: cobrança={order_state}/{order_detail} pagamento={payment_state}/{payment_detail}')
    print(f"  valor={amount(data.get('total_amount'))} pago={amount(data.get('total_paid_amount'))} referência confere={'sim' if data.get('external_reference') == oid else 'NÃO'}")
    print(f'Conclusão: {MEANING[conclusion]}.')
    return data, conclusion


def settle(storage, provider, oid, provider_id, *, apply=False):
    path = storage / 'database' / 'orders.sqlite3'
    if not path.is_file() or path.is_symlink() or path.parent.is_symlink():
        raise SystemExit('Banco de pedidos não encontrado.')
    row = local(path, oid)
    if row is None:
        raise SystemExit('Pedido sem cobrança Pix real neste banco.')
    show('Rejogada', row)
    if row['provider_id'] and row['provider_id'] != provider_id:
        raise SystemExit('O pedido está vinculado a outra cobrança; nada foi consultado ou alterado.')
    if not apply:
        consult(provider, row, oid, provider_id)
        print('Somente consulta: nada foi alterado.')
        return
    try:
        with worker_lease(storage), storage_lock(storage):
            row = local(path, oid)
            if row['status'] != 'pending_payment':
                print('O pedido não está mais aguardando pagamento; nada foi alterado.')
                return
            data, conclusion = consult(provider, row, oid, provider_id)
            if conclusion not in ('approved', 'closed'):
                raise SystemExit('Nada foi alterado.')
            LivePixService(OrderStore(path), provider).apply(oid, data, recovery=not row['provider_id'])
    except RuntimeError as error:
        if isinstance(error, PixError):
            raise SystemExit('Conciliação não verificada; nada foi alterado.') from None
        raise SystemExit('Armazenamento em uso. Pare a arena-api e repita; nada foi alterado.') from None
    show('Atualizado', local(path, oid))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--storage', type=Path, required=True)
    parser.add_argument('--order', type=UUID, required=True)
    parser.add_argument('--provider-id', required=True)
    parser.add_argument('--apply', action='store_true', help='atualiza o pedido conforme a resposta verificada')
    args = parser.parse_args()
    provider, _ = environment()
    if provider is None:
        parser.error('Credenciais de produção não carregadas.')
    provider.accept_new = False
    try:
        settle(args.storage.resolve(strict=True), provider, str(args.order), args.provider_id, apply=args.apply)
    except PixError:
        raise SystemExit('O Mercado Pago não respondeu à consulta; nada foi alterado.') from None


if __name__ == '__main__':
    main()
