"""The API of the version under test, plus measurement lines in its log. Not imported:
comparativo.py runs this text with `python -c`, inside the exported version, so only that
version provides the product code. Nothing of the product is edited; what is observed:

  Encode metric: each encode, without the queue, and the encoder really used;
  Http metric:   each preview request, video transfer and refusal, seen from outside the app;
  Band metric:   video bytes accepted by the connections in each second, and what is open.

Only for tests: BENCH_PREPARED leaves the seeded hour ready ("tudo") or every other minute
of it ("metade") before the API starts. Every synthetic minute is the same file, so each
half is encoded once and shared. BENCH_R2 replaces R2 by a stand-in without network.
"""
import contextvars, json, logging, os, sys, socket, threading, time, uvicorn
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
logging.basicConfig(level=logging.INFO)
from video_worker import encoding

storage = Path(sys.argv[2]).resolve()
request = contextvars.ContextVar('request', default=None)
encode, record, mark = encoding._with_encoder, encoding._record, threading.local()


def timed(operation, errors):
    begun, mark.result = time.monotonic(), None
    try:
        return encode(operation, errors)
    finally:
        spent, asked = time.monotonic() - begun, request.get()
        if asked is not None:  # the thread of a request shares this dictionary
            asked['codificando_s'] += spent
        logging.info('Encode metric: %s', json.dumps({'s': round(spent, 3), 'resultado': mark.result,
            'tipo': 'exportacao' if operation.__qualname__.startswith('export') else 'previa', 'antecipado': encoding._background.get()}))


def noted(result):
    mark.result = result
    record(result)


encoding._with_encoder, encoding._record = timed, noted


class Watched:
    """Outside the whole application, so refusals of its guard are seen too."""

    def __init__(self, app):
        self.app, self.lock = app, threading.Lock()
        self.open, self.sent = {'previa': 0, 'transferencia': 0}, {'previa': 0, 'compra': 0}
        threading.Thread(target=self.report, daemon=True).start()

    def report(self):
        while True:
            time.sleep(1)
            with self.lock:
                sent, self.sent = self.sent, dict.fromkeys(self.sent, 0)
                opened = dict(self.open)
            logging.info('Band metric: %s', json.dumps({'t': round(time.time(), 2), **sent, 'abertos': opened}))

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope['path'].startswith('/api/'):
            return await self.app(scope, receive, send)
        path = scope['path']
        kind = ('pedido' if path.endswith('/preview') else 'previa' if path.startswith('/api/previews/') else 'compra' if path.startswith('/api/downloads/')
                else 'miniatura' if '/filmstrip/' in path else 'pagamento' if '/orders' in path else 'outro')
        lane = 'previa' if kind == 'pedido' else 'transferencia' if kind in ('previa', 'compra') else None
        found = {'tipo': kind, 'status': 0, 'codificando_s': 0.0, 'primeiro_s': None, 'bytes': 0}
        begun, token = time.monotonic(), request.set(found)

        async def watched(message):
            if message['type'] == 'http.response.start':
                found['status'] = message['status']
            size = len(message.get('body', b''))
            await send(message)
            if size:
                if found['primeiro_s'] is None:
                    found['primeiro_s'] = round(time.monotonic() - begun, 3)
                found['bytes'] += size
                if kind in self.sent and found['status'] in (200, 206):
                    with self.lock:
                        self.sent[kind] += size
        if lane:
            with self.lock:
                self.open[lane] += 1
        try:
            await self.app(scope, receive, watched)
        finally:
            request.reset(token)
            if lane:
                with self.lock:
                    self.open[lane] -= 1
            if lane or found['status'] >= 400:
                client = next((v.decode() for k, v in scope['headers'] if k == b'cf-connecting-ip'), None)
                logging.info('Http metric: %s', json.dumps({**found, 'codificando_s': round(found['codificando_s'], 3), 's': round(time.monotonic() - begun, 3), 'cliente': client}))


def prepare(share):
    from backend.preview_cache import PreviewCache
    from recorder.catalog import load_catalog, select_range
    from video_worker import ClipRange, generate_preview
    seeded, previews = datetime.fromisoformat(os.environ['BENCH_SEED']), storage / 'previews' / 'api'
    previews.mkdir(parents=True, exist_ok=True)
    cache, model, count = PreviewCache(storage, previews, max_entries=16384), {}, 0
    for court in ('court01', 'court02', 'court03', 'court04'):
        segments = load_catalog(storage / 'recordings', court)
        for block in range(120):
            if share == 'metade' and block // 2 % 2:
                continue
            start, name = seeded + timedelta(seconds=30 * block), uuid4()
            pieces = select_range(segments, start, start + timedelta(seconds=30))
            if block % 2 not in model:
                model[block % 2] = previews / f'{name}.mp4'
                generate_preview(pieces[0].segment.path, model[block % 2], clip=ClipRange(pieces[0].start, pieces[0].end))
            else:
                os.link(model[block % 2], previews / f'{name}.mp4')
            cache.remember(cache.key(court, pieces), name)
            count += 1
    logging.info('Bench prepared %d blocks', count)


def stand_in(mode):
    """An R2 that never leaves this machine. "conta" accepts and counts uploads; "ocupado"
    refuses them, and a file named r2-ocupado makes both upload lanes look busy."""
    import backend.main
    from backend.r2_cache import PREFIX, Config, R2Cache

    class Client:
        def get_paginator(self, _):
            return self

        def paginate(self, **_):
            return [{}]

        def upload_file(self, path, bucket, key, **_):
            if mode != 'conta':
                raise OSError('stand-in')
            logging.info('R2 stand-in upload: %s', key.split('/')[1])

        def generate_presigned_url(self, *_, **__):
            return None

        def __getattr__(self, _):
            return lambda **__: {}
    cache = R2Cache(storage, Config('a' * 32, 'rejogada-homologacao'), Client())

    def busy():
        while True:
            for group in ('previews', 'orders'):
                key = f'{PREFIX}{group}/bench'
                if (storage / 'r2-ocupado').exists():
                    cache.inflight[key] = 1
                else:
                    cache.inflight.pop(key, None)
            time.sleep(.05)
    threading.Thread(target=busy, daemon=True).start()
    backend.main.make_cache = lambda _: cache


if os.environ.get('BENCH_PREPARED'):
    prepare(os.environ['BENCH_PREPARED'])
if os.environ.get('BENCH_R2'):
    stand_in(os.environ['BENCH_R2'])
from backend.pilot_server import create_pilot_app
app = Watched(create_pilot_app(Path(sys.argv[1]), Path(sys.argv[2]), test_payments=True))
sock = socket.socket(fileno=int(sys.argv[3]))
uvicorn.Server(uvicorn.Config(app, proxy_headers=False, access_log=False)).run(sockets=[sock])
