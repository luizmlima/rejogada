"""Private admin service. Bind only to loopback; never publish via public proxy."""
from datetime import date, datetime, timedelta, UTC
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import UUID
import logging
import secrets
import time

from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from backend.admin import (ASSETS, SECURITY, STATUSES, snapshot, register_order_status, PAID_CENTS_SQL, CHECK_INTERVAL,
                           CHECKS_PER_MINUTE, can_check, payment_label, payment_rows, payment_view, waiting_answer)
from backend import reports, support
from backend.legal import acceptance
from backend.admin_auth import load_credentials, verify
from backend.orders import OrderStore, OrderConflict, OrderCapacity
from backend.public_security import PublicGuard, safe_validation_error
from recorder.continuous import ARENA_ZONE
from recorder.settings import Settings, load_settings, save_settings
from recorder.storage_lock import storage_lock, StorageBusy

LOG=logging.getLogger(__name__)
COOKIE='arena_admin_session'
TTL=30*60

class Login(BaseModel):
    model_config=ConfigDict(extra='forbid')
    password: str=Field(max_length=128)

class SupportAnswer(BaseModel):
    model_config=ConfigDict(extra='forbid')
    answer: str=Field(min_length=1,max_length=support.MAX_ANSWER)

class OperationalSettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    start: str
    end: str
    maintenance: str
    weekend_start: str | None = None


def create_admin_app(storage=Path('storage'), *, testing=False, local_port=8001):
    if not isinstance(local_port, int) or not 1 <= local_port <= 65535:
        raise ValueError('Invalid local admin port')
    storage=Path(storage).resolve()
    app=FastAPI(title='Rejogada Admin',docs_url=None,redoc_url=None,openapi_url=None)
    app.add_exception_handler(RequestValidationError, safe_validation_error)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost']+(['testserver'] if testing else []))
    origins={f'http://127.0.0.1:{local_port}',f'http://localhost:{local_port}'} | ({'http://testserver'} if testing else set())
    state_lock=Lock(); store_lock=Lock(); sessions={}; failures=[]; store=None; host=reports.Host()
    def get_store():
        nonlocal store
        with store_lock:
            if store is None:
                store=OrderStore(storage/'database'/'orders.sqlite3')
            return store
    def response(data, **kwargs):
        return JSONResponse(data,headers=SECURITY,**kwargs)
    @app.middleware('http')
    async def boundary(request, call_next):
        if not testing and (request.client is None or request.client.host not in ('127.0.0.1','::1')):
            return response({'detail':'Private admin only'},status_code=403)
        if request.method not in ('GET','HEAD','OPTIONS') and request.headers.get('origin') not in origins:
            return response({'detail':'Invalid origin'},status_code=403)
        try:
            if request.url.path.startswith('/api/admin/'):
                with storage_lock(storage):
                    result=await call_next(request)
            else:
                result=await call_next(request)
        except StorageBusy:
            return response({'detail':'Manutenção em andamento. Tente novamente.'},status_code=503)
        for key,value in SECURITY.items():
            result.headers[key]=value
        return result
    def auth(request):
        token=request.cookies.get(COOKIE,'')
        with state_lock:
            expiry=sessions.get(token,0)
            if expiry <= time.monotonic():
                sessions.pop(token,None)
                raise HTTPException(401,'Sessão expirada. Entre novamente.')
        return token
    @app.get('/admin')
    def page():
        return FileResponse(ASSETS/'index.html',media_type='text/html')
    @app.get('/admin/app.js')
    def script():
        return FileResponse(ASSETS/'app.js',media_type='text/javascript')
    @app.get('/admin/style.css')
    def style():
        return FileResponse(ASSETS/'style.css',media_type='text/css')
    @app.post('/api/admin/login')
    def login(body: Login):
        credentials=load_credentials(storage)
        if not credentials:
            raise HTTPException(503,'Configure as credenciais no terminal.')
        if credentials.get('mode') != 'password' or 'totp' in credentials:
            raise HTTPException(503,'Credenciais antigas. Configure novamente pelo terminal.')
        with state_lock:
            now=time.monotonic()
            failures[:]=[t for t in failures if now-t<300]
            if len(failures)>=5:
                raise HTTPException(429,'Muitas tentativas. Aguarde cinco minutos.',headers={'Retry-After':'300'})
            if not verify(credentials,body.password):
                failures.append(now); LOG.warning('Administrative login rejected')
                raise HTTPException(401,'Senha inválida.')
            failures.clear()
            sessions.clear()  # one administrator session; new login invalidates old one
            token=secrets.token_urlsafe(32); sessions[token]=now+TTL
        LOG.info('Administrative login accepted')
        result=response({'authenticated':True})
        result.set_cookie(COOKIE,token,max_age=TTL,httponly=True,samesite='strict',path='/api/admin')
        return result
    @app.post('/api/admin/logout')
    def logout(request: Request):
        with state_lock:
            sessions.pop(request.cookies.get(COOKIE,''),None)
        result=response({'authenticated':False}); result.delete_cookie(COOKIE,path='/api/admin',httponly=True,samesite='strict'); return result
    @app.get('/api/admin/overview')
    def overview(request: Request):
        auth(request)
        now=datetime.now(UTC)
        return response(snapshot(storage,get_store(),30,now) | {'host':host.read(),'services':reports.services(storage,now)})
    @app.get('/api/admin/sales')
    def sales(request: Request, group: Literal['day','week','month']='day'):
        auth(request)
        now=datetime.now(UTC)
        with get_store().connection() as db:
            db.execute('BEGIN')
            register_order_status(db, now)
            return response(reports.sales(db, now, group, PAID_CENTS_SQL))
    @app.get('/api/admin/monitoring')
    def monitoring(request: Request):
        auth(request)
        now=datetime.now(UTC)
        return response({'availability':reports.availability(storage,load_settings(storage),now),'usage':reports.usage(storage,now)})
    @app.put('/api/admin/settings')
    def update(request: Request, body: OperationalSettings):
        auth(request)
        try:
            settings=Settings(**body.model_dump()); save_settings(storage,settings)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from None
        LOG.info('Administrative operational settings updated')
        return response(settings.payload())
    @app.get('/api/admin/orders')
    def orders(request: Request, start: date|None=None, end: date|None=None, status: str|None=None,
               court: str|None=None, payment: Literal['live','test']|None=None, refund: Literal['pending','done']|None=None, page: int=Query(1,ge=1,le=100000)):
        auth(request)
        if (status and status not in STATUSES) or (court and court not in ('court01','court02','court03','court04')) or (start and end and start>end):
            raise HTTPException(422,'Filtros inválidos.')
        if end==date.max:
            raise HTTPException(422,'Data final inválida.')
        filters=[]; args=[]
        if start:
            filters.append('created_at >= ?');args.append(datetime.combine(start,datetime.min.time(),ARENA_ZONE).astimezone(UTC).isoformat())
        if end:
            filters.append('created_at < ?');args.append(datetime.combine(end+timedelta(days=1),datetime.min.time(),ARENA_ZONE).astimezone(UTC).isoformat())
        if status: filters.append('(CASE WHEN payment_hold=1 THEN status ELSE effective_status(status, ready_at, created_at) END) = ?');args.append(status)
        if court: filters.append("json_extract(selection, '$.court') = ?");args.append(court)
        if payment: filters.append("payment_source "+("=" if payment=='live' else "!=")+" 'pix_live' AND "+PAID_CENTS_SQL+">0")
        if refund: filters.append("refund_state IN ('confirmed','simulated')" if refund=='done' else "status='failed' AND refund_state NOT IN ('confirmed','simulated')")
        where=' WHERE '+' AND '.join(filters) if filters else ''
        now = datetime.now(UTC)
        with get_store().connection() as db:
            db.execute('BEGIN')
            register_order_status(db, now)
            summary=db.execute(f"SELECT COUNT(*) n, COALESCE(SUM(CASE WHEN payment_source!='pix_live' THEN {PAID_CENTS_SQL} ELSE 0 END),0) paid, COALESCE(SUM(CASE WHEN payment_source='pix_live' THEN {PAID_CENTS_SQL} ELSE 0 END),0) live FROM orders"+where,args).fetchone()
            rows=db.execute('SELECT * FROM orders'+where+' ORDER BY created_at DESC,id DESC LIMIT 20 OFFSET ?',args+[(page-1)*20]).fetchall()
            payments=payment_rows(db,[row['id'] for row in rows])
        data=[{k:v for k,v in OrderStore.public(row, now=now).items() if k!='ranges'} | {'payment_label':payment_label(payments[row['id']])} for row in rows]
        return response({'orders':data,'total':summary['n'],'simulated_paid_cents':summary['paid'],'live_paid_cents':summary['live'],'page':page,'page_size':20})
    @app.get('/api/admin/orders/{identifier}')
    def detail(request: Request,identifier: UUID):
        auth(request)
        with get_store().connection() as db:
            row=db.execute('SELECT * FROM orders WHERE id=?',(str(identifier),)).fetchone()
        if row is None: raise HTTPException(404,'Pedido não encontrado.')
        with get_store().connection() as db:
            events = [dict(event) for event in db.execute('SELECT event,created_at FROM order_events WHERE order_id=? ORDER BY id DESC LIMIT 20', (str(identifier),))]
            pix = None
            for table, label in (('pix_live','production'), ('pix_sandbox','sandbox')):
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                    payment = db.execute(f'SELECT state,provider_id,payment_id FROM {table} WHERE order_id=?', (str(identifier),)).fetchone()
                    if payment:
                        pix = dict(payment) | {'environment': label}
                        break
            payment = payment_view(payment_rows(db, [str(identifier)])[str(identifier)], datetime.now(UTC))
            accepted = acceptance(db, identifier)
        return response(OrderStore.public(row) | {'acceptance': accepted, 'payment_source': row['payment_source'], 'payment_hold': bool(row['payment_hold']),
                        'export_failures': row['export_failures'], 'export_retry_at': row['export_retry_at'],
                        'payment': payment, 'can_requeue': OrderStore.can_admin_requeue(row), 'pix_admin': pix, 'events': events})
    @app.post('/api/admin/orders/{identifier}/check-payment', status_code=202)
    def check_payment(request: Request, identifier: UUID):
        """Ask the API to consult the provider. This service holds no payment credential
        and cannot set a payment state; it only registers the request."""
        auth(request)
        oid, now = str(identifier), datetime.now(UTC)
        with get_store().connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = payment_rows(db, [oid]).get(oid)
            if row is None:
                raise HTTPException(404, 'Pedido não encontrado.')
            if not can_check(row):
                raise HTTPException(409, 'Este pedido não tem pagamento pendente de conciliação.')
            if waiting_answer(row, now):
                raise HTTPException(409, 'Já existe uma consulta em andamento para este pedido.')
            latest = max(filter(None, (row['requested_at'], row['answered_at'])), default=None)
            wait = CHECK_INTERVAL - (now - datetime.fromisoformat(latest)) if latest else timedelta(0)
            if wait > timedelta(0):
                seconds = max(1, round(wait.total_seconds()))
                raise HTTPException(429, f'Aguarde {seconds} s para consultar este pedido novamente.', headers={'Retry-After': str(seconds)})
            if db.execute('SELECT COUNT(*) FROM payment_checks WHERE requested_at>?', ((now-timedelta(minutes=1)).isoformat(),)).fetchone()[0] >= CHECKS_PER_MINUTE:
                raise HTTPException(429, 'Muitas consultas seguidas. Aguarde um minuto.', headers={'Retry-After': '60'})
            db.execute("""INSERT INTO payment_checks(order_id,requested_at) VALUES (?,?)
                ON CONFLICT(order_id) DO UPDATE SET requested_at=excluded.requested_at""", (oid, now.isoformat()))
            OrderStore.event(db, oid, 'admin_payment_check')
        LOG.info('Administrative payment check requested for %s', identifier)
        return response({'requested_at': now.isoformat()}, status_code=202)
    @app.get('/api/admin/support')
    def support_requests(request: Request, page: int = Query(1, ge=1, le=100000)):
        auth(request)
        with get_store().connection() as db:
            return response(support.page(db, page))
    @app.post('/api/admin/support/{identifier}/answer')
    def support_answer(request: Request, identifier: int, body: SupportAnswer):
        auth(request)
        text = body.answer.strip()
        if not text:
            raise HTTPException(422, 'Escreva a resposta.')
        with get_store().connection() as db:
            if not support.answer(db, identifier, text):
                raise HTTPException(409, 'Solicitação já respondida ou inexistente.')
        LOG.info('Support request %d answered', identifier)
        return response({'answered': True})
    @app.post('/api/admin/orders/{identifier}/requeue')
    def requeue(request: Request, identifier: UUID):
        auth(request)
        try:
            order = get_store().admin_requeue(identifier)
        except OrderConflict as exc:
            raise HTTPException(409, str(exc)) from None
        except OrderCapacity as exc:
            raise HTTPException(503, str(exc), headers={'Retry-After':'60'}) from None
        if order is None:
            raise HTTPException(404, 'Pedido não encontrado.')
        LOG.info('Administrative export retry for %s', identifier)
        return response(order)
    app.add_middleware(PublicGuard)
    return app

app=create_admin_app()
