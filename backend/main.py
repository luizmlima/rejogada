"""Single-arena API: loopback only, published through the protected tunnel."""
from contextlib import asynccontextmanager, ExitStack
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from functools import partial
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Literal
from uuid import UUID, uuid4
import logging
from math import ceil
import os
import time

from fastapi import Cookie, FastAPI, Header, HTTPException, Path as PathField, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, UUID4

from backend.pix_webhook import valid_signature
from backend.pix_live import MercadoPagoProduction, LivePixService
from backend.orders import OrderCapacity, OrderConflict, OrderStore
from backend.pix_sandbox import PixService, PixError, require_sandbox, MARKER, AMOUNT_CENTS
from backend.public_security import (PublicGuard, client_identity, private_file, safe_validation_error,
                                     preview_budget, preview_capacity, ABANDONED, BUSY_DETAIL, READY_ONLY, OrderQuota, PREVIEW_LINK_SECONDS, PREVIEW_TTL_SECONDS)
from backend.edit_pass import EditPasses, GRACE_SECONDS, HEADER as EDIT_PASS
from backend.filmstrips import FILMSTRIP_SECONDS, Filmstrips
from backend.preview_cache import PreviewCache
from backend.preview_capacity import SecondLane, calm
from backend.preview_turn import AHEAD_DELAY, KEEP_SECONDS, PreviewTurn
from backend.preview_warm import BACKLOG_SECONDS, QUIET_SECONDS, Backlog, PairTimes, pair_of, warm_ranges
from backend.preview_upload import PreviewUploads
from backend.r2_cache import R2Cache, make_cache
from backend.usage import Usage
from backend.speculative import Speculative
from backend.catalog_cache import CatalogCache
from recorder.deployment import StorageUnavailable, require_recording_capacity
from backend.media_delivery import MediaDelivery
from backend.fulfillment import Tickets, filenames, worker, worker_lease
from backend.order_upload import upload_loop
from backend.mailer import make_mailer
from backend.recovery import COOKIE, SESSION_SECONDS, Recovery, Refused
from backend.site import public_links
from backend import legal as legal_texts, support
from recorder.catalog import CatalogError, load_catalog, select_range, utc
from recorder.continuous import ARENA_ZONE, COURTS
from video_worker import ClipRange, generate_preview
from video_worker.exceptions import VideoError
from video_worker.processor import generate_preview_pair, generate_preview_pieces
from video_worker.encoding import background_video, encoder_status, exporting, give_way, video_free, video_idle, video_wanted, VideoBusy, VideoPreempted
from recorder.substreams import alternate_pieces
from recorder.storage_lock import StorageBusy, storage_lock

log = logging.getLogger(__name__)

MAX_SECOND = 2**33  # beyond any recording, within datetime


class TimeRange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    start: datetime
    end: datetime


class PreviewRequest(TimeRange):
    ahead: bool = False  # the player still has another block to show meanwhile


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Literal['replay', 'full_hour'] = 'replay'
    ranges: list[TimeRange] = Field(min_length=1, max_length=30)


class OrderRequest(QuoteRequest):
    model_config = ConfigDict(extra='forbid')
    delivery: Literal['combined', 'individual', 'both'] = 'combined'
    quality: Literal['original', 'social'] = 'original'


class Accepted(BaseModel):
    """The very documents shown beside the box the customer ticked."""
    model_config = ConfigDict(extra='forbid')
    termos: str = Field(max_length=64)
    privacidade: str = Field(max_length=64)


class CodeRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: str = Field(max_length=254)


class PixRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str | None = Field(None, max_length=254)
    accepted: Accepted | None = None


class SupportRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    key: UUID4
    kind: Literal['cancelamento', 'reclamacao', 'duvida', 'privacidade']
    message: str = Field(min_length=1, max_length=support.MAX_MESSAGE)
    order_id: UUID | None = None


class SupportCheck(BaseModel):
    model_config = ConfigDict(extra='forbid')
    protocol: str = Field(min_length=12, max_length=20)


class RecoveryCheck(BaseModel):
    model_config = ConfigDict(extra='forbid')
    challenge: str = Field(min_length=20, max_length=60)
    code: str = Field(pattern=r'^[0-9]{6}$')


def create_app(storage: Path = Path('storage'), *, test_payments: bool | None = None,
               public_mode: bool | None = None, pix_provider=None, pix_webhook_secret: str | None = None,
               recording_window_hours: int | None = None,
               trust_cloudflare: bool = False, catalog_cache_seconds: float = 0,
               expose_docs: bool = True, cloud=None, mailer=None, legal=None) -> FastAPI:
    storage = Path(storage).resolve()
    enabled = os.getenv('ARENA_TEST_PAYMENTS') == '1' if test_payments is None else test_payments
    public_mode = os.getenv('ARENA_PUBLIC_MODE') == '1' if public_mode is None else public_mode
    if public_mode and enabled:
        raise RuntimeError('Public mode cannot be combined with simulated payments.')
    pix_enabled = pix_provider is not None
    pix_live = isinstance(pix_provider, MercadoPagoProduction)
    if pix_live:
        if enabled or public_mode or not pix_webhook_secret or (storage / MARKER).exists():
            raise RuntimeError("Production Pix requires a protected, non-simulated pilot with webhook authentication")
    elif pix_enabled:
        if enabled or public_mode:
            raise RuntimeError('Pix sandbox cannot be combined with public or simulated mode')
        require_sandbox(storage)
    elif (storage / MARKER).exists():
        raise RuntimeError('Sandbox storage requires explicit Pix sandbox mode')
    if pix_webhook_secret and not pix_enabled:
        raise RuntimeError('Webhook secret requires Pix mode')
    fulfill_enabled = enabled or pix_enabled
    # Explicit cloud instance for isolated integration tests; actual credentials opt-in.
    cloud = cloud if cloud is not None else make_cache(storage)
    preview_uploads = PreviewUploads(cloud) if cloud is not None else None
    if cloud is not None and recording_window_hours != 48:
        raise ValueError("R2 requires the bounded 48-hour pilot")
    recovery = Recovery(storage, mailer if mailer is not None else make_mailer(storage, live=pix_live))
    links = public_links()
    legal = legal if legal is not None else legal_texts.Legal()
    desk = support.Desk()
    speculative = None
    speculate_enabled = fulfill_enabled and os.getenv("ARENA_SPECULATIVE_EXPORT", "0") == "1"
    pix = None
    tickets = Tickets()
    preview_tickets = Tickets()
    if recording_window_hours is not None and recording_window_hours <= 0:
        raise ValueError("Recording window must be positive")
    public_window = timedelta(hours=recording_window_hours) if recording_window_hours is not None else None

    edit_passes = EditPasses(public_window.total_seconds()) if public_window is not None else None

    def cutoff():
        return datetime.now(UTC) - public_window if public_window is not None else None

    def preview_result(identifier, start):
        url = f"/api/previews/{identifier}"
        if public_window is not None:
            left = int((start + public_window).timestamp())
            if left <= time.time():  # admitted by an edit pass
                left += GRACE_SECONDS
            expires = min(left, int(time.time()) + PREVIEW_LINK_SECONDS)
            signature = preview_tickets.signature(identifier, "preview", expires)
            url += f"?expires={expires}&signature={signature}"
        result = {"id": str(identifier), "url": url, "watermarked": True}
        if cloud is not None:
            result["local_url"] = url + ("&" if "?" in url else "?") + "local=1"
        return result
    usage = Usage(storage)
    if isinstance(cloud, R2Cache):
        cloud.usage = usage
    media = MediaDelivery(usage, cloud.idle_mbps if isinstance(cloud, R2Cache) else None)
    # Previews prepared before anybody asked, since this process started.
    preparation = {'pairs': 0, 'recent': 0, 'last_delay_s': None, 'backlog': 0, 'backlog_left': None}

    def service_state():
        # Read by the private panel from the local metrics file, never published.
        r2 = cloud.status() if isinstance(cloud, R2Cache) else None
        if r2 is not None and r2['synced']:
            usage.peak('r2_peak_bytes', r2['preview_bytes'] + r2['order_bytes'])
        return {'encoder': encoder_status(), 'r2': r2, 'preparation': dict(preparation) if warm_enabled else None,
                'preview_lanes': second_lane.status()}

    def served(group, remote, local):
        # Local answers include those the browser asked for after R2 failed.
        usage.add(f"{'r2' if remote else 'local'}_{group}_responses")
        if cloud is not None and local:
            usage.add(f'r2_{group}_fallbacks')

    @asynccontextmanager
    async def operation_lifespan(app):
        # Acquire ownership before recovering interrupted jobs; a second API
        # instance must never reset jobs that an active worker still owns.
        nonlocal pix, speculative
        with ExitStack() as owner:
            if fulfill_enabled:
                owner.enter_context(worker_lease(storage))
            with storage_lock(storage):
                store = order_store()
                if pix_enabled:
                    pix = (LivePixService if pix_live else PixService)(store, pix_provider)
                    pix.needs_terms = True
                    pix.recover()
                if fulfill_enabled:
                    store.recover_interrupted()
                if fulfill_enabled:
                    with store.connection() as db:
                        has_spec = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='speculative'").fetchone()
                    if speculate_enabled or has_spec:
                        speculative = Speculative(store, enabled=speculate_enabled)
            stop = Event()
            worker_args = (storage, store, stop)
            if speculative is not None or cloud is not None:
                worker_args += (speculative, cloud)
            thread = Thread(target=worker, args=worker_args, daemon=True) if fulfill_enabled else None
            reconciliation = Thread(target=pix.loop, args=(storage, stop), daemon=True) if pix is not None else None
            warmer = Thread(target=warm_loop, args=(stop,), daemon=True) if warm_enabled else None
            cloud_thread = Thread(target=cloud_loop, args=(store, stop), daemon=True) if cloud is not None else None
            preview_thread = Thread(target=preview_uploads.run, args=(storage, stop), daemon=True) if preview_uploads is not None else None
            for task in (thread, reconciliation, warmer, cloud_thread, preview_thread):
                if task:
                    task.start()
            try:
                yield
            finally:
                stop.set()
                for task in (thread, reconciliation, warmer, cloud_thread, preview_thread):
                    if task:
                        task.join()

    @asynccontextmanager
    async def lifespan(app):
        async with media.telemetry(storage, service_state), operation_lifespan(app):
            yield

    show_docs = expose_docs and not public_mode
    app = FastAPI(title='Rejogada', version='0.3.0', description='Bind to loopback only; payment mode is set by server configuration.', lifespan=lifespan,
                  docs_url="/docs" if show_docs else None,
                  redoc_url="/redoc" if show_docs else None,
                  openapi_url="/openapi.json" if show_docs else None)

    class StorageMiddleware:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope['type'] != 'http' or not scope['path'].startswith('/api/'):
                await self.app(scope, receive, send)
                return
            # ASGI-level guard lasts through streaming FileResponse, not just endpoint return.
            with ExitStack() as stack:
                try:
                    stack.enter_context(storage_lock(storage))
                except StorageBusy:
                    response = JSONResponse({'detail': 'Maintenance in progress. Please retry.'}, status_code=503,
                                            headers={'Retry-After': '5'})
                    await response(scope, receive, send)
                    return
                await self.app(scope, receive, send)

    app.add_exception_handler(RequestValidationError, safe_validation_error)
    app.add_middleware(StorageMiddleware)
    app.add_middleware(PublicGuard, public_mode=public_mode, media=media, trust_cloudflare=trust_cloudflare)
    previews = storage / 'previews' / 'api'
    second_lane = SecondLane(int(os.environ.get('ARENA_PREVIEW_LANES', '2')), video_free)
    preview_turn = PreviewTurn(lanes=second_lane.lanes)
    # Recent blocks as soon as their file is closed; then, in idle periods, the rest of the
    # public window. Visitors and purchases stop this work halfway instead of waiting.
    warm_enabled = os.environ.get('ARENA_PREVIEW_WARM', '0') == '1'
    # Work in advance only: two neighbouring blocks from one reading of their file.
    # A visitor's request always encodes just the block asked for.
    pair_enabled = os.environ.get('ARENA_USE_SUBSTREAM') != '1'
    pair_times = PairTimes()
    stopped = set()  # blocks already stopped once: the next time they are finished
    # A weekend within 48 hours has 8,640 blocks and 2,160 filmstrips.
    preview_cache = PreviewCache(storage, previews, max_entries=16384 if warm_enabled else 4096)
    filmstrips = Filmstrips(storage, previews, preview_cache)
    # Initialize the store only once per app, even on concurrent first requests.
    # The store opens a separate SQLite connection for each operation.
    store_lock = Lock()
    cached_store: OrderStore | None = None

    def order_store() -> OrderStore:
        nonlocal cached_store
        with store_lock:
            if cached_store is None:
                cached_store = OrderStore(storage / 'database' / 'orders.sqlite3')
            return cached_store

    order_quota = OrderQuota()
    catalog_cache = CatalogCache(COURTS, ttl=catalog_cache_seconds)

    def catalog(court: str, *, listing=False):
        if court not in COURTS:
            raise HTTPException(404, 'Unknown court')
        try:
            if listing:
                return catalog_cache.get(court, lambda: load_catalog(storage / 'recordings', court))
            return load_catalog(storage / 'recordings', court)
        except (CatalogError, OSError):
            log.exception('Catalog unavailable')
            raise HTTPException(503, 'Recording catalog unavailable') from None

    def validate(court, segments, ranges, passes=None):
        try:
            ordered = sorted((utc(r.start), utc(r.end)) for r in ranges)
            earliest = cutoff()
            for index, (start, end) in enumerate(ordered):
                if (earliest is not None and start < earliest
                        and not edit_passes.allows(court, start.timestamp(), time.time(), passes)):
                    raise CatalogError("Gravações disponíveis para consulta por até 48 horas.")
                if end - start < timedelta(seconds=1):
                    raise CatalogError('Each range must be at least one second.')
                if index and start < ordered[index - 1][1]:
                    raise CatalogError('Selected ranges overlap.')
                select_range(segments, start, end)
            return ordered
        except (ValueError, OverflowError) as exc:
            raise HTTPException(422, str(exc)) from None

    def effective_mode(mode, ordered):
        # Keep the clock-hour product identical to the explicit full-hour button.
        if len(ordered) == 1:
            a, b = ordered[0]
            local = a.astimezone(ARENA_ZONE)
            if b - a == timedelta(hours=1) and not (local.minute or local.second or local.microsecond):
                return 'full_hour'
        return mode

    @app.get('/api/health')
    def health():
        return {'status': 'ok'}

    @app.get('/api/courts')
    def courts():
        return [{'id': court, 'name': f'Quadra {i:02d}'} for i, court in enumerate(COURTS, 1)]

    @app.get('/api/courts/{court}/recordings')
    def recordings(court: str, day: date | None = None, compact: bool = False):
        if day == date.max:
            raise HTTPException(422, "Invalid recording day")
        segments = catalog(court, listing=True)
        intervals = []
        earliest = cutoff()
        if earliest is not None:
            # List the oldest hour from a whole 30-second mark still valid for a
            # minute: every visitor shares the same blocks, and the first one can
            # still be opened. Requests keep the exact 48-hour limit.
            earliest = datetime.fromtimestamp(ceil((earliest.timestamp() + 60) / 30) * 30, UTC)
        # Preserve the legacy response by default. For the mobile timeline,
        # coalesce only exactly touching intervals, never bridge recording gaps.
        for segment in segments:
            start = segment.start.astimezone(ARENA_ZONE)
            end = segment.end.astimezone(ARENA_ZONE)
            if earliest is not None:
                start = max(start, earliest.astimezone(ARENA_ZONE))
                if start >= end:
                    continue
            if day is not None:
                begin = datetime.combine(day, datetime.min.time(), ARENA_ZONE)
                finish = begin + timedelta(days=1)
                start, end = max(start, begin), min(end, finish)
                if start >= end:
                    continue
            if compact and intervals and intervals[-1]['end'] == start.isoformat():
                intervals[-1]['end'] = end.isoformat()
            else:
                intervals.append({'start': start.isoformat(), 'end': end.isoformat()})
        return {'court': court, 'estimated_timestamps': True, 'segments': intervals}

    @app.post('/api/courts/{court}/quote')
    def quote(court: str, request: QuoteRequest, passes: str | None = Header(None, alias=EDIT_PASS, max_length=512)):
        return price(court, request, passes)

    def price(court, request, passes):
        ordered = validate(court, catalog(court), request.ranges, passes)
        elapsed = sum((end - start for start, end in ordered), timedelta())
        micros = elapsed // timedelta(microseconds=1)
        mode = effective_mode(request.mode, ordered)
        if mode == 'full_hour':
            start = ordered[0][0].astimezone(ARENA_ZONE)
            if len(ordered) != 1 or elapsed != timedelta(hours=1) or start.minute or start.second or start.microsecond:
                raise HTTPException(422, 'Full hour must be one complete clock-hour block.')
            cents = 5000
        else:
            if elapsed > timedelta(hours=1):
                raise HTTPException(422, 'Replay selections are limited to 60 minutes in this prototype.')
            cents = int((Decimal(micros) * 500 / 60_000_000).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        return {'mode': mode, 'duration_seconds': micros / 1_000_000, 'price_cents': cents, 'currency': 'BRL'}

    @app.post('/api/courts/{court}/orders', status_code=201)
    def create_order(court: str, request: OrderRequest, connection: Request, x_order_token: UUID4 = Header(),
                     passes: str | None = Header(None, alias=EDIT_PASS, max_length=512)):
        if court not in COURTS:
            raise HTTPException(404, 'Unknown court')
        if request.mode == 'full_hour' and request.delivery != 'combined':
            raise HTTPException(422, 'Full hour is delivered as one MP4.')
        try:
            ordered = sorted((utc(r.start), utc(r.end)) for r in request.ranges)
        except (ValueError, OverflowError) as exc:
            raise HTTPException(422, str(exc)) from None
        original = {'court': court, 'mode': request.mode, 'delivery': request.delivery,
                    'ranges': [{'start': a.isoformat(), 'end': b.isoformat()} for a, b in ordered]}
        # Omit the default profile to preserve existing idempotent checkout tokens.
        if request.quality == 'social':
            original['quality'] = 'social'
        mode = effective_mode(request.mode, ordered)
        selection = original | {'mode': mode, 'delivery': 'combined' if mode == 'full_hour' else request.delivery}
        try:
            store = order_store()
            # Preserve already-issued legacy replay orders and their original price.
            if original != selection:
                try:
                    existing = store.existing(x_order_token, original)
                except OrderConflict:
                    existing = None
                if existing is not None:
                    return existing
            existing = store.existing(x_order_token, selection)
            if existing is not None:
                return existing
            priced = price(court, request, passes)
            create = lambda: store.create(x_order_token, selection, priced)
            # Repeating a known token opens no new order, so it needs no free slot.
            order = create() if store.known(x_order_token) else order_quota.create(
                order_quota.origin(connection.scope, trust_cloudflare), store.unpaid, create)
            if order is None:
                raise OrderCapacity('Too many unpaid orders from this connection. Please retry later.')
            if enabled and speculate_enabled and speculative is not None:
                speculative.schedule(order)
            return order
        except OrderCapacity as exc:
            raise HTTPException(503, str(exc), headers={'Retry-After': '60'}) from None
        except OrderConflict as exc:
            raise HTTPException(409, str(exc)) from None

    def with_terms(order):
        """What was accepted in this purchase, for the customer to read and keep."""
        with order_store().connection() as db:
            accepted = legal_texts.acceptance(db, order['id'])
        return order | ({'acceptance': accepted} if accepted else {})

    def purchase(payment):
        """Runs inside the transaction that starts a payment: no acceptance, no charge."""
        accept = legal.binder(payment.accepted.model_dump() if payment and payment.accepted else None, real=pix_live)
        contact = recovery.binder(payment.email) if payment and payment.email else None

        def bind(db, identifier):
            accept(db, identifier)
            if contact is not None:
                contact(db, identifier)
        return bind

    @app.post('/api/orders/recover')
    def recover_order(x_order_token: UUID4 = Header()):
        order = order_store().recover(x_order_token)
        if order is None:
            raise HTTPException(404, 'Order not found')
        if pix is not None:
            order['pix'] = pix.public(order['id'])
        return with_terms(order)

    @app.get('/api/orders/{identifier}')
    def get_order(identifier: UUID, x_order_token: UUID4 = Header()):
        order = order_store().get(identifier, x_order_token)
        if order is None:
            raise HTTPException(404, 'Order not found')
        if pix is not None:
            order['pix'] = pix.public(str(identifier))
        return with_terms(order)

    @app.get('/api/checkout/config')
    def checkout_config():
        if pix_live:
            return {'test_payments': False, 'pix_production': True, 'pix_accept_new': pix_provider.accept_new and not legal.draft,
                    'pix_max_cents': pix_provider.max_cents, 'documents': legal.current()}
        return {'test_payments': enabled, 'documents': legal.current()} | ({'pix_sandbox': True, 'pix_fixture_cents': AMOUNT_CENTS} if pix_enabled else {})

    @app.post('/api/orders/{identifier}/pix')
    def start_pix(identifier: UUID, x_order_token: UUID4 = Header(), payment: PixRequest | None = None):
        if pix is None:
            raise HTTPException(404, 'Pix disabled')
        try:
            order = pix.start(identifier, x_order_token, payment.email if payment else None, purchase(payment))
        except legal_texts.TermsRequired as exc:
            raise HTTPException(428, str(exc)) from None
        except PixError as exc:
            raise HTTPException(409, str(exc)) from None
        if order is None:
            raise HTTPException(404, 'Order not found')
        intent = pix.public(str(identifier))
        if speculate_enabled and speculative is not None and intent and intent['state'] == 'pending' and (intent['qr_code'] or intent['qr_code_base64']):
            speculative.schedule(order)
        return with_terms(order) | {'pix': intent}

    @app.post('/api/pix/webhook')
    def pix_webhook(request: Request):
        if pix is None or not pix_webhook_secret:
            raise HTTPException(404, 'Webhook disabled')
        ids = request.query_params.getlist('data.id')
        signatures = request.headers.getlist('x-signature')
        request_ids = request.headers.getlist('x-request-id')
        if (len(ids) != 1 or len(signatures) != 1 or len(request_ids) != 1
                or not valid_signature(pix_webhook_secret, ids[0], request_ids[0], signatures[0], production=pix_live)):
            raise HTTPException(401, 'Invalid notification')
        if pix_live and request.query_params.getlist('type') != ['order']:
            raise HTTPException(401, 'Invalid notification type')
        pix.notification(ids[0])
        if pix_live:
            log.info('Authenticated Mercado Pago order notification received')
        return {'received': True}

    @app.post('/api/orders/{identifier}/simulate-payment')
    def simulate_payment(identifier: UUID, x_order_token: UUID4 = Header(), payment: PixRequest | None = None):
        if not enabled:
            raise HTTPException(404, 'Test payments disabled')
        try:
            order = order_store().mark_test_paid(identifier, x_order_token, purchase(payment))
        except legal_texts.TermsRequired as exc:
            raise HTTPException(428, str(exc)) from None
        except OrderCapacity as exc:
            raise HTTPException(503, str(exc), headers={'Retry-After': '60'}) from None
        if order is None:
            raise HTTPException(404, 'Order not found')
        return with_terms(order)

    @app.get('/api/orders/{identifier}/files')
    def order_files(identifier: UUID, x_order_token: UUID4 = Header()):
        order = order_store().get(identifier, x_order_token)
        if order is None:
            raise HTTPException(404, 'Order not found')
        return files_of(order)

    def files_of(order):
        """Signed links of an order whose owner was already checked."""
        identifier = UUID(order['id'])
        if order['status'] == 'expired':
            raise HTTPException(410, 'Prazo do pedido encerrado.' if not order['download_expires_at'] else 'Prazo de download encerrado.')
        if order['status'] != 'ready':
            raise HTTPException(409, 'Files not ready')
        if not order['download_expires_at']:
            raise HTTPException(503, 'Prazo de download indisponível.')
        deadline = int(datetime.fromisoformat(order['download_expires_at']).timestamp())
        files = []
        for name in filenames(order):
            path = storage / 'exports' / 'orders' / str(identifier) / name
            if not private_file(storage, path):
                raise HTTPException(404, 'Download unavailable')
            size = path.stat().st_size
            if size <= 0:
                raise HTTPException(404, 'Download unavailable')
            item = {'name': name, 'url': tickets.issue(identifier, name, deadline), 'size_bytes': size}
            if cloud is not None:
                item['local_url'] = item['url'] + '&local=1'
            files.append(item)
        return files

    @app.get('/api/site')
    def site():
        return {'recovery': recovery.mailer is not None, **links}

    def refused(exc):
        return HTTPException(exc.status, exc.detail, headers={'Retry-After': str(exc.retry_after)} if exc.retry_after else None)

    def recovering():
        if recovery.mailer is None:
            raise HTTPException(404, 'Recuperação por e-mail indisponível.')
        return recovery

    def recovered(session):
        contact = recovering().owner(session)
        if contact is None:
            raise HTTPException(401, 'Confirme seu e-mail novamente.')
        return recovery.orders(order_store(), contact)

    @app.post('/api/recovery/code', status_code=202)
    def recovery_code(request: CodeRequest, connection: Request):
        # The same answer with or without purchases: only the mailbox owner finds out.
        try:
            return recovering().request(order_store(), request.email, order_quota.origin(connection.scope, trust_cloudflare))
        except Refused as exc:
            raise refused(exc) from None

    @app.get('/api/recovery/code/{challenge}')
    def recovery_code_state(challenge: str = PathField(max_length=60)):
        return {'failed': recovering().failed(challenge)}

    @app.post('/api/recovery/verify')
    def recovery_verify(check: RecoveryCheck, connection: Request, response: Response):
        try:
            session, contact = recovering().verify(check.challenge, check.code)
        except Refused as exc:
            raise refused(exc) from None
        # Out of reach of scripts, only for these routes and never sent by another site.
        response.set_cookie(COOKIE, session, max_age=SESSION_SECONDS, path='/api/recovery', httponly=True, samesite='strict',
                            secure='https' in (connection.url.scheme, connection.headers.get('x-forwarded-proto')))
        return recovery.orders(order_store(), contact)

    @app.post('/api/support', status_code=201)
    def open_support(body: SupportRequest, connection: Request, x_order_token: UUID4 | None = Header(None)):
        order = None
        if body.order_id is not None:
            order = order_store().get(body.order_id, x_order_token) if x_order_token else None
            if order is None:
                raise HTTPException(404, 'Order not found')
        if not body.message.strip():
            raise HTTPException(422, 'Invalid request data')
        try:
            with order_store().connection() as db:
                return desk.open(db, str(body.key), body.kind, body.message, order and order['id'],
                                 client_identity(connection.scope, trust_cloudflare))
        except support.Refused as exc:
            raise HTTPException(429, str(exc), headers={'Retry-After': '600'}) from None

    @app.post('/api/support/status')
    def support_status(body: SupportCheck):
        # In the body, never in the address: whoever has the protocol reads the conversation.
        with order_store().connection() as db:
            found = support.find(db, body.protocol)
        if found is None:
            raise HTTPException(404, 'Protocol not found')
        return found

    def legal_page(kind, identifier=None, save=False):
        document = legal.documents[kind]
        if identifier is not None and identifier != document.id:
            with order_store().connection() as db:
                document = legal.find(db, kind, identifier)
            if document is None:
                raise HTTPException(404, 'Not found')
        headers = {'Cache-Control': 'no-store', 'Content-Security-Policy': legal_texts.CSP}
        if save:
            headers['Content-Disposition'] = f'attachment; filename="rejogada-{kind}-{document.id[:8]}.html"'
        return Response(document.page(saved=save), media_type='text/html; charset=utf-8', headers=headers)

    @app.get('/termos', include_in_schema=False)
    def terms(salvar: bool = False):
        return legal_page('termos', save=salvar)

    @app.get('/privacidade', include_in_schema=False)
    def privacy(salvar: bool = False):
        return legal_page('privacidade', save=salvar)

    @app.get('/termos/{identifier}', include_in_schema=False)
    def accepted_terms(identifier: str = PathField(pattern=r'^[0-9a-f]{24}$'), salvar: bool = False):
        return legal_page('termos', identifier, salvar)

    @app.get('/privacidade/{identifier}', include_in_schema=False)
    def accepted_privacy(identifier: str = PathField(pattern=r'^[0-9a-f]{24}$'), salvar: bool = False):
        return legal_page('privacidade', identifier, salvar)

    @app.get('/api/recovery/orders')
    def recovery_orders(session: str | None = Cookie(None, alias=COOKIE)):
        return recovered(session)

    @app.get('/api/recovery/orders/{identifier}/files')
    def recovery_files(identifier: UUID, session: str | None = Cookie(None, alias=COOKIE)):
        order = next((o for o in recovered(session) if o['id'] == str(identifier)), None)
        if order is None:
            raise HTTPException(404, 'Order not found')
        return files_of(order)

    @app.post('/api/recovery/close', status_code=204)
    def recovery_close(response: Response, session: str | None = Cookie(None, alias=COOKIE)):
        recovering().close(session)
        response.delete_cookie(COOKIE, path='/api/recovery', httponly=True, samesite='strict')

    @app.get('/api/downloads/{identifier}/{filename}')
    def download(identifier: UUID, filename: str, expires: int, signature: str, local: bool = False):
        if not tickets.valid(identifier, filename, expires, signature):
            raise HTTPException(404, 'Download unavailable')
        order = order_store().ready(identifier)
        if order is None or filename not in filenames(order):
            raise HTTPException(404, 'Download unavailable')
        path = storage / 'exports' / 'orders' / str(identifier) / filename
        if not private_file(storage, path):
            raise HTTPException(404, 'Download unavailable')
        if cloud is not None and not local:
            url = cloud.order_url(identifier, path, min(expires, datetime.fromisoformat(order['download_expires_at']).timestamp()))
            if url:
                served('download', True, local)
                return RedirectResponse(url, status_code=307, headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
        served('download', False, local)
        return FileResponse(path, media_type='video/mp4', filename=filename,
                            headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})

    def encode_preview(court, ranges, pieces, output):
        # The alternate stream is opt-in per calibrated court. Never use it to
        # authorize a range or to export a paid order.
        alternate = alternate_pieces(storage, court, *ranges[0])
        def encode(source_pieces):
            if len(source_pieces) > 1:
                generate_preview_pieces(source_pieces, output)
            else:
                piece = source_pieces[0]
                generate_preview(piece.segment.path, output, clip=ClipRange(piece.start, piece.end))
        if alternate is not None:
            try:
                encode(alternate)
                log.info('Secondary preview encoded: %s', court)
                return
            except VideoBusy:
                raise
            except (OSError, ValueError, RuntimeError):
                output.unlink(missing_ok=True)
                log.warning('Secondary preview unavailable; using original: %s', court)
        encode(pieces)

    def preview_room(background, evict=True):
        # Warming is optional: it may displace expired files and those older
        # than a day, never the recent ones.
        reserve = 512*1024**2 if background else 0
        if preview_capacity(previews, reserve_bytes=reserve):
            return True
        if not evict or not preview_cache.reclaim(preview_budget() - reserve, background=background):
            return False
        return preview_capacity(previews, reserve_bytes=reserve)

    def prepare_pair(court, segments, first, first_key, second, urgent):
        """Two blocks in advance; the caller holds the turn and has checked the first one.
        None when alone is better or possible only alone. Returns ((key, identifier), ...)."""
        try:
            pieces = [select_range(segments, *block) for block in (first, second)]
        except CatalogError:
            return None
        if any(not private_file(storage, piece.segment.path) for piece in pieces[1]):
            return None
        keys = first_key, preview_cache.key(court, pieces[1])
        if None in keys or preview_cache.lookup(keys[1], touch=False) is not None:
            return None
        preview_turn.also(keys[1])
        names, begun = (uuid4(), uuid4()), time.monotonic()
        outputs = [previews / f'{name}.mp4' for name in names]
        try:
            with give_way(lambda: urgent() or pair_times.stop(time.monotonic() - begun, *preview_turn.wanted(keys))):
                generate_preview_pair(pieces, outputs)
        except VideoBusy:
            raise
        except (VideoError, OSError, ValueError):
            log.warning('Preview pair unavailable; preparing one block: %s %s', court, first[0].isoformat())
            for output in outputs:
                output.unlink(missing_ok=True)
            return None
        pair_times.add(2, time.monotonic() - begun)
        preparation['pairs'] += 1
        return tuple(zip(keys, names, pieces))

    def prepare_preview(court, segments, ranges, *, background=False, abandoned=None, ready_only=False, evict=True, partner=None, ahead=False):
        if previews.is_symlink() or previews.parent.is_symlink():
            raise HTTPException(503, 'Preview storage unavailable')
        pieces = select_range(segments, *ranges[0])
        if any(not private_file(storage, piece.segment.path) for piece in pieces):
            raise HTTPException(404, 'Recording unavailable')
        key = preview_cache.key(court, pieces)
        # Already prepared media must not wait behind an unrelated warm encode.
        cached = preview_cache.lookup(key, touch=not background)
        if cached is not None:
            return cached, False
        # Who needs a block now goes before who is only filling the player's memory.
        delay = AHEAD_DELAY if ahead else 0
        if ready_only:
            preview_turn.keep(key, delay)
            raise HTTPException(503, BUSY_DETAIL, headers={'Retry-After': '5'})
        if background:
            acquired = preview_turn.try_acquire(key)
        else:
            # The ASGI guard still bounds admitted requests to ten. Only cache
            # misses wait in workers; warmed hits can complete independently.
            # Who closed the page leaves the queue instead of being encoded for.
            # Who asked for the block being prepared now is served as soon as it is ready.
            acquired = preview_turn.acquire(60, abandoned, key, delay)
            if acquired is None:
                cached = preview_cache.lookup(key)
                if cached is not None:
                    return cached, False
        if not acquired:
            raise HTTPException(429, 'Another preview is being generated.', headers={'Retry-After': '5'})
        # `evict` is off only for the older blocks: they stop for any purchase or visitor.
        older = background and not evict
        urgent = lambda: video_wanted() or older and exporting()
        output, prepared = None, []
        try:
            previews.mkdir(parents=True, exist_ok=True)
            cached = preview_cache.lookup(key)
            if cached is not None:
                prepared = [key]
                return cached, False
            try:
                require_recording_capacity(storage)
            except StorageUnavailable:
                raise HTTPException(503, "Recording storage reserve protected") from None
            if not preview_room(background, evict):
                raise HTTPException(503, 'Preview storage temporarily unavailable')
            if partner is not None and background and key is not None:
                both = prepare_pair(court, segments, ranges[0], key, partner, urgent)
                if both is not None:
                    if not preview_room(background, evict):
                        for _, name, _ in both:
                            (previews / f'{name}.mp4').unlink(missing_ok=True)
                        raise HTTPException(503, 'Preview storage temporarily unavailable')
                    for each, name, sources in both:
                        if preview_cache.key(court, sources) == each:
                            preview_cache.remember(each, name)
                            prepared.append(each)
                        else:
                            (previews / f'{name}.mp4').unlink(missing_ok=True)
                    if both[0][0] not in prepared:
                        raise HTTPException(503, 'Recording changed')
                    return both[0][1], True
            identifier, begun, together = uuid4(), time.monotonic(), preview_turn.together()
            comparable = not background and not exporting()  # a purchase would slow it down
            output = previews / f'{identifier}.mp4'
            block = court, ranges[0][0]
            if older or block not in stopped:
                # Of two visitor previews, the newest returns its slot to a purchase waiting
                # for one: that purchase used to wait for the end of a whole preview.
                needed = ((lambda: urgent() or preview_turn.wanted((key,))[1]) if background else
                          (lambda: exporting() and video_wanted() and preview_turn.spare(key)))
                try:
                    with give_way(needed):
                        encode_preview(court, ranges, pieces, output)
                except VideoBusy:
                    if len(stopped) >= 1024:
                        stopped.clear()
                    stopped.add(block)
                    if not background:
                        preview_turn.keep(key, -KEEP_SECONDS)  # first in the queue
                    raise
            else:
                encode_preview(court, ranges, pieces, output)
            seconds = time.monotonic() - begun
            pair_times.add(1, seconds)
            if comparable and not exporting() and together == preview_turn.together():
                second_lane.record(seconds, together)
            if not preview_room(background, evict):
                output.unlink(missing_ok=True)
                raise HTTPException(503, 'Preview storage temporarily unavailable')
            current_key = preview_cache.key(court, pieces)
            if key is not None and key == current_key:
                preview_cache.remember(key, identifier)
                prepared = [key]
            return identifier, True
        except Exception:
            if output is not None:
                output.unlink(missing_ok=True)
            raise
        finally:
            preview_turn.release(*(k for k in prepared if k is not None), held=key)

    def cloud_loop(store, stop):
        upload_loop(storage, store, cloud, stop)

    def partner_of(segments, block, blocks):
        if not pair_enabled:
            return None
        try:
            return pair_of(block, select_range(segments, *block)[0].start, blocks)
        except CatalogError:
            return None

    def backlog_step(backlog, stop):
        """A few encodes, each one only with nothing else to do. Never evicts a preview to
        make room and never sends anything to R2: a visitor who opens the block does."""
        limit, catalogs = time.monotonic() + BACKLOG_SECONDS, {}
        for court in COURTS:
            if backlog.due(court):
                with storage_lock(storage):
                    backlog.refresh(court, load_catalog(storage / 'recordings', court), datetime.now(UTC))
        while time.monotonic() < limit:  # then recent blocks get their turn again
            found = backlog.next()
            preparation['backlog_left'] = backlog.left()
            if found is None or stop.is_set() or not (preview_turn.quiet(QUIET_SECONDS) and video_idle() and calm()):
                return
            court, block = found
            with storage_lock(storage), background_video():
                try:
                    if court not in catalogs:
                        catalogs[court] = load_catalog(storage / 'recordings', court)
                    partner = partner_of(catalogs[court], block, backlog.missing[court])
                    _, generated = prepare_preview(court, catalogs[court], [block], background=True, evict=False, partner=partner)
                except (CatalogError, ValueError, RuntimeError, HTTPException) as exc:
                    if isinstance(exc, VideoBusy) or (isinstance(exc, HTTPException) and exc.status_code != 404):
                        raise
                    log.warning('Preview backlog skipped one block: %s %s', court, block[0].isoformat())
                    generated = False
                backlog.visit(court, block)
            if generated:
                preparation['backlog'] += 1
                preparation['backlog_left'] = backlog.left()

    def warm_loop(stop):
        log.info('Preview warming enabled')
        backlog = Backlog(COURTS, public_window, time.monotonic) if public_window is not None else None
        cursor = served_courts = 0
        while not stop.wait(1):
            if backlog is not None and served_courts >= len(COURTS):
                served_courts = 0
                try:
                    backlog_step(backlog, stop)
                except (StorageBusy, VideoBusy, HTTPException):
                    pass  # somebody needs the machine, or the disk budget is full
                except OSError:
                    log.exception('Optional preview backlog failed; main service continues')
                    stop.wait(5)
            served_courts += 1
            court = COURTS[cursor % len(COURTS)]
            cursor += 1
            try:
                with storage_lock(storage), background_video():
                    segments = load_catalog(storage / 'recordings', court)
                    now = datetime.now(UTC)
                    blocks = warm_ranges(segments, now)
                    for start, end in blocks:
                        if stop.is_set():
                            break
                        try:
                            identifier, generated = prepare_preview(court, segments, [(start, end)], background=True,
                                                                    partner=partner_of(segments, (start, end), blocks))
                            if cloud is not None:
                                preview_uploads.offer(identifier, previews/f"{identifier}.mp4", start)
                        except CatalogError:
                            continue
                        if generated:
                            served_courts = 0  # recent blocks first, on every court
                            preparation['recent'] += 1
                            preparation['last_delay_s'] = round((datetime.now(UTC) - end).total_seconds(), 1)
                            log.info('Warm preview ready: %s %s', court, start.isoformat())
                            break
            except (StorageBusy, VideoBusy, HTTPException):
                pass
            except (OSError, ValueError, RuntimeError):
                log.exception('Optional preview warming failed; main service continues')
                stop.wait(5)

    @app.post('/api/courts/{court}/preview')
    def preview(court: str, request: PreviewRequest, connection: Request,
                passes: str | None = Header(None, alias=EDIT_PASS, max_length=512)):
        segments = catalog(court)
        ranges = validate(court, segments, [request], passes)
        asked = time.time()
        if ranges[0][1] - ranges[0][0] > timedelta(seconds=60):
            raise HTTPException(422, 'Preview is limited to 60 seconds in this prototype.')
        try:
            abandoned = connection.scope.get(ABANDONED)
            prepare = partial(prepare_preview, court, segments, ranges, abandoned=abandoned,
                              ready_only=connection.scope.get(READY_ONLY, False), ahead=request.ahead)
            try:
                identifier, generated = prepare()
            except VideoPreempted:  # a purchase took its slot; the second time it is finished
                identifier, generated = prepare()
            usage.add('preview_misses' if generated else 'preview_hits')
            # What already left the public window never goes to R2 again. Nobody
            # downloads what an absent visitor asked for: the finished block stays
            # here, and whoever opens it next, or is waiting for it, sends it.
            gone = abandoned is not None and abandoned.is_set()
            if cloud is not None and not gone and ranges[0][0] >= cutoff():
                path = previews/f"{identifier}.mp4"
                if not cloud.publish_preview(identifier, path, ranges[0][0], demand=True):
                    preview_uploads.offer(identifier, path, ranges[0][0], demand=True)
            result = preview_result(identifier, ranges[0][0])
            if edit_passes is not None:
                result['edit_pass'] = edit_passes.issue(court, ranges[0][0].timestamp(), asked)
            if os.environ.get('ARENA_PREVIEW_DIAGNOSTICS') == '1':
                result['cache_hit'] = not generated
            return result
        except (ValueError, RuntimeError, OSError):
            log.exception('Preview generation failed')
            raise HTTPException(503, 'Could not generate preview') from None

    @app.get('/api/previews/{identifier}')
    def get_preview(identifier: UUID, expires: int | None = None, signature: str | None = None, local: bool = False):
        if public_window is not None and (expires is None or signature is None or not preview_tickets.valid(identifier, "preview", expires, signature)):
            raise HTTPException(404, "Preview not found")
        path = previews / f'{identifier}.mp4'
        if not private_file(storage, path) or path.stat().st_mtime <= time.time() - PREVIEW_TTL_SECONDS:
            raise HTTPException(404, 'Preview not found')
        preview_cache.touch(identifier)
        if cloud is not None and not local and expires is not None:
            url = cloud.preview_url(identifier, expires)
            if url:
                served('preview', True, local)
                return RedirectResponse(url, status_code=307, headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})
        served('preview', False, local)
        return FileResponse(path, media_type='video/mp4',
                            headers={'Cache-Control': 'no-store'})

    @app.get('/api/courts/{court}/filmstrip/{second}')
    def filmstrip(court: str, second: int = PathField(ge=0, le=MAX_SECOND, multiple_of=FILMSTRIP_SECONDS)):
        segments = catalog(court, listing=True)
        earliest = cutoff()
        if earliest is not None and second < earliest.timestamp():
            raise HTTPException(404, 'Recording unavailable')
        try:
            data = filmstrips.get(court, segments, second)
        except (ValueError, RuntimeError, OSError):
            log.exception('Filmstrip generation failed')
            raise HTTPException(503, 'Could not generate filmstrip') from None
        usage.add('local_preview_bytes', len(data))
        return Response(data, media_type='image/webp', headers={'Cache-Control': 'no-store'})

    return app


app = create_app(recording_window_hours=48)
