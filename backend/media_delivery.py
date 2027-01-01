"""Single-worker video pacing and aggregate origin telemetry."""
import asyncio
from collections import Counter
from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path
import tempfile
import time

from starlette.responses import JSONResponse

LOG = logging.getLogger(__name__)
METRICS_FILE = '.media-delivery.json'
CHUNK = 64 * 1024
# With every transfer taken, the next one normally ends in under a second (30 s of
# preview take 5 s). Waiting a little here replaces a refusal and a new try 5 s later.
SLOT_WAIT_SECONDS = 4


def positive_env(name, default):
    value = int(os.getenv(name, str(default)))
    if not 1 <= value <= 1000:
        raise ValueError(f'{name} must be between 1 and 1000 Mbps')
    return value


class Pacer:
    """Reserve transmission times; no accumulated credit during idle periods."""
    def __init__(self, mbps, clock=time.monotonic):
        self.rate = mbps * 1_000_000 / 8
        self.clock = clock
        self.next = 0.0

    def reserve(self, size):
        self.next = max(self.clock(), self.next) + size / self.rate
        return self.next


class FairSlots:
    """Transfer places shared by sessions, used only on the event loop.

    One session never holds more than `each` places, and a free place goes to who has
    fewest, then to who waits longest. A session is the visitor's cookie (or a purchased
    order), not an address: everybody on the arena's Wi-Fi may have the same address.
    """
    def __init__(self, places, each):
        self.places, self.each, self.held, self.waiting = places, each, Counter(), []

    def take(self, ticket):
        """`ticket` is [session]: the same object in every try, so that it keeps its turn."""
        if not any(t is ticket for t in self.waiting):
            self.waiting.append(ticket)
        allowed = [t for t in self.waiting if self.held[t[0]] < self.each]
        if self.held.total() >= self.places or not allowed or min(allowed, key=lambda t: self.held[t[0]]) is not ticket:
            return False
        self.leave(ticket)
        self.held[ticket[0]] += 1
        return True

    def leave(self, ticket):
        self.waiting = [t for t in self.waiting if t is not ticket]

    def release(self, ticket):
        self.held[ticket[0]] -= 1
        self.held += Counter()  # forget who holds nothing


class MediaDisconnected(Exception):
    pass


class MediaBusy(Exception):
    """Reject before starting a local media response."""


async def wait_until(deadline, disconnected):
    if disconnected.is_set():
        raise MediaDisconnected()
    delay = deadline - time.monotonic()
    if delay > 0:
        try:
            await asyncio.wait_for(disconnected.wait(), delay)
        except TimeoutError:
            return
        raise MediaDisconnected()


class MediaDelivery:
    def __init__(self, usage=None, idle_mbps=None):
        self.usage = usage
        self.rates = {'preview': positive_env('ARENA_MEDIA_PREVIEW_MBPS', 24),
                      'download': positive_env('ARENA_MEDIA_DOWNLOAD_MBPS', 50)}
        self.per_stream = {'preview': positive_env('ARENA_MEDIA_PREVIEW_STREAM_MBPS', 3),
                           'download': positive_env('ARENA_MEDIA_DOWNLOAD_STREAM_MBPS', 10)}
        self.pacers = {k: Pacer(v) for k, v in self.rates.items()}
        # Optional ceiling for previews and downloads together (docs/banda-e-upload.md).
        # Unset, only the two limits above apply.
        total = os.getenv('ARENA_MEDIA_TOTAL_MBPS')
        self.total = Pacer(positive_env('ARENA_MEDIA_TOTAL_MBPS', 0)) if total else None
        # With ARENA_MEDIA_BORROW_R2=1, what the R2 uploads are not using at this moment is
        # added to that ceiling, and returned as soon as an upload begins. The sum of both,
        # and so the reserve for payments and pages, stays the same.
        self.total_mbps = positive_env('ARENA_MEDIA_TOTAL_MBPS', 0) if total else None
        self.idle_mbps = idle_mbps if total and os.getenv('ARENA_MEDIA_BORROW_R2') == '1' else None
        self.bytes = dict.fromkeys(self.rates, 0)
        self.active = dict.fromkeys(self.rates, 0)
        self.completed = dict.fromkeys(self.rates, 0)
        self.interrupted = dict.fromkeys(self.rates, 0)
        self.started = time.time()

    async def serve(self, app, scope, receive, send, kind, *, slots=None, session=None):
        # Force ASGI body messages rather than a server-specific file-send shortcut.
        scope = dict(scope, extensions={k:v for k,v in scope.get('extensions', {}).items()
                                       if k != 'http.response.pathsend'})
        stream, ticket = Pacer(self.per_stream[kind]), [session]
        disconnected = asyncio.Event()
        monitor = None
        streaming = finished = admitted = False

        async def watch():
            while True:
                if (await receive())['type'] == 'http.disconnect':
                    disconnected.set()
                    return
                await asyncio.sleep(0.01)

        async def paced_send(message):
            nonlocal streaming, finished, monitor, admitted
            if message['type'] == 'http.response.start':
                headers = dict(message.get('headers', []))
                streaming = (scope['method'] == 'GET' and message['status'] in (200, 206)
                             and (headers.get(b'content-type', b'').startswith(b'video/')
                                  or (kind == 'preview' and headers.get(b'content-type') == b'image/jpeg')))
                if streaming:
                    streaming = False  # not before the transfer is admitted
                    monitor = asyncio.create_task(watch())
                    limit = time.monotonic() + SLOT_WAIT_SECONDS
                    while slots is not None and not slots.take(ticket):
                        if time.monotonic() >= limit:
                            raise MediaBusy()
                        await wait_until(time.monotonic() + .05, disconnected)
                    admitted, streaming = slots is not None, True
                    self.active[kind] += 1
                await send(message)
                return
            if not streaming or message['type'] != 'http.response.body':
                await send(message)
                return
            data = message.get('body', b'')
            for offset in range(0, len(data), CHUNK):
                part = data[offset:offset + CHUNK]
                if disconnected.is_set():
                    raise MediaDisconnected()
                # Every limit counts from the same moment. Waiting for one after the other
                # would add them up: 10 Mbps for a purchase were 6 in practice.
                ready = max(stream.reserve(len(part)), self.pacers[kind].reserve(len(part)))
                if self.total is not None:
                    if self.idle_mbps is not None:
                        self.total.rate = (self.total_mbps + self.idle_mbps()) * 1_000_000 / 8
                    ready = max(ready, self.total.reserve(len(part)))
                await wait_until(ready, disconnected)
                await send({'type': 'http.response.body', 'body': part, 'more_body': True})
                self.bytes[kind] += len(part)
                if self.usage is not None:
                    self.usage.add(f'local_{kind}_bytes', len(part))
            if not message.get('more_body', False):
                if disconnected.is_set():
                    raise MediaDisconnected()
                await send({'type': 'http.response.body', 'body': b'', 'more_body': False})
                finished = True

        try:
            await app(scope, receive, paced_send)
        except MediaDisconnected:
            return
        except MediaBusy:
            await JSONResponse({'detail': 'Local media busy. Please retry.'}, status_code=503,
                               headers={'Retry-After': '5'})(scope, receive, send)
        finally:
            if admitted:
                slots.release(ticket)
            elif slots is not None:
                slots.leave(ticket)
            if streaming:
                self.active[kind] -= 1
                (self.completed if finished else self.interrupted)[kind] += 1
            if monitor is not None:
                monitor.cancel()
                await asyncio.gather(monitor, return_exceptions=True)

    def sample(self, previous, elapsed):
        return {'updated_at': time.time(), 'started_at': self.started,
                'groups': {k: {'bytes': self.bytes[k], 'active': self.active[k],
                               'completed': self.completed[k], 'interrupted': self.interrupted[k],
                               'limit_mbps': self.rates[k], 'stream_mbps': self.per_stream[k],
                               'mbps': round((self.bytes[k]-previous[k])*8/max(elapsed, .001)/1e6, 3)}
                           for k in self.rates}}

    @asynccontextmanager
    async def telemetry(self, storage, extra=None):
        """`extra` adds in-memory service state to the same periodic write."""
        def save(payload):
            if extra is not None:
                payload = payload | extra()
            write_metrics(storage, payload)
            if self.usage is not None:
                self.usage.flush()

        async def publish():
            previous = self.bytes.copy()
            last = time.monotonic()
            while True:
                now = time.monotonic()
                payload = self.sample(previous, now-last)
                previous, last = self.bytes.copy(), now
                try:
                    await asyncio.to_thread(save, payload)
                except Exception:  # monitoring never stops the media service
                    LOG.warning('Media telemetry unavailable')
                await asyncio.sleep(5)
        task = asyncio.create_task(publish())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if self.usage is not None:
                try:
                    await asyncio.to_thread(self.usage.flush, force=True)
                except OSError:
                    LOG.warning('Usage counters unavailable')


def write_metrics(storage: Path, payload):
    storage.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.media-delivery-', suffix='.tmp', dir=storage)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle)
        os.replace(name, storage / METRICS_FILE)
    finally:
        Path(name).unlink(missing_ok=True)


def last_contact(storage: Path) -> float | None:
    """When the API last reported, however long ago."""
    try:
        path = storage / METRICS_FILE
        return None if path.is_symlink() else float(json.loads(path.read_text(encoding='utf-8'))['updated_at'])
    except (OSError, ValueError, TypeError, KeyError):
        return None


def read_metrics(storage: Path, now=None):
    try:
        path = storage / METRICS_FILE
        if path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        if not 0 <= (time.time() if now is None else now) - data['updated_at'] <= 20:
            return None
        return data
    except (OSError, ValueError, TypeError, KeyError):
        return None
