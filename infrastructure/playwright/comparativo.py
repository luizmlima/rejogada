#!/usr/bin/env python3
"""Reproducible comparison of site versions under the same synthetic load.

Each version is exported from Git into a temporary folder, built there and served
by its own API with an empty database. Browsers (Playwright) repeat the same cuts
in every version. Never connects to the running arena, never stops a service and
never uses production credentials. See docs/benchmarks/editor-alcas/README.md.
"""
import argparse
import asyncio
from collections import Counter, defaultdict
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from playwright.async_api import Error as PlaywrightError, async_playwright, expect
from recorder import benchmark as base_bench
from recorder.benchmark_cloud import exclusive_bucket, test_environment
from recorder.health import COURTS, read_health
from recorder.host import cpu_temperature_c, host_stats
from recorder.intel_gpu import GpuSampler

ARENA_ZONE = ZoneInfo('America/Fortaleza')

PLAY = 'Reproduzir'
R2_PORT = 8765  # the only origin allowed by the CORS rule of the test bucket
# The API of each version, plus lines in its log. No version is edited.
SERVER = (Path(__file__).parent / 'servidor_medido.py').read_text()
# Runs in the page before the site. It only observes what a person would see.
PROBE = """
window.bench = {gaps: [], frames: 0, long: 0, drag: false, playing: false, stalls: 0, stalled: 0, lag: []};
(() => {
  let last = 0;
  const loop = now => {if (bench.drag && last) bench.gaps.push(now - last);
    // Playback that stops without the visitor asking: the next picture is missing.
    const v = bench.playing && document.querySelector('.replayPlayer video');
    const missing = Boolean(v && last && !v.paused && !v.ended && !v.seeking && v.readyState < 3);
    if (missing) {bench.stalled += now - last; if (!bench.missing) bench.stalls++;}
    bench.missing = missing;
    last = now; requestAnimationFrame(loop);};
  // How late the machine of the browser runs a timer: a slow one would spoil the times.
  let due = performance.now() + 250;
  setInterval(() => {const now = performance.now(); bench.lag.push(Math.max(0, now - due)); due = now + 250;}, 250);
  requestAnimationFrame(loop);
  try {new PerformanceObserver(l => {if (bench.drag) bench.long += l.getEntries().length;}).observe({entryTypes: ['longtask']});} catch {}
  const video = () => document.querySelector('.replayPlayer video');
  bench.count = () => {const v = video(); if (!v || v.bench || !v.requestVideoFrameCallback) return; v.bench = true;
    const next = () => {if (bench.drag) bench.frames++; v.requestVideoFrameCallback(next);}; v.requestVideoFrameCallback(next);};
  const value = which => Number(document.querySelector('.editorHandle-' + which)?.getAttribute('aria-valuenow'));
  // From now until the picture of the handle's moment is on screen.
  bench.watch = (which, limit) => {
    bench.result = new Promise(done => {
      const begun = performance.now();
      const look = () => {
        const v = video(), at = value(which) - (which === 'end' ? 1 / 60 : 0), elapsed = performance.now() - begun;
        const exact = v.readyState >= 2 && !v.seeking && Math.abs(v.currentTime - at) < .12;
        if (exact || elapsed > limit) done(exact ? elapsed : null); else requestAnimationFrame(look);
      };
      requestAnimationFrame(look);
    });
  };
  bench.play = limit => {const v = video(), begun = performance.now(), from = v.currentTime;
    bench.result = new Promise(done => {const look = () => {
      const v = video(), elapsed = performance.now() - begun;
      if (!v.paused && !v.seeking && v.readyState >= 3 && Math.abs(v.currentTime - from) > .001) done(elapsed);
      else if (elapsed > limit) done(null); else requestAnimationFrame(look);};
      requestAnimationFrame(look);});};
})();
"""
# Why a handle did not show its moment: is the block missing, or the player late?
HANDLE_STATE = """which => {const v = document.querySelector('.replayPlayer video');
  const at = Number(document.querySelector('.editorHandle-' + which)?.getAttribute('aria-valuenow')) - (which === 'end' ? 1 / 60 : 0);
  const parts = Array.from({length: v.buffered.length}, (_, i) => [v.buffered.start(i), v.buffered.end(i)]);
  return {alvo: Math.round(at), em: Math.round(v.currentTime * 10) / 10, buscando: v.seeking, pronto: v.readyState, carregado: parts.some(([a, b]) => a <= at + .04 && b > at)};}"""


# --- versions -------------------------------------------------------------

# Settings a version may carry, so that the same code is measured with and without each one.
EXPERIMENTS = {'ARENA_PREVIEW_PAIR', 'ARENA_PREVIEW_PRIORITY', 'ARENA_PREVIEW_LANES', 'ARENA_PREVIEW_BACKLOG',
               'ARENA_MEDIA_TOTAL_MBPS', 'ARENA_MEDIA_PREVIEW_MBPS', 'ARENA_MEDIA_DOWNLOAD_MBPS', 'ARENA_MEDIA_BORROW_R2'}


def export(label, revision, settings, work):
    """A clean copy of the revision, built with the installed packages."""
    tree = work / label
    tree.mkdir()
    if revision == '.':
        names = subprocess.run(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], cwd=ROOT, capture_output=True, check=True).stdout.split(b'\0')
        for name in filter(None, names):
            source = ROOT / os.fsdecode(name)
            if source.is_file():
                target = tree / os.fsdecode(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        identity = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip() + ' + alterações locais'
    else:
        identity = subprocess.run(['git', 'rev-parse', '--verify', revision + '^{commit}'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        archive = subprocess.Popen(['git', 'archive', identity], cwd=ROOT, stdout=subprocess.PIPE)
        subprocess.run(['tar', '-x', '-C', str(tree)], stdin=archive.stdout, check=True)
        if archive.wait():
            raise RuntimeError('git archive falhou')
    environment = {k: v for k, v in os.environ.items() if not k.startswith(('ARENA_', 'MERCADO', 'MP_', 'VITE_'))}
    for name, value in settings.items():
        if name in EXPERIMENTS:
            continue  # for the API, not for the build
        if name.startswith('VITE_'):
            environment[name] = value
        else:  # a constant of scrub.mjs, to evaluate other rates
            path = tree / 'frontend' / 'src' / 'scrub.mjs'
            text, changed = re.subn(rf'(export const {re.escape(name)}=)[\d.]+', rf'\g<1>{float(value):g}', path.read_text())
            if changed != 1:
                raise SystemExit(f'Constante desconhecida nesta versão: {name}')
            path.write_text(text)
    modules = ROOT / 'frontend' / 'node_modules'
    if not modules.is_dir():
        raise SystemExit('Execute antes: (cd frontend && npm ci)')
    (tree / 'frontend' / 'node_modules').symlink_to(modules)
    subprocess.run(['npx', '--no-install', 'vite', 'build', '--logLevel', 'error'], cwd=tree / 'frontend', env=environment, check=True)
    script = ''.join(p.read_text() for p in (tree / 'frontend' / 'dist' / 'assets').glob('*.js'))
    return {'label': label, 'tree': tree, 'commit': identity, 'settings': settings, 'pictures': '/filmstrip/' in script}


# --- isolated media and services -------------------------------------------

def seed(storage, segment):
    """One past hour per court. Hard links: the same minute, a few MB on disk."""
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    for court in COURTS:
        session = storage / 'recordings' / court / start.date().isoformat() / f'{start:%Y%m%dT%H%M%S.%fZ}-12345678'
        session.mkdir(parents=True)
        for i in range(60):
            os.link(segment, session / f'{i:06d}.ts')
        (session / 'segments.csv').write_text(''.join(f'{i:06d}.ts,{i * 60},{(i + 1) * 60}\n' for i in range(60)))
    return start


def source_media(work, args):
    clip, minute = work / 'source.mp4', work / 'minute.ts'
    subprocess.run(base_bench.source_command(clip, args.bitrate_mbps, args.size, 30), check=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-stream_loop', '4', '-i', str(clip), '-t', '60', '-c', 'copy', '-f', 'mpegts', str(minute)], check=True)
    return clip, minute


def environment(args, prefix):
    class Profile:  # the same profile as recorder/benchmark.py --optimized
        encoder, optimized, dual_stream, r2_test, payment_delay = args.encoder, True, False, args.r2_test, 20
    env = base_bench.benchmark_environment(Profile, prefix)
    env['ARENA_TRUST_CLOUDFLARE'] = '1'  # each synthetic visitor has its own address
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if args.fast_delivery_mbps:  # stands in for R2, which is not paced by the origin
        env['ARENA_MEDIA_PREVIEW_STREAM_MBPS'] = str(args.fast_delivery_mbps)
        env['ARENA_MEDIA_PREVIEW_MBPS'] = str(args.fast_delivery_mbps * 16)
    return env


@contextmanager
def services(version, storage, clip, args, log, extra=None):
    prefix = 'rtsp://127.0.0.1:8554/bench-' + uuid4().hex[:10]
    env = environment(args, prefix) | {k: v for k, v in version['settings'].items() if k in EXPERIMENTS} | (extra or {})
    children, publishers = [], []
    sock = base_bench.reserve_api_socket(R2_PORT if args.r2_test else 0)
    port = sock.getsockname()[1]
    recorder = None
    # -P: only the version under test may provide the backend.
    with (log / 'api.log').open('ab') as api_log, (log / 'gravador.log').open('ab') as recorder_log:
        try:
            if args.recording:
                plain = {k: v for k, v in env.items() if not k.startswith('ARENA_R2_')}
                for court in COURTS:
                    publishers.append(subprocess.Popen(base_bench.publisher_command(clip, f'{prefix}/{court}'), stdout=recorder_log, stderr=recorder_log, start_new_session=True))
                time.sleep(3)
                if any(p.poll() is not None for p in publishers):
                    raise RuntimeError('MediaMTX indisponível em 127.0.0.1:8554.')
                recorder = subprocess.Popen([sys.executable, '-m', 'recorder.continuous', '--root', str(storage / 'recordings'), '--segment-seconds', '60', '--rtsp-base', prefix],
                                            cwd=version['tree'], env=plain | {'PYTHONPATH': str(version['tree'])}, stdout=recorder_log, stderr=recorder_log, start_new_session=True)
                children.append(recorder)
            api = subprocess.Popen([sys.executable, '-c', SERVER, str(version['tree'] / 'frontend' / 'dist'), str(storage), str(sock.fileno())],
                                   cwd=version['tree'], env=env | {'PYTHONPATH': str(version['tree'])}, stdout=api_log, stderr=api_log, start_new_session=True, pass_fds=(sock.fileno(),))
            children.append(api)
            sock.close()
            url = f'http://127.0.0.1:{port}'
            for _ in range(600):  # two minutes: preparing blocks comes before the first answer
                if api.poll() is not None:
                    raise RuntimeError(f'A API de {version["label"]} não iniciou; veja {log / "api.log"}')
                try:
                    base_bench.api(url, '/api/health', timeout=2)
                    break
                except OSError:
                    time.sleep(.2)
            # The measurement starts with the four cameras recording, not while they connect.
            # A camera is "recording" only after closing its first file, one minute in.
            begun = time.monotonic()
            while recorder is not None and (missing := [c for c, v in camera_states(storage).items() if v != 'recording']):
                if recorder.poll() is not None or time.monotonic() - begun > 120:
                    raise RuntimeError(f'Câmeras sintéticas sem gravar após {time.monotonic() - begun:.0f} s: {", ".join(missing)}; veja {log / "gravador.log"}')
                time.sleep(.5)
            yield {'url': url, 'api': api, 'recorder': recorder, 'started': time.monotonic(), 'espera_cameras_s': round(time.monotonic() - begun, 1)}
        finally:
            sock.close()
            for child in reversed(children):
                base_bench.stop_process(child, group=child is not recorder)
            for child in publishers:
                base_bench.stop_process(child, group=True)


# --- automatic host metrics --------------------------------------------------

def disk_sectors():
    read = written = 0
    for line in Path('/proc/diskstats').read_text().splitlines():
        fields = line.split()
        if (Path('/sys/block') / fields[2]).exists() and not fields[2].startswith(('loop', 'ram', 'zram')):
            read += int(fields[5])
            written += int(fields[9])
    return read * 512, written * 512


def camera_states(storage):
    """State of each court. The heartbeat may be replaced between taking the time and
    reading it, and then looks like it came from the future: read again before
    calling every camera offline. A recorder that really stopped fails both."""
    states = read_health(storage, datetime.now(UTC))
    return states if set(states.values()) != {'offline'} else read_health(storage, datetime.now(UTC) + timedelta(seconds=.5))


def cpu_mhz():
    values = [int(p.read_text()) / 1000 for p in Path('/sys/devices/system/cpu').glob('cpu[0-9]*/cpufreq/scaling_cur_freq')]
    return sum(values) / len(values) if values else None


def throttled_ms():
    """Time the whole processor spent slowed down by heat, or None. Every core repeats it."""
    values = [int(p.read_text()) for p in Path('/sys/devices/system/cpu').glob('cpu[0-9]*/thermal_throttle/package_throttle_total_time_ms')]
    return max(values) if values else None


def ffmpeg_count(snapshot, roots):
    family = set(roots) & snapshot.keys()
    while new := {pid for pid, (parent, _) in snapshot.items() if parent in family} - family:
        family |= new
    count = 0
    for pid in family:
        try:
            count += Path(f'/proc/{pid}/comm').read_text().strip() == 'ffmpeg'
        except OSError:
            continue
    return count


def throttle_count():
    """Times the processor slowed down because of heat, or None if not exposed."""
    counts = [int(p.read_text()) for p in Path('/sys/devices/system/cpu').glob('cpu[0-9]*/thermal_throttle/*_throttle_count')]
    return sum(counts) if counts else None


def resident_mib(pid):
    try:
        return next(int(line.split()[1]) / 1024 for line in Path(f'/proc/{pid}/status').read_text().splitlines() if line.startswith('VmRSS:'))
    except (OSError, StopIteration):
        return None


def browsers_here():
    """Browser processes on this machine: zero when the pages run on another one."""
    count = 0
    for path in Path('/proc').glob('[0-9]*/comm'):
        try:
            count += path.read_text().strip().startswith(('chrome', 'chromium', 'headless_shell'))
        except OSError:
            continue
    return count


class Sampler(threading.Thread):
    """Reads /proc and /sys only: no privileges and no extra process."""

    def __init__(self, service, storage):
        super().__init__(daemon=True)
        self.service, self.storage = service, storage
        self.stop, self.rows, self.gpu, self.hot, self.cameras = threading.Event(), [], GpuSampler(), False, Counter()

    def run(self):
        # 'teste' is this process with everything it started, services included.
        groups = {'api': [self.service['api'].pid], 'teste': [os.getpid()]}
        if self.service['recorder']:
            groups['gravador'] = [self.service['recorder'].pid]
        before = None
        while True:
            now, host, snap = time.monotonic(), host_stats(), base_bench.process_snapshot()
            state = {'t': now, 'host': host, 'ticks': {k: base_bench.tree_ticks(snap, v) for k, v in groups.items()}, 'disk': disk_sectors(), 'gpu': self.gpu.read(snap, groups['api'])}
            if before:
                span, total = now - before['t'], host[0] - before['host'][0]
                row = {'cpu_pct': 100 * (1 - (host[1] - before['host'][1]) / total) if total else 0,
                       'ram_mib': (host[2] - host[3]) / 1024, 'temperatura_c': cpu_temperature_c(), 'cpu_mhz': cpu_mhz(),
                       **{f'ffmpeg_{k}': ffmpeg_count(snap, v) for k, v in groups.items()},
                       'disco_leitura_mib_s': (state['disk'][0] - before['disk'][0]) / span / 2**20,
                       'disco_escrita_mib_s': (state['disk'][1] - before['disk'][1]) / span / 2**20,
                       **{f'{k}_cpu_pct_um_nucleo': 100 * max(0, state['ticks'][k] - before['ticks'][k]) / base_bench.HZ / span for k in groups},
                       'api_memoria_mib': resident_mib(self.service['api'].pid), 'navegadores_no_servidor': browsers_here(),
                       **GpuSampler.rates(before['gpu'], state['gpu'], span)}
                if self.service['recorder']:
                    states = camera_states(self.storage).values()
                    self.cameras.update(states)
                    row['cameras_gravando'] = sum(v == 'recording' for v in states)
                self.rows.append(row)
                if (row['temperatura_c'] or 0) >= 95:
                    self.hot = True
            before = state
            if self.stop.wait(1):
                return

    def summary(self):
        result = {}
        for key in dict.fromkeys(k for row in self.rows for k in row):
            values = [row[key] for row in self.rows if row.get(key) is not None]
            result[key] = {'media': round(sum(values) / len(values), 2), 'p95': round(sorted(values)[int(.95 * (len(values) - 1))], 2), 'max': round(max(values), 2), 'min': round(min(values), 2)} if values else None
        return result


# --- purchases during the edition ------------------------------------------------

def purchases(url, count, stop, results, errors, pause=4):
    """Paid (simulated) exports in sequence; one address per buyer."""
    def call(path, buyer, body=None, token=None):
        headers = {'CF-Connecting-IP': f'10.9.0.{buyer + 1}'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        if token:
            headers['X-Order-Token'] = token
        with urlopen(Request(url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers), timeout=30) as response:
            return json.load(response)

    def buyer(index):
        turn = 0
        while not stop.is_set():
            try:
                court = COURTS[(index + turn) % 4]
                first = min(call(f'/api/courts/{court}/recordings', index)['segments'], key=lambda s: s['start'])
                start = datetime.fromisoformat(first['start']) + timedelta(seconds=61 + 60 * ((turn * 4 + index) % 50))
                token = str(uuid4())
                order = call(f'/api/courts/{court}/orders', index, {'mode': 'replay', 'delivery': 'combined', 'ranges': [{'start': start.isoformat(), 'end': (start + timedelta(seconds=30)).isoformat()}]}, token)
                call(f'/api/orders/{order["id"]}/simulate-payment', index, {}, token)
                paid = time.monotonic()
                while (state := call(f'/api/orders/{order["id"]}', index, token=token)['status']) != 'ready':
                    if state == 'failed' or time.monotonic() - paid > 240:
                        raise RuntimeError('Exportação não concluída: ' + state)
                    time.sleep(.25)
                results.append(time.monotonic() - paid)
            except Exception as error:
                errors.append(f'compra: {type(error).__name__}: {error}')
                stop.wait(2)
            turn += 1
            stop.wait(pause)
    threads = [threading.Thread(target=buyer, args=(i,), daemon=True) for i in range(count)]
    for thread in threads:
        thread.start()
    return threads


def scheduled(url, every, count, results, errors, download=True):
    """The same purchases at the same moments in every version, each one downloaded to the
    end. They do not wait for each other, so a slow version does not receive less work."""
    def call(path, address, body=None, token=None, read=json.load):
        headers = {'CF-Connecting-IP': address} | ({'Content-Type': 'application/json'} if body is not None else {}) | ({'X-Order-Token': token} if token else {})
        while True:
            try:
                with urlopen(Request(url + path, data=json.dumps(body).encode() if body is not None else None, headers=headers), timeout=120) as response:
                    return read(response)
            except HTTPError as error:
                if error.code not in (429, 503) or time.monotonic() > limit[address]:
                    raise
                refused[address] += 1
                time.sleep(5)  # like the page
    limit, refused = {}, Counter()

    def size(response):
        total = 0
        while data := response.read(1 << 18):
            total += len(data)
        return total

    def purchase(index):
        address = f'10.9.0.{index + 1}'
        limit[address] = time.monotonic() + 240
        try:
            court = COURTS[index % 4]
            first = min(call(f'/api/courts/{court}/recordings', address)['segments'], key=lambda s: s['start'])
            start = datetime.fromisoformat(first['start']) + timedelta(seconds=61 + 60 * (index % 50))
            token = str(uuid4())
            order = call(f'/api/courts/{court}/orders', address, {'mode': 'replay', 'delivery': 'combined', 'ranges': [{'start': start.isoformat(), 'end': (start + timedelta(seconds=30)).isoformat()}]}, token)
            call(f'/api/orders/{order["id"]}/simulate-payment', address, {}, token)
            paid = time.monotonic()
            while (state := call(f'/api/orders/{order["id"]}', address, token=token)['status']) != 'ready':
                if state == 'failed' or time.monotonic() > limit[address]:
                    raise RuntimeError('Exportação não concluída: ' + state)
                time.sleep(.5)
            ready = time.monotonic()
            if not download:
                results.append({'pronto_s': round(ready - paid, 2), 'recusas': refused[address]})
                return
            sizes = [call(f['url'], address, read=size) for f in call(f'/api/orders/{order["id"]}/files', address, token=token)]
            results.append({'pronto_s': round(ready - paid, 2), 'download_s': round(time.monotonic() - ready, 2), 'bytes': sum(sizes), 'recusas': refused[address]})
        except Exception as error:
            errors.append(f'compra {index}: {type(error).__name__}: {error}')

    def clock():
        begun, running = time.monotonic() + 5, []
        for index in range(count):
            time.sleep(max(0, begun + index * every - time.monotonic()))
            running.append(threading.Thread(target=purchase, args=(index,), daemon=True))
            running[-1].start()
        for thread in running:
            thread.join(300)
    thread = threading.Thread(target=clock, daemon=True)
    thread.start()
    return [thread]


# --- visitors ----------------------------------------------------------------------

def traffic(trace):
    """What one visitor downloaded, by reason. A second of video is new only once.

    Cancelled transfers count: their bytes left the server, though the browser
    does not report them as finished requests.
    """
    result, have, last = Counter(), set(), {}
    for item in trace:
        span = item['faixa']
        if item['tipo'] == 'pedido':
            result['pedidos'] += 1
            before = last.get(span)
            if before and item['estado'] != 'recusado':
                result['repetidos_apos_cancelar' if before == 'cancelado' else 'repetidos_apos_receber'] += 1
            if item['estado'] != 'recusado':
                last[span] = item['estado']
            result['pedidos_cancelados'] += item['estado'] == 'cancelado'
            result['pedidos_recusados'] += item['estado'] == 'recusado'
        elif item['estado'] == 'recusado':
            result['videos_recusados'] += 1  # the server answered "busy": no video was sent
        elif item['estado'] != 'entregue' or span is None:
            result['bytes_cancelados' if item['estado'] == 'cancelado' else 'bytes_sem_faixa'] += item['bytes']
            result['videos_cancelados'] += item['estado'] == 'cancelado'
            if span:
                last[span] = item['estado']
        else:
            seconds = set(range(round(span[0]), round(span[1])))
            fresh = item['bytes'] * len(seconds - have) / max(1, len(seconds))
            result['bytes_repetidos'] += round(item['bytes'] - fresh)
            result['bytes_novos_alca' if item['acao'] == 'alca' else 'bytes_novos_demais'] += round(fresh)
            result['segundos_distintos'] += len(seconds - have)
            have |= seconds
    return {k: v for k, v in result.items() if v or not k.endswith('_recusados')}


class Visitor:
    def __init__(self, page, url, index, version, seeded, args):
        self.page, self.url, self.index, self.version, self.seeded, self.args = page, url, index, version, seeded, args
        self.times, self.errors, self.kinds, self.bytes = defaultdict(list), [], Counter(), Counter()
        self.done, self.cancelled, self.failed, self.part = Counter(), Counter(), Counter(), 'normal'
        self.pending, self.videos = set(), set()
        self.answers, self.steps, self.completed = {}, [], False
        self.begun = time.monotonic()
        self.action, self.trace, self.entries, self.made, self.flows = 'abrir', [], {}, {}, defaultdict(list)
        page.on('request', self.started)
        page.on('requestfinished', lambda r: self.track(self.finished(r)))
        page.on('requestfailed', self.lost)
        page.on('response', lambda r: self.answers.__setitem__(r.request, r.status))
        page.on('pageerror', lambda e: self.errors.append(f'página: {e}'))

    async def observe(self, context):
        """Bytes received so far, also of downloads the page cancels halfway."""
        cdp, flows = await context.new_cdp_session(self.page), {}

        def begun(event):
            if '/api/previews/' in event['request']['url'] and 'redirectResponse' not in event:
                flows[event['requestId']] = [0]
                self.flows[event['request']['url']].append(flows[event['requestId']])

        def received(event):
            if event['requestId'] in flows:
                flows[event['requestId']][0] += event['dataLength']
        cdp.on('Network.requestWillBeSent', begun)
        cdp.on('Network.dataReceived', received)
        await cdp.send('Network.enable')

    def started(self, request):
        kind = self.kind(request)
        if kind not in ('bloco_pedido', 'bloco_video', 'r2'):
            return
        self.videos.add(request)
        item = {'tipo': 'pedido' if kind == 'bloco_pedido' else 'video', 'parte': self.part, 'acao': self.action, 'estado': 'pendente', 'faixa': None, 'inicio': time.monotonic()}
        if kind == 'bloco_pedido':
            body = request.post_data_json
            item['faixa'] = tuple(datetime.fromisoformat(body[k]).timestamp() - self.seeded.timestamp() for k in ('start', 'end'))
        elif kind == 'r2':
            return  # the request that was redirected is already here
        self.entries[request] = item
        self.trace.append(item)

    def settle(self, request, state):
        if item := self.entries.get(request):
            item['estado'] = state
            item['ms'] = round(1000 * (time.monotonic() - item['inicio']))
            if request in self.answers:
                item['http'] = self.answers[request]

    def traced(self):
        """The trace with ranges and bytes, once the visit is over."""
        order = Counter()
        for request, item in self.entries.items():
            if item['tipo'] == 'video':
                index, order[request.url] = order[request.url], order[request.url] + 1
                flow = self.flows.get(request.url, [])
                item['bytes'] = flow[index][0] if index < len(flow) else 0
                item['faixa'] = self.made.get(urlsplit(request.url).path.rsplit('/', 1)[-1])
        first = min((i['inicio'] for i in self.trace), default=0)
        return [{**i, 'inicio': round(i['inicio'] - first, 2)} for i in self.trace]

    def track(self, work):
        task = asyncio.ensure_future(work)
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)

    @staticmethod
    def kind(request):
        path, method = urlsplit(request.url).path, request.method
        if '.r2.cloudflarestorage.com' in request.url:
            return 'r2'
        for name, pattern in (('bloco_pedido', r'/preview$'), ('bloco_video', r'/api/previews/'), ('miniaturas', r'/filmstrip/'), ('gravacoes', r'/recordings$')):
            if re.search(pattern, path):
                return name
        return 'pedido' if method == 'POST' else 'site'

    async def finished(self, request):
        self.videos.discard(request)
        kind = self.kind(request)
        self.settle(request, 'entregue')
        if urlsplit(request.url).scheme not in ('http', 'https'):
            return
        try:
            sizes, response = await request.sizes(), await request.response()
        except Exception:
            return
        if kind == 'bloco_pedido' and response and response.ok:
            try:
                answer = await response.json()
                self.made[answer['url'].split('?')[0].rsplit('/', 1)[-1]] = self.entries[request]['faixa']
                self.entries[request]['pronto'] = answer.get('cache_hit')
            except Exception:
                pass  # shown as "sem faixa" in the report
        self.kinds[self.part, kind] += 1
        self.bytes[self.part, kind] += sum(max(0, sizes[k]) for k in ('requestBodySize', 'requestHeadersSize', 'responseBodySize', 'responseHeadersSize'))
        if response and response.status >= 400:
            self.failed[f'{kind} HTTP {response.status}'] += 1
            self.settle(request, 'recusado')
        elif kind in ('bloco_pedido', 'miniaturas'):
            self.done[self.part, kind, urlsplit(request.url).path, request.post_data or urlsplit(request.url).query] += 1

    def lost(self, request):
        self.videos.discard(request)
        kind, status = self.kind(request), self.answers.get(request, 0)
        if status >= 400:
            # The page gives up the body of a refusal before trying again, and the browser
            # reports that as an aborted request. It was refused by the server, not cancelled.
            self.settle(request, 'recusado')
            self.failed[f'{kind} HTTP {status}'] += 1
            return
        self.settle(request, 'cancelado' if 'ABORTED' in (request.failure or '') else 'falhou')
        if urlsplit(request.url).scheme in ('http', 'https'):
            (self.cancelled if 'ABORTED' in (request.failure or '') else self.failed)[kind] += 1

    async def ready(self, timeout=90000):
        await self.page.wait_for_function("""() => {const v = document.querySelector('.replayPlayer video'); return v && v.readyState >= 2 && !document.querySelector('.playerOverlay');}""", timeout=timeout)

    def step(self, name):
        """Something the visitor tries to do. It stays unfinished if the visit stops here."""
        self.steps.append({'etapa': name, 'parte': self.part, 'inicio_s': round(time.monotonic() - self.begun, 1), 'concluida': False})
        return self.steps[-1]

    def finish(self, step, **details):
        step |= {'concluida': True, 's': round(time.monotonic() - self.begun - step['inicio_s'], 1), **details}

    async def timed(self, name, work):
        begun, step = time.monotonic(), self.step(name.removesuffix('_ms'))
        await work
        self.times[name].append(1000 * (time.monotonic() - begun))
        self.finish(step)

    async def open(self):
        """From the QR code of the court to the first picture of the seeded hour."""
        court = COURTS[self.index % 4]

        async def first():
            await self.page.goto(f'{self.url}/?court={court}', wait_until='commit')
            await self.page.locator('.hours button').first.wait_for(state='attached')
            # A single hour opens by itself. With cameras recording there is another
            # one, and on a phone no video is requested before the choice.
            await self.page.wait_for_timeout(100)
            if await self.page.locator('.app').get_attribute('data-step') == 'find':
                # The page shows arena time, whatever the clock of this machine is.
                seeded = self.seeded.astimezone(ARENA_ZONE)
                if seeded.date() != datetime.now(ARENA_ZONE).date() and await self.page.locator('.days button').count() > 1:
                    await self.page.locator('.days button').nth(1).click()
                await self.page.get_by_role('button', name=re.compile(rf'^Das {seeded:%H}:00')).first.click()
            await self.ready()
        await self.timed('abertura_ms', first())
        await self.page.wait_for_timeout(700)

    async def seek(self, second):
        self.action = 'buscar'
        async def jump():
            await self.page.get_by_role('slider', name='Buscar horário na gravação').fill(str(second))
            await self.page.wait_for_timeout(60)
            await self.ready()
        await self.timed('salto_ms', jump())
        await self.page.wait_for_timeout(400)

    async def play(self, seconds, name='play_ms'):
        self.action, step = 'reproduzir', self.step(name.removesuffix('_ms'))
        await self.page.evaluate('bench.play(60000)')
        await self.page.get_by_role('button', name=PLAY, exact=True).click()
        waited = await self.page.evaluate('bench.result')
        if waited is None:
            raise RuntimeError('A reprodução não começou em 60 s.')
        self.times[name].append(waited)
        self.finish(step)
        deadline = time.monotonic()
        await self.page.evaluate('bench.playing = true')
        await self.page.wait_for_timeout(1000 * seconds)
        await self.page.evaluate('bench.playing = false')
        # Pausing cancels a block halfway. Wait for the read-ahead to complete, so the
        # traffic compared does not depend on the instant of the pause.
        quiet = time.monotonic()
        while time.monotonic() - quiet < .5 and time.monotonic() - deadline < 60:
            if self.videos:
                quiet = time.monotonic()
            await self.page.wait_for_timeout(50)
        pause = self.page.get_by_role('button', name='Pausar', exact=True)
        if await pause.count():
            await pause.click(timeout=2000)

    async def drag(self, which, steps, *, pace=16, name='alca'):
        """Moves the handle through the offsets (pixels) and releases it."""
        self.action, step = 'alca', self.step(f'alca {which} {name}')
        handle = self.page.locator(f'.editorHandle-{which}')
        await handle.scroll_into_view_if_needed()
        box = await handle.bounding_box()
        x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        width = self.page.viewport_size['width']
        await self.page.mouse.move(x, y)
        await self.page.mouse.down()
        await self.page.evaluate('bench.count(); bench.drag = true')
        at = 0
        for goal, rest in steps:
            count = max(2, abs(goal - at) // 6)
            for i in range(1, count + 1):
                await self.page.mouse.move(min(width - 40, max(40, x + at + (goal - at) * i / count)), y)
                await self.page.wait_for_timeout(pace)
            at = goal
            await self.page.wait_for_timeout(rest)
        if self.version['pictures']:
            await self.page.evaluate(f"addEventListener('pointerup', () => bench.watch('{which}', 60000), {{capture: true, once: true}})")
        await self.page.mouse.up()
        await self.page.evaluate('bench.drag = false')
        if self.version['pictures']:
            seen = await self.page.evaluate('bench.result')
            if seen is None:
                state = await self.page.evaluate(HANDLE_STATE, which)
                waiting = [i for i in self.trace if i['estado'] == 'pendente']
                step |= {'s': 60, 'player': state, 'esperando': waiting and waiting[-1]['tipo'], 'recusas': sum(i['estado'] == 'recusado' and i['inicio'] >= step['inicio_s'] + self.begun for i in self.trace)}
                self.errors.append(f"visitante {self.index}: a alça ({which}, {name}, {self.part}) não mostrou {state['alvo']} s em 60 s; "
                                   + ('o bloco já estava no player' if state['carregado'] else 'bloco pedido e ainda sem resposta' if waiting and waiting[-1]['tipo'] == 'pedido' else 'vídeo em transferência' if waiting else 'entre duas tentativas'))
            else:
                self.times[name + '_ms'].append(seen)
                self.finish(step)
        else:
            await self.page.wait_for_timeout(300)
            self.finish(step, sem_conferir=True)

    async def begin(self):
        discard = self.page.get_by_role('button', name=re.compile('^Descartar recorte'))
        if await discard.count():
            await discard.click()
        await self.page.get_by_role('button', name='Começar recorte').click()
        await expect(self.page.locator('.editorHandle')).to_have_count(2)

    async def normal(self, second):
        """Find the moment, adjust both ends a little, review the cut and add it."""
        await self.seek(second)
        await self.play(4)
        await self.begin()
        await self.page.wait_for_timeout(500)
        await self.drag('end', [(30, 250)])
        await self.page.wait_for_timeout(600)
        await self.drag('start', [(20, 250)])
        await self.page.wait_for_timeout(600)
        await self.play(8, 'play_recorte_ms')
        await self.page.get_by_role('button', name=re.compile('^Adicionar jogada')).click()
        await self.page.wait_for_timeout(500)

    async def intense(self, second):
        """Fast and continuous drags, both handles, block limits, distant jumps."""
        await self.seek(second)
        await self.begin()
        await self.drag('end', [(100, 0), (-60, 0), (120, 0), (40, 0)], pace=8, name='rapida')
        await self.drag('start', [(60, 0), (10, 400), (90, 0)], name='rapida')
        await self.drag('end', [(60, 400), (110, 400), (30, 0)], name='rapida')
        await self.drag('end', [(12, 150), (-12, 0)], name='limite')
        await self.seek(second + 700)
        await self.begin()
        await self.drag('end', [(80, 0)], name='rapida')
        await self.play(3, 'play_recorte_ms')

    async def browse(self, second):
        """Looks for another moment and adjusts a cut there, without adding it."""
        await self.seek(second)
        await self.begin()
        await self.page.wait_for_timeout(500)
        await self.review('end', 30)
        await self.play(6, 'play_recorte_ms')

    async def review(self, which, offset):
        """Moves a handle and looks at the chosen moment. Before the handles moved the
        player, that meant going there with the navigation bar."""
        begun = time.monotonic()
        await self.drag(which, [(offset, 250)])
        if not self.version['pictures']:
            at = int(await self.page.locator(f'.editorHandle-{which}').get_attribute('aria-valuenow')) - (which == 'end')
            await self.page.get_by_role('slider', name='Buscar horário na gravação').fill(str(at))
            await self.page.wait_for_timeout(60)
            await self.ready()
        self.times['conferir_ms'].append(1000 * (time.monotonic() - begun))
        await self.page.wait_for_timeout(600)

    async def equivalent(self, second):
        """The same result in every version: both ends of the cut seen by the visitor."""
        await self.seek(second)
        await self.begin()
        await self.page.wait_for_timeout(500)
        await self.review('end', 30)
        await self.review('start', 20)
        await self.play(8, 'play_recorte_ms')
        await self.page.get_by_role('button', name=re.compile('^Adicionar jogada')).click()
        await self.page.wait_for_timeout(500)

    async def close(self):
        if self.pending:
            await asyncio.wait(self.pending, timeout=5)
        probe = await self.page.evaluate('({gaps: bench.gaps, frames: bench.frames, long: bench.long, lag: bench.lag, stalls: bench.stalls, stalled: bench.stalled})')
        self.times['atraso_navegador_ms'], self.stalls, self.stalled = probe['lag'], probe['stalls'], probe['stalled'] / 1000
        self.times['quadro_interface_ms'] = [g for g in probe['gaps'] if g < 5000]
        self.long, self.frames = probe['long'], probe['frames']


async def context_for(browser, pw, index, args):
    device = pw.devices['Pixel 7']
    context = await browser.new_context(**device, locale='pt-BR', extra_http_headers={'CF-Connecting-IP': '10.8.0.1' if args.shared_ip else f'10.8.0.{index + 1}'} if not args.r2_test else {})
    context.set_default_timeout(60000)
    await context.add_init_script(PROBE)
    page = await context.new_page()
    if args.network != 'livre' or args.cpu_slowdown > 1:
        cdp = await context.new_cdp_session(page)
        if args.cpu_slowdown > 1:
            await cdp.send('Emulation.setCPUThrottlingRate', {'rate': args.cpu_slowdown})
        if args.network != 'livre':
            down, up, latency = {'4g-lento': (1.6e6, .75e6, 150), '4g': (9e6, 3e6, 60)}[args.network]
            await cdp.send('Network.enable')
            await cdp.send('Network.emulateNetworkConditions', {'offline': False, 'latency': latency, 'downloadThroughput': down / 8, 'uploadThroughput': up / 8})
    return context, page


async def group(browser, pw, service, version, seeded, users, region, args):
    async def one(index):
        context, page = await context_for(browser, pw, index, args)
        visitor = Visitor(page, service['url'], index, version, seeded, args)
        try:
            await visitor.observe(context)
            await asyncio.sleep(.35 * index)
            await visitor.open()
            # Pairs share a stretch: cache and simultaneous generation are both exercised.
            second = region + 180 * (index // 8) + 11
            if args.scenario == 'equivalente':
                await visitor.equivalent(second)
            else:
                await visitor.normal(second)
                visitor.part = 'intenso'
                await visitor.intense(second + 300)
            visitor.completed = True
        except Exception as error:
            visitor.errors.append(f'visitante {index}: {type(error).__name__}: {str(error).splitlines()[0]}')
        try:
            await visitor.close()
        except Exception:
            visitor.long = visitor.frames = visitor.stalls = visitor.stalled = 0
        await context.close()
        return visitor
    return await asyncio.gather(*(one(i) for i in range(users)))


def percentiles(values):
    ordered = sorted(values)
    pick = lambda p: round(ordered[min(len(ordered) - 1, int(p * len(ordered)))], 1)
    return {'n': len(ordered), 'p50': pick(.5), 'p95': pick(.95), 'p99': pick(.99), 'media': round(sum(ordered) / len(ordered), 1)} if ordered else None


def http_summary(found):
    """Every answer as the server gave it, also those the browser reports as cancelled."""
    asked = [r for r in found if r['tipo'] == 'pedido' and r['status'] == 200]
    result = {'respostas': {k: dict(Counter(str(r['status']) for r in found if r['tipo'] == k)) for k in dict.fromkeys(r['tipo'] for r in found)},
              'blocos_gerados_no_pedido': sum(r['codificando_s'] > 0 for r in asked), 'blocos_esperando_outro': sum(not r['codificando_s'] and r['s'] > 1 for r in asked), 'blocos_prontos': sum(not r['codificando_s'] and r['s'] <= 1 for r in asked),
              'fila_bloco_s': percentiles([r['s'] - r['codificando_s'] for r in asked]), 'codificacao_bloco_s': percentiles([r['codificando_s'] for r in asked if r['codificando_s']])}
    for kind in ('previa', 'compra'):
        full = [r for r in found if r['tipo'] == kind and r['status'] in (200, 206) and r['bytes']]
        result[f'transferencia_{kind}_s'] = percentiles([r['s'] for r in full])
        result[f'espera_{kind}_s'] = percentiles([r['primeiro_s'] for r in full])
    return result


def band_summary(found):
    """Mbps of video in the seconds with some video, and the worst five seconds in a row."""
    sent = [(r['previa'] + r['compra']) * 8 / 1e6 for r in found]
    busy, five = [v for v in sent if v], [sum(sent[i:i + 5]) / 5 for i in range(max(1, len(sent) - 4))] if sent else [0]
    return {'mbps': percentiles(busy), 'maximo_5s_mbps': round(max(five), 1), 'segundos_com_video': len(busy), 'segundos': len(sent),
            'previa_mb': round(sum(r['previa'] for r in found) / 1e6, 1), 'compra_mb': round(sum(r['compra'] for r in found) / 1e6, 1)}


def cache_seen(cell):
    """What the cache really was. "Totalmente preparado" only if no visitor's request had
    to encode anything or to wait for an encode."""
    found, wanted = cell['servidor']['http'], {(v % 4, *i['faixa']) for v, items in enumerate(cell['rastro']) for i in items if i['tipo'] == 'pedido' and i['faixa'] and i['estado'] == 'entregue'}
    made = found['blocos_gerados_no_pedido']
    ready = max(0, 1 - made / len(wanted)) if wanted else 0
    name = 'totalmente preparado' if wanted and not made and not found['blocos_esperando_outro'] else 'frio' if ready < .1 else 'parcialmente preparado'
    return {'situacao': name, 'trechos_pedidos': len(wanted), 'gerados_no_pedido': made, 'ja_prontos_pct': round(100 * ready)}


def log_counts(path, offset):
    with path.open('rb') as handle:
        handle.seek(offset)
        text = handle.read().decode(errors='replace')
    stages = base_bench.stage_metrics(text)
    encodes = [json.loads(line.split('Encode metric: ', 1)[1]) for line in text.splitlines() if 'Encode metric: ' in line]
    lines = lambda name: [json.loads(line.split(name + ' metric: ', 1)[1]) for line in text.splitlines() if name + ' metric: ' in line]
    work = {}
    for name, chosen in (('previa', lambda e: e['tipo'] == 'previa' and not e['antecipado']), ('previa_antecipada', lambda e: e['tipo'] == 'previa' and e['antecipado']), ('exportacao', lambda e: e['tipo'] == 'exportacao')):
        if group := [e for e in encodes if chosen(e)]:
            work[name] = {'s': percentiles([e['s'] for e in group]), 'resultado': dict(Counter(str(e['resultado']) for e in group))}
    return {'render_s': [r['render_and_finalize_s'] for r in stages['render'] if r.get('render_and_finalize_s') is not None and r.get('outcome') not in ('busy',)],
            'fila_s': [r['checkout_to_claim_s'] for r in stages['render'] if r.get('checkout_to_claim_s') is not None and r.get('outcome') not in ('busy',)],
            'uploads_r2': len(stages['upload']), 'vaapi_fallbacks': text.count('VAAPI export failed;'), 'erros_api': text.count('ERROR'), 'codificacoes': work, 'http': http_summary(lines('Http')), 'banda': band_summary(lines('Band'))}


async def measure(browser, pw, service, storage, version, seeded, users, region, args, log):
    offset, heat, slowed = (log / 'api.log').stat().st_size, throttle_count(), throttled_ms()
    orders, bought, problems, stop = [], [], [], threading.Event()
    sampler = Sampler(service, storage)
    cpu = base_bench.tree_ticks(base_bench.process_snapshot(), [service['api'].pid])
    before = Counter(p.suffix for p in (storage / 'previews' / 'api').glob('*'))
    sampler.start()
    buyers = scheduled(service['url'], args.orders_every, args.orders, bought, problems, args.download) if args.orders else purchases(service['url'], args.buyers or max(1, users // 4), stop, orders, problems, args.export_pause) if args.exports else []
    begun = time.monotonic()
    visitors = await group(browser, pw, service, version, seeded, users, region, args)
    span = time.monotonic() - begun
    stop.set()
    for thread in buyers:
        await asyncio.to_thread(thread.join, 600)
    orders += [b['pronto_s'] for b in bought]
    cpu = (base_bench.tree_ticks(base_bench.process_snapshot(), [service['api'].pid]) - cpu) / base_bench.HZ
    sampler.stop.set()
    sampler.join()
    created = Counter(p.suffix for p in (storage / 'previews' / 'api').glob('*'))
    times = defaultdict(list)
    for visitor in visitors:
        for name, values in visitor.times.items():
            times[name] += values
    parts = {}
    for part in ('normal', 'intenso'):
        kinds = sorted({k for v in visitors for p, k in v.kinds if p == part})
        parts[part] = {'bytes': sum(n for v in visitors for (p, _), n in v.bytes.items() if p == part),
                       'requisicoes': sum(n for v in visitors for (p, _), n in v.kinds.items() if p == part),
                       'por_tipo': {k: {'n': sum(v.kinds[part, k] for v in visitors), 'bytes': sum(v.bytes[part, k] for v in visitors)} for k in kinds},
                       'duplicadas': {k: sum(n - 1 for v in visitors for (p, kind, *_), n in v.done.items() if p == part and kind == k) for k in ('bloco_pedido', 'miniaturas')}}
    server = log_counts(log / 'api.log', offset)
    traces = [v.traced() for v in visitors]
    for part in parts:
        parts[part]['origem'] = dict(sum((Counter(traffic([i for i in t if i['parte'] == part])) for t in traces), Counter()))
    times['pedido_bloco_ms'] = [i['ms'] for t in traces for i in t if i['tipo'] == 'pedido' and i['estado'] == 'entregue']
    cell = {'usuarios': users, 'nucleos': os.cpu_count(), 'duracao_s': round(span, 1), 'partes': parts,
            'canceladas': dict(sum((v.cancelled for v in visitors), Counter())), 'falhas': dict(sum((v.failed for v in visitors), Counter())),
            'tempos': {k: percentiles(v) for k, v in sorted(times.items())}, 'quadros_video_arraste': sum(v.frames for v in visitors), 'tarefas_longas': sum(v.long for v in visitors),
            'exportacoes': {'pagamento_ate_pronto_s': percentiles(orders), 'render_s': percentiles(server.pop('render_s')), 'fila_s': percentiles(server.pop('fila_s'))},
            'servidor': {**server, 'cpu_api_s': round(cpu, 1), 'arquivos_gerados': {k.lstrip('.'): created[k] - before[k] for k in ('.mp4', '.webp', '.jpg') if created[k] - before[k]}},
            'host': sampler.summary(), 'temperatura_limite': sampler.hot, 'reducoes_por_calor': None if heat is None else throttle_count() - heat, 'reduzido_por_calor_ms': None if slowed is None else throttled_ms() - slowed,
            'cameras_estados': dict(sampler.cameras), 'espera_cameras_s': service['espera_cameras_s'], 'rastro': traces, 'visitantes': [{'indice': v.index, 'terminou': v.completed, 'etapas': v.steps, 'erros': v.errors} for v in visitors], 'ritmo_exportacao': {'compradores': len(buyers), 'pausa_s': args.export_pause, 'programadas': args.orders, 'intervalo_s': args.orders_every}, 'compras': bought,
            'travadas': {'pessoas': sum(v.stalls > 0 for v in visitors), 'vezes': sum(v.stalls for v in visitors), 'segundos': round(sum(v.stalled for v in visitors), 1)}, 'erros': problems + [e for v in visitors for e in v.errors],
            'amostras': {k: [round(x, 1) for x in v] for k, v in times.items() if k not in ('quadro_interface_ms', 'atraso_navegador_ms')} | {'exportacao_s': [round(x, 2) for x in orders]}}
    return cell | {'cache_observado': cache_seen(cell)}


async def overload(browser, pw, service, storage, version, seeded, args, log):
    """4, then 8, then 16 people; everybody leaves; and the service alone afterwards."""
    offset, begun = (log / 'api.log').stat().st_size, time.monotonic()
    sampler, bought, problems, rows, people, over = Sampler(service, storage), [], [], [], set(), asyncio.Event()
    clock = lambda: time.monotonic() - begun
    sampler.start()

    async def watch():
        while not over.is_set():
            state = {}
            try:
                state = json.loads((storage / '.media-delivery.json').read_text())
            except (OSError, ValueError):
                pass
            rows.append({'t': round(clock(), 1), 'pessoas': len(people), 'memoria_mib': resident_mib(service['api'].pid), 'preparados': (state.get('preparation') or {}).get('backlog'),
                         'recentes': (state.get('preparation') or {}).get('recent'), 'segunda_previa': state.get('preview_lanes'), 'cameras': sum(v == 'recording' for v in camera_states(storage).values())})
            await asyncio.sleep(2)

    async def one(index):
        # In 300 s: arrivals at 0, 60 and 120 s; departures from 240 to 300 s, last ones first.
        arrive, leave = (part * args.overload_seconds for part in ((0, 1) if index < args.overload_people // 4 else (.2, .9) if index < args.overload_people // 2 else (.4, .8)))
        await asyncio.sleep(arrive + .35 * index)
        context, page = await context_for(browser, pw, index, args)
        visitor = Visitor(page, service['url'], index, version, seeded, args)
        people.add(index)
        try:
            await visitor.observe(context)
            await visitor.open()
            turn = 0
            while turn == 0 or clock() < leave:
                await visitor.browse(71 + (180 * (index // 4) + 390 * turn) % 3000)
                turn += 1
            visitor.completed = True
        except Exception as error:
            visitor.errors.append(f'visitante {index}: {type(error).__name__}: {str(error).splitlines()[0]}')
        people.discard(index)
        try:
            await visitor.close()
        except Exception:
            visitor.stalls = visitor.stalled = 0
        await context.close()
        return visitor
    watching = asyncio.ensure_future(watch())
    buyers = scheduled(service['url'], 20, args.overload_seconds // 20, bought, problems)
    visitors = await asyncio.gather(*(one(i) for i in range(args.overload_people)))
    for thread in buyers:
        await asyncio.to_thread(thread.join, 600)
    left = clock()
    await asyncio.sleep(args.quiet_after)
    over.set()
    await watching
    sampler.stop.set()
    sampler.join()
    after = [r for r in rows if r['t'] >= left]
    memory = [r['memoria_mib'] for r in after if r['memoria_mib']]
    third = max(1, len(memory) // 3)
    text = (log / 'api.log').read_bytes()[offset:].decode(errors='replace')
    opened = [json.loads(line.split('Band metric: ', 1)[1]) for line in text.splitlines() if 'Band metric: ' in line]
    first = next((r['t'] - left for r in after if r['preparados'] is not None and r['preparados'] > (after[0]['preparados'] or 0)), None)
    return {'pessoas': args.overload_people, 'pessoas_concluidas': sum(v.completed for v in visitors), 'erros': problems + [e for v in visitors for e in v.errors], 'etapas': [v.steps for v in visitors], 'compras_pedidas': args.overload_seconds // 20, 'compras_entregues': len(bought),
            'compra_s': percentiles([b['pronto_s'] for b in bought]), 'carga_s': round(left), 'observado_depois_s': args.quiet_after,
            'filas_vazias_apos_s': next((n for n in range(len(opened[-args.quiet_after:])) if not any(any(o['abertos'].values()) for o in opened[-args.quiet_after:][n:])), None),
            'abertos_no_fim': opened[-1]['abertos'] if opened else None, 'preparo_retomado_apos_s': None if first is None else round(first), 'preparados_depois': None if not after or after[-1]['preparados'] is None else after[-1]['preparados'] - (after[0]['preparados'] or 0),
            'segunda_previa_no_fim': rows[-1]['segunda_previa'], 'memoria_api_mib': {'antes': rows[0]['memoria_mib'], 'maxima': max((r['memoria_mib'] or 0 for r in rows), default=None), 'depois_inicio': round(sum(memory[:third]) / third, 1) if memory else None, 'depois_fim': round(sum(memory[-third:]) / third, 1) if memory else None},
            'cameras_min': min((r['cameras'] for r in rows), default=None) if args.recording else None, 'servidor': log_counts(log / 'api.log', offset), 'host': sampler.summary(), 'linha_do_tempo': rows}


async def endurance(browser, pw, service, version, seeded, args):
    """One long session of cuts: memory after garbage collection must level off."""
    context, page = await context_for(browser, pw, 30, args)
    visitor = Visitor(page, service['url'], 0, version, seeded, args)
    cdp = await context.new_cdp_session(page)
    await cdp.send('Performance.enable')
    rows = []
    try:
        await visitor.open()
        deadline, turn = time.monotonic() + 60 * args.long_minutes, 0
        while time.monotonic() < deadline:
            await visitor.seek(60 + (turn * 137) % 3300)
            await visitor.begin()
            for which, offset in (('end', 90), ('start', 40), ('end', -30), ('end', 70)):
                await visitor.drag(which, [(offset, 0)], pace=8)
            turn += 1
            if turn % 4 == 0:
                await cdp.send('HeapProfiler.collectGarbage')
                metrics = {m['name']: m['value'] for m in (await cdp.send('Performance.getMetrics'))['metrics']}
                rows.append({'ciclos': turn, 'heap_mib': round(metrics['JSHeapUsedSize'] / 2**20, 2), 'nos': metrics['Nodes'], 'ouvintes': metrics['JSEventListeners'],
                             'video_s': await page.evaluate("(() => {const b = document.querySelector('.replayPlayer video').buffered; let n = 0; for (let i = 0; i < b.length; i++) n += b.end(i) - b.start(i); return Math.round(n);})()")})
    except Exception as error:
        visitor.errors.append(f'sessão longa: {type(error).__name__}: {str(error).splitlines()[0]}')
    await context.close()
    return {'amostras': rows, 'erros': visitor.errors}


# --- consolidation -------------------------------------------------------------------

def merged(cells):
    """Joins the rounds of one version, load and cache state from raw samples."""
    total = lambda path: sum(_get(c, path) or 0 for c in cells) / len(cells)
    samples = defaultdict(list)
    for cell in cells:
        for name, values in cell['amostras'].items():
            samples[name] += values
    host = [c['host'] for c in cells]
    mean = lambda name, which='media': (lambda v: round(sum(v) / len(v), 2) if v else None)([h[name][which] for h in host if h.get(name)])
    strips = lambda c: _get(c, ('partes', 'normal', 'por_tipo', 'miniaturas', 'bytes')) or 0
    runs = {'bytes_normal': [c['partes']['normal']['bytes'] for c in cells], 'bytes_homologado': [c['partes']['normal']['bytes'] - strips(c) for c in cells],
            'abertura_ms': [_get(c, ('tempos', 'abertura_ms', 'p50')) for c in cells], 'exportacao_s': [_get(c, ('exportacoes', 'pagamento_ate_pronto_s', 'p95')) for c in cells],
            'cpu_pct': [c['host']['cpu_pct']['media'] for c in cells]}
    return {'rodadas': runs, 'bytes_normal': total(('partes', 'normal', 'bytes')), 'bytes_homologado': sum(runs['bytes_homologado']) / len(cells), 'bytes_intenso': total(('partes', 'intenso', 'bytes')),
            'requisicoes': total(('partes', 'normal', 'requisicoes')) + total(('partes', 'intenso', 'requisicoes')),
            'mbps': sum(8 * sum(p['bytes'] for p in c['partes'].values()) / 1e6 / c['duracao_s'] for c in cells) / len(cells),
            'blocos': sum(_get(c, ('partes', p, 'por_tipo', 'bloco_pedido', 'n')) or 0 for c in cells for p in ('normal', 'intenso')) / len(cells),
            'imagens': {k: sum(_get(c, ('partes', p, 'por_tipo', k, 'n')) or 0 for c in cells for p in ('normal', 'intenso')) / len(cells) for k in ('miniaturas',)},
            'bytes_imagens': sum(_get(c, ('partes', p, 'por_tipo', k, 'bytes')) or 0 for c in cells for p in ('normal', 'intenso') for k in ('miniaturas',)) / len(cells),
            'tarefas_longas': total(('tarefas_longas',)), 'duplicadas': {k: sum(c['partes'][p]['duplicadas'][k] for c in cells for p in ('normal', 'intenso')) for k in ('bloco_pedido', 'miniaturas')},
            'canceladas': sum(sum(c['canceladas'].values()) for c in cells) / len(cells), 'falhas': dict(sum((Counter(c['falhas']) for c in cells), Counter())),
            'tempos': {k: percentiles(v) for k, v in samples.items()}, 'cpu_api_s': total(('servidor', 'cpu_api_s')),
            'gerados': {k: round(sum(c['servidor']['arquivos_gerados'].get(k, 0) for c in cells) / len(cells), 1) for k in ('mp4', 'webp')},
            'interface_p95_ms': round(sum(c['tempos']['quadro_interface_ms']['p95'] for c in cells if c['tempos'].get('quadro_interface_ms')) / len(cells), 1),
            'video_arraste': total(('quadros_video_arraste',)), 'host': {k: mean(k) for k in dict.fromkeys(k for h in host for k in h)},
            'temperatura_max_c': max((h['temperatura_c']['max'] for h in host if h.get('temperatura_c')), default=None),
            'cameras_min': min((h['cameras_gravando']['min'] for h in host if h.get('cameras_gravando')), default=None),
            'reducoes_por_calor': None if any(c['reducoes_por_calor'] is None for c in cells) else sum(c['reducoes_por_calor'] for c in cells),
            'reduzido_por_calor_ms': None if any(c['reduzido_por_calor_ms'] is None for c in cells) else sum(c['reduzido_por_calor_ms'] for c in cells),
            'picos': {k: max((h[k]['max'] for h in host if h.get(k)), default=None) for k in ('cpu_pct', 'gpu_ocupada_pct', 'gpu_video_pct', 'gpu_render_pct', 'ffmpeg_api', 'ram_mib')},
            'cameras_estados': dict(sum((Counter(c['cameras_estados']) for c in cells), Counter())),
            'origem': {p: {k: v / len(cells) for k, v in sum((Counter(c['partes'][p]['origem']) for c in cells), Counter()).items()} for p in ('normal', 'intenso')},
            'codificacoes': {k: {'p50': mean_of(cells, k, 'p50'), 'p95': mean_of(cells, k, 'p95'), 'resultado': dict(sum((Counter(_get(c, ('servidor', 'codificacoes', k, 'resultado')) or {}) for c in cells), Counter()))} for k in ('previa', 'previa_antecipada', 'exportacao')},
            'uploads_r2': total(('servidor', 'uploads_r2')), 'erros': [e for c in cells for e in c['erros']]}


def mean_of(cells, kind, point):
    values = [v for c in cells if (v := _get(c, ('servidor', 'codificacoes', kind, 's', point))) is not None]
    return round(sum(values) / len(values), 2) if values else None


def _get(value, path):
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def change(new, old):
    return None if not old or new is None else 100 * (new - old) / old


def spread(row, name):
    """Largest difference between rounds of the same version, or None if unknown."""
    values = [v for v in row['rodadas'][name] if v is not None]
    return max(values) - min(values) if len(values) > 1 else None


def verdicts(baseline, version, rows):
    """Targets agreed for this change, evaluated for every load.

    A difference no larger than what one version shows between its own rounds
    proves nothing: past the limit it is reported as inconclusive, not as a pass.
    """
    checks = []
    pairs = [(f'{u} usuário(s), cache {c}', rows[baseline][u, c], rows[version][u, c]) for u, c in rows[baseline] if (u, c) in rows[version]]

    def add(name, limit, metric, value, *, points=False):
        known = []
        for load, a, b in pairs:
            old, new = value(a), value(b)
            if old is None or new is None or not old and not points:
                continue
            noise = [spread(row, metric) for row in (a, b)]
            solid = None not in noise and abs(new - old) > max(noise)
            known.append((load, new - old if points else 100 * (new - old) / old, solid))
        if not known:
            checks.append((name, limit, 'não medido', 'SEM DADOS'))
            return
        beyond = [k for k in known if k[1] > limit]
        state = 'OK' if not beyond else 'FORA' if any(solid for *_, solid in beyond) else 'INCONCLUSIVO'
        load, worst, _ = max([k for k in beyond if k[2]] or known, key=lambda item: item[1])
        checks.append((name, limit, f"{worst:+.1f}{' p.p.' if points else '%'} ({load})", state))

    add('Tráfego do fluxo homologado, sem miniaturas', 2, 'bytes_homologado', lambda r: r['bytes_homologado'])
    add('Tráfego do fluxo homologado, com miniaturas', 2, 'bytes_normal', lambda r: r['bytes_normal'])
    add('Abertura do player (p50)', 5, 'abertura_ms', lambda r: _get(r, ('tempos', 'abertura_ms', 'p50')))
    add('Exportação (p95)', 5, 'exportacao_s', lambda r: _get(r, ('tempos', 'exportacao_s', 'p95')))
    add('CPU média do servidor', 5, 'cpu_pct', lambda r: r['host']['cpu_pct'], points=True)
    for name, extra in (('Miniaturas pedidas em duplicidade', lambda a, b: b['duplicadas']['miniaturas']),
                        ('Blocos repetidos além da referência', lambda a, b: b['duplicadas']['bloco_pedido'] - a['duplicadas']['bloco_pedido'])):
        worst = max((extra(a, b) for _, a, b in pairs), default=0)
        checks.append((name, 0, f'{worst:+d}', 'OK' if worst <= 0 else 'FORA'))
    cameras = [b['cameras_min'] for _, _, b in pairs if b['cameras_min'] is not None]
    checks.append(('Câmeras gravando durante o teste', 4, str(min(cameras)) if cameras else 'não medido', 'SEM DADOS' if not cameras else 'OK' if min(cameras) >= 4 else 'FORA'))
    errors, before = (sum(len(row['erros']) for row in side) for side in ([b for *_, b in pairs], [a for _, a, _ in pairs]))
    checks.append(('Erros funcionais', 0, f'{errors} (referência: {before})', 'OK' if not errors else 'FORA' if errors > before else 'INCONCLUSIVO'))
    return checks


def args_title(result):
    return 'fluxo equivalente' if result['parametros'].get('scenario') == 'equivalente' else 'fluxo homologado'


def markdown(result):
    text = ['# Comparativo do editor', '', f"Executado em {result['inicio']} · {result['maquina']}", '',
            '> Vídeo, câmeras e pagamentos sintéticos. ' + result['alcance'], '',
            *(['**Cenário equivalente:** em todas as versões a pessoa vê as duas pontas do recorte. Onde a alça não movia o player, ela vai até o ponto pela barra de navegação.', ''] if result['parametros'].get('scenario') == 'equivalente' else []),
            '| Versão | Commit | Ajustes |', '|---|---|---|']
    text += [f"| {v['label']} | `{v['commit'][:12]}`{' + locais' if 'locais' in v['commit'] else ''} | {', '.join(f'{k}={x}' for k, x in v['settings'].items()) or '—'} |" for v in result['versoes']]
    baseline, rows = result['versoes'][0]['label'], result['_linhas']
    number = lambda v, digits=0: '—' if v is None else f'{v:,.{digits}f}'.replace(',', ' ').replace('.', ',')
    quant = lambda row, name, digits=0: ' / '.join(number(_get(row, ('tempos', name, p)), digits) for p in ('p50', 'p95', 'p99'))
    for version in [v['label'] for v in result['versoes'][1:]]:
        text += ['', f'## Metas: {version} em relação a {baseline}', '', '| Meta | Limite | Pior resultado | Situação |', '|---|---|---|---|']
        text += [f'| {a} | {b} | {c} | {d} |' for a, b, c, d in result['metas'][version]]
    text += ['', '## Variação entre rodadas da mesma versão', '', '| Carga | Versão | Tráfego (MB) | Abertura p50 (ms) | Exportação p95 (s) | CPU (%) |', '|---|---|---|---|---|---|']
    ends = lambda values, digits, scale=1: '—' if not (known := [v / scale for v in values if v is not None]) else f'{number(min(known), digits)} a {number(max(known), digits)}'
    for load in sorted(rows[baseline]):
        for label in (v['label'] for v in result['versoes'] if load in rows[v['label']]):
            runs = rows[label][load]['rodadas']
            text.append(f"| {load[0]} usuário(s), {load[1]} | {label} | {ends(runs['bytes_homologado'], 2, 1e6)} | {ends(runs['abertura_ms'], 0)} | {ends(runs['exportacao_s'], 1)} | {ends(runs['cpu_pct'], 1)} |")
    for load in sorted(rows[baseline]):
        columns = [v['label'] for v in result['versoes'] if load in rows[v['label']]]
        text += ['', f'## {load[0]} usuário(s), cache {load[1]}', '', '| Medida | ' + ' | '.join(columns) + ' |', '|---|' + '---:|' * len(columns)]
        lines = [('Tráfego, fluxo homologado sem miniaturas (MB)', lambda r: number(r['bytes_homologado'] / 1e6, 2)), ('Tráfego, fluxo homologado com miniaturas (MB)', lambda r: number(r['bytes_normal'] / 1e6, 2)), ('Tráfego, arrastes intensos (MB)', lambda r: number(r['bytes_intenso'] / 1e6, 2)),
                 ('Requisições HTTP', lambda r: number(r['requisicoes'])), ('Entrega média (Mbps)', lambda r: number(r['mbps'], 1)), ('Blocos de vídeo pedidos', lambda r: number(r['blocos'])),
                 ('Duplicadas: blocos / miniaturas', lambda r: ' / '.join(str(r['duplicadas'][k]) for k in ('bloco_pedido', 'miniaturas'))),
                 ('Canceladas', lambda r: number(r['canceladas'])), ('Falhas HTTP', lambda r: ', '.join(f'{k}: {n}' for k, n in r['falhas'].items()) or '0'),
                 ('Abertura até o primeiro quadro, ms', lambda r: quant(r, 'abertura_ms')), ('Salto até o quadro, ms', lambda r: quant(r, 'salto_ms')),
                 ('Alça solta → momento no player, ms', lambda r: quant(r, 'alca_ms')), ('No limite do bloco → momento no player, ms', lambda r: quant(r, 'limite_ms')),
                 ('Arraste rápido → momento no player, ms', lambda r: quant(r, 'rapida_ms')), ('Play do recorte → vídeo, ms', lambda r: quant(r, 'play_recorte_ms')),
                 ('Quadros de vídeo mostrados nos arrastes', lambda r: number(r['video_arraste'])), ('Miniaturas pedidas', lambda r: number(r['imagens']['miniaturas'], 1)),
                 ('Tráfego das miniaturas (kB)', lambda r: number(r['bytes_imagens'] / 1000)), ('Tarefas longas nos arrastes', lambda r: number(r['tarefas_longas'])),
                 ('Interface no arraste, intervalo p95 (ms)', lambda r: number(r['interface_p95_ms'], 1)), ('Exportação paga → pronta, s', lambda r: quant(r, 'exportacao_s', 1)),
                 ('CPU da máquina, média (%)', lambda r: number(r['host'].get('cpu_pct'), 1)), ('CPU da API e FFmpeg (s)', lambda r: number(r['cpu_api_s'], 1)),
                 ('Blocos / imagens gerados', lambda r: f"{number(r['gerados']['mp4'], 1)} / {number(r['gerados']['webp'], 1)}"),
                 ('RAM em uso, média (MiB)', lambda r: number(r['host'].get('ram_mib'))), ('GPU ocupada, média (%)', lambda r: number(r['host'].get('gpu_ocupada_pct'), 1)),
                 ('GPU vídeo, média (%)', lambda r: number(r['host'].get('gpu_video_pct'), 1)), ('Temperatura máxima (°C)', lambda r: number(r['temperatura_max_c'], 1)),
                 ('Reduções de velocidade por calor', lambda r: number(r['reducoes_por_calor'])), ('Disco lido (MiB/s)', lambda r: number(r['host'].get('disco_leitura_mib_s'), 2)), ('Disco escrito (MiB/s)', lambda r: number(r['host'].get('disco_escrita_mib_s'), 2)), ('Envios ao R2', lambda r: number(r['uploads_r2'])),
                 ('Mínimo de câmeras gravando', lambda r: number(r['cameras_min'])), ('Erros funcionais', lambda r: str(len(r['erros'])))]
        used = lambda r, k: ', '.join(f'{n} {name}' for name, n in r['codificacoes'][k]['resultado'].items()) or '—'
        duration = lambda r, k: f"{number(r['codificacoes'][k]['p50'], 1)} / {number(r['codificacoes'][k]['p95'], 1)} · {used(r, k)}"
        lines += [('Pedido do bloco → pronto no servidor, ms', lambda r: quant(r, 'pedido_bloco_ms')),
                  ('Codificar uma prévia pedida, s (sem fila)', lambda r: duration(r, 'previa')), ('Codificar uma prévia antecipada, s', lambda r: duration(r, 'previa_antecipada')), ('Codificar uma exportação, s', lambda r: duration(r, 'exportacao')),
                  ('Conferir a ponta do recorte, ms', lambda r: quant(r, 'conferir_ms')),
                  ('Picos: CPU / GPU ocupada / motor de vídeo / motor de render (%)', lambda r: ' / '.join(number(r['picos'][k]) for k in ('cpu_pct', 'gpu_ocupada_pct', 'gpu_video_pct', 'gpu_render_pct'))),
                  ('GPU render, média (%)', lambda r: number(r['host'].get('gpu_render_pct'), 1)), ('Frequência média CPU / GPU (MHz)', lambda r: f"{number(r['host'].get('cpu_mhz'))} / {number(r['host'].get('gpu_mhz'))}"),
                  ('Temperatura média (°C)', lambda r: number(r['host'].get('temperatura_c'), 1)), ('Tempo com CPU reduzida por calor (ms)', lambda r: number(r['reduzido_por_calor_ms'])), ('GPU com frequência limitada / por calor (% do tempo)', lambda r: f"{number(r['host'].get('gpu_limitada_pct'), 1)} / {number(r['host'].get('gpu_limitada_calor_pct'), 1)}"),
                  ('FFmpeg da API ao mesmo tempo, média / máximo', lambda r: f"{number(r['host'].get('ffmpeg_api'), 1)} / {number(r['picos']['ffmpeg_api'])}"),
                  ('Leituras do estado das câmeras', lambda r: ', '.join(f'{k}: {n}' for k, n in r['cameras_estados'].items()) or '—')]
        text += [f'| {name} | ' + ' | '.join(value(rows[c][load]) for c in columns) + ' |' for name, value in lines]
        text += ['', '**De onde vem o tráfego de vídeo** (por rodada, todas as pessoas)', '', '| Origem | ' + ' | '.join(columns) + ' |', '|---|' + '---:|' * len(columns)]
        for part, title in (('normal', args_title(result)), ('intenso', 'arrastes intensos')):
            if not any(rows[c][load]['origem'][part] for c in columns):
                continue
            field = lambda r, k: r['origem'][part].get(k, 0)
            text += [f'| {title}: {name} | ' + ' | '.join(value(rows[c][load]) for c in columns) + ' |' for name, value in (
                ('vídeo novo pedido ao conferir a ponta, MB (funcionalidade)', lambda r: number(field(r, 'bytes_novos_alca') / 1e6, 2)),
                ('vídeo novo pelas demais ações, MB', lambda r: number(field(r, 'bytes_novos_demais') / 1e6, 2)),
                ('segundos distintos de vídeo recebidos (trabalho)', lambda r: number(field(r, 'segundos_distintos'))),
                ('vídeo baixado de novo, MB (desperdício)', lambda r: number(field(r, 'bytes_repetidos') / 1e6, 2)),
                ('vídeo cancelado pela metade, MB (desperdício)', lambda r: number(field(r, 'bytes_cancelados') / 1e6, 2)),
                ('vídeo sem trecho identificado, MB', lambda r: number(field(r, 'bytes_sem_faixa') / 1e6, 2)),
                ('pedidos / cancelados pela página / recusados pelo servidor', lambda r: f"{number(field(r, 'pedidos'), 1)} / {number(field(r, 'pedidos_cancelados'), 1)} / {number(field(r, 'pedidos_recusados'), 1)}"),
                ('mesmo bloco pedido após cancelar / após receber', lambda r: f"{number(field(r, 'repetidos_apos_cancelar'), 1)} / {number(field(r, 'repetidos_apos_receber'), 1)}"))]
    if any(result['sessao_longa'].values()):
        text += ['', '## Sessão longa', '', '| Versão | Ciclos | Heap inicial → final (MiB) | Nós DOM | Vídeo na memória (s, máx.) |', '|---|---:|---:|---:|---:|']
        for label, run in result['sessao_longa'].items():
            if run and run['amostras']:
                a = run['amostras']
                text.append(f"| {label} | {a[-1]['ciclos']} | {number(a[0]['heap_mib'], 1)} → {number(a[-1]['heap_mib'], 1)} | {number(a[0]['nos'])} → {number(a[-1]['nos'])} | {max(r['video_s'] for r in a)} |")
    if result['cobertura']:
        text += ['', '## Gravação durante as rodadas', '', '| Versão | Cobertura mínima entre as quadras |', '|---|---:|']
        text += [f'| {label} | {number(min(values), 1)} % |' for label, values in result['cobertura'].items()]
    text += ['', 'Três valores separados por barra são p50 / p95 / p99. “—”: não existe nesta versão ou não foi possível medir nesta máquina.',
             'Situação INCONCLUSIVO: passou do limite, mas a diferença não supera a variação entre rodadas da mesma versão (ou só houve uma rodada, ou a referência também falhou). Não é aprovação: repita com mais rodadas.', '']
    return '\n'.join(text)


# --- run -------------------------------------------------------------------------------

def tabulate(cells, labels):
    """One row per version and load, joining the rounds."""
    groups = defaultdict(list)
    for cell in cells:
        groups[cell['versao'], cell['usuarios'], cell['cache']].append(cell)
    return {label: {(users, state): merged(found) for (name, users, state), found in groups.items() if name == label} for label in labels}


def unsettled(baseline, version, rows, cells, scenario):
    """Loads worth another round, with the reasons: past a target, inconclusive or
    with more HTTP failures than the reference.

    In the original scenario the extra traffic is already explained by the block of
    the handle and is the same in every round, so it is reported but not repeated."""
    found = {}
    for load in rows[version]:
        if load not in rows[baseline]:
            continue
        reasons = [name for name, _, _, state in verdicts(baseline, version, {k: {load: rows[k][load]} for k in (baseline, version)})
                   if state in ('FORA', 'INCONCLUSIVO') and not (scenario == 'original' and name.startswith('Tráfego'))]
        failures = {k: sum(sum(c['falhas'].values()) + c['servidor']['vaapi_fallbacks'] for c in cells if (c['versao'], c['usuarios'], c['cache']) == (k, *load)) for k in (baseline, version)}
        if failures[version] > failures[baseline]:
            reasons.append('Falhas HTTP ou da GPU')
        if reasons:
            found[load] = reasons
    return found


def repetition(args):
    """What an earlier report leaves to confirm: (report, loads to run, note)."""
    before = json.loads((args.repeat_of / 'resultado.json').read_text())
    labels = [v['label'] for v in before['versoes']]
    pair, cells = (labels[0], labels[-1]), before['celulas']
    reasons = unsettled(*pair, tabulate(cells, labels), cells, before['parametros']['scenario'])
    if not reasons:
        return before, set(), {'repetir': {}, 'motivo': 'nada a repetir'}
    named = {f'{users} pessoas, cache {state}': why for (users, state), why in sorted(reasons.items())}
    # The cache is only warm after the cold pass of the same session.
    loads = set(reasons) | {(users, 'frio') for users, state in reasons if state == 'quente'}
    seconds = 1.15 * sum(c['duracao_s'] for c in cells if c['versao'] in pair and (c['usuarios'], c['cache']) in loads) + 2 * (100 + args.pause) + 60
    if args.finish_by and time.time() + seconds > args.finish_by:
        return before, set(), {'repetir': named, 'motivo': f'sem tempo antes do prazo (precisaria de cerca de {seconds / 60:.0f} min)'}
    return before, loads, {'repetir': named, 'motivo': 'repetido'}


async def run(args, work):
    before, loads = None, {(users, state) for users in args.users for state in args.cache} - set(args.skip)
    if args.repeat_of:
        before, loads, note = repetition(args)
        (args.report / 'repeticao.json').write_text(json.dumps(note, ensure_ascii=False, indent=1))
        print('Repetição:', note['motivo'], json.dumps(note['repetir'], ensure_ascii=False), flush=True)
        if not loads:
            return False
        args.version = [args.version[0], args.version[-1]]
    result = {'inicio': datetime.now(UTC).isoformat(timespec='seconds'), 'maquina': f'{os.cpu_count()} núcleos, encoder {args.encoder}, rede {args.network}, CPU do celular ÷{args.cpu_slowdown:g}' + (', um só endereço público' if args.shared_ip else '') + (f', entrega rápida simulada de {args.fast_delivery_mbps} Mbps' if args.fast_delivery_mbps else ''),
              'alcance': args.scope, 'parametros': {k: v for k, v in vars(args).items() if k not in ('report', 'chromium', 'repeat_of')} , 'celulas': [], 'sessao_longa': {}, 'recuperacao': {}, 'cobertura': defaultdict(list)}
    versions = [export(label, revision, settings, work) for label, revision, settings in args.version]
    result['versoes'] = [{k: v for k, v in version.items() if k != 'tree'} for version in versions]
    first = 0
    if before:
        first = max(c['rodada'] for c in before['celulas'])
        result |= {'celulas': before['celulas'], 'versoes': before['versoes'], 'cobertura': defaultdict(list, before['cobertura'])}
    clip, minute = source_media(work, args)
    async with async_playwright() as pw:
        for turn in range(first + args.round - 1, first + args.round - 1 + args.rounds):
            # Alternate who goes first, so heat and page cache favour nobody.
            for version in versions if turn % 2 == 0 else reversed(versions):
                label = version['label']
                log = args.report / 'logs' / label
                log.mkdir(parents=True, exist_ok=True)
                storage = work / f'dados-{label}-{turn}'
                storage.mkdir()
                seeded = seed(storage, minute)
                with exclusive_bucket(test_environment(R2_ENV)) if args.r2_test else nullcontext(), services(version, storage, clip, args, log, {'BENCH_PREPARED': {'preparado': 'tudo', 'parcial': 'metade'}[args.cache[0]], 'BENCH_SEED': seeded.isoformat()} if args.cache[0] in ('preparado', 'parcial') else None) as service:
                    (storage / 'previews' / 'api').mkdir(parents=True, exist_ok=True)
                    if args.browser:
                        # Only the pages run elsewhere; their requests come back through this connection.
                        browser = await pw.chromium.connect(args.browser, expose_network='<loopback>')
                    else:
                        browser = await pw.chromium.launch(executable_path=args.chromium)
                    try:
                        if args.overload:
                            result['recuperacao'][label] = await overload(browser, pw, service, storage, version, seeded, args, log)
                            (args.report / 'recuperacao.json').write_text(json.dumps(result['recuperacao'], ensure_ascii=False, indent=1))
                            print(json.dumps({k: v for k, v in result['recuperacao'][label].items() if k not in ('host', 'servidor', 'linha_do_tempo', 'etapas')}, ensure_ascii=False), flush=True)
                        for step, users in enumerate(args.users if not args.overload else ()):
                            for state in (s for s in args.cache if (users, s) in loads):
                                cell = await measure(browser, pw, service, storage, version, seeded, users, 60 + step * 560, args, log)
                                cell |= {'versao': label, 'cache': state, 'rodada': turn + 1}
                                result['celulas'].append(cell)
                                (args.report / 'parcial.json').write_text(json.dumps(result['celulas'], ensure_ascii=False))
                                print(f"{label} rodada {turn + 1}: {users} usuário(s), {state}, {cell['duracao_s']} s, {len(cell['erros'])} erro(s)", flush=True)
                                if cell['temperatura_limite']:
                                    raise SystemExit('CPU chegou a 95 °C: teste interrompido; aguarde esfriar.')
                        if args.long_minutes and turn == 0:
                            result['sessao_longa'][label] = await endurance(browser, pw, service, version, seeded, args)
                    finally:
                        await browser.close()
                    if args.recording:
                        elapsed = time.monotonic() - service['started']
                        recorded = {c: v[1] for c, v in base_bench.manifest_stats(storage).items()}
                        # The open file is not in the manifest yet: up to one segment is expected.
                        result['cobertura'][label] += [round(100 * min(1, (recorded[c] - 3600 + 60) / elapsed), 1) for c in COURTS]
                shutil.rmtree(storage)  # synthetic, created above
                await asyncio.sleep(args.pause)
    if args.overload:
        return any(r['erros'] or r['compras_entregues'] < r['compras_pedidas'] for r in result['recuperacao'].values())
    labels = [v['label'] for v in result['versoes']]
    rows = tabulate(result['celulas'], labels)
    result['metas'] = {label: verdicts(labels[0], label, rows) for label in labels[1:]}
    (args.report / 'resultado.json').write_text(json.dumps(result, ensure_ascii=False, indent=1))
    result['_linhas'] = rows
    (args.report / 'relatorio.md').write_text(markdown(result))
    (args.report / 'parcial.json').unlink()
    print((args.report / 'relatorio.md').read_text())
    return any(state == 'FORA' for checks in result['metas'].values() for *_, state in checks)


def version_argument(text):
    label, _, rest = text.partition('=')
    revision, *settings = rest.split(',')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,40}', label) or not revision or revision.startswith('-') or any('=' not in s for s in settings):
        raise argparse.ArgumentTypeError('Use nome=commit[,CONSTANTE=valor]; "." é a pasta atual.')
    return label, revision, dict(s.split('=', 1) for s in settings)


def load_argument(text):
    users, _, state = text.partition(':')
    if not users.isdigit() or state not in ('frio', 'quente'):
        raise argparse.ArgumentTypeError('Use pessoas:cache, por exemplo 8:quente.')
    return int(users), state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', type=version_argument, action='append', help='nome=commit[,SEEK_INTERVAL_MS=100]; a primeira é a referência')
    parser.add_argument('--users', type=int, nargs='+', default=[1, 4, 8, 16])
    parser.add_argument('--rounds', type=int, default=2)
    parser.add_argument('--cache', choices=['frio', 'quente', 'parcial', 'preparado'], nargs='+', default=['frio', 'quente'], help='"frio": só trechos que ninguém preparou; "quente": repete a passagem fria; "preparado": a hora inteira pronta antes; "parcial": minutos alternados prontos')
    parser.add_argument('--orders', type=int, default=0, help='compras em horários fixos, iguais em todas as versões, com download; substitui --buyers')
    parser.add_argument('--orders-every', type=float, default=120, help='segundos entre as compras de --orders')
    parser.add_argument('--no-download', dest='download', action='store_false', help='não baixar os vídeos de --orders: mede só o processamento')
    parser.add_argument('--round', type=int, default=1, help='número da primeira rodada; alterna a ordem das versões')
    parser.add_argument('--overload', action='store_true', help='em vez das visitas: sobe até 16 pessoas, mantém, esvazia e observa a recuperação')
    parser.add_argument('--overload-seconds', type=int, default=300)
    parser.add_argument('--overload-people', type=int, choices=(4, 8, 16), default=16)
    parser.add_argument('--quiet-after', type=int, default=120, help='segundos observados depois da carga de --overload')
    parser.add_argument('--skip', type=load_argument, nargs='+', default=[], help='cargas a pular, por exemplo 8:quente')
    parser.add_argument('--repeat-of', type=Path, help='relatório anterior com os mesmos parâmetros: mede de novo só o que ficou fora ou inconclusivo e junta as rodadas')
    parser.add_argument('--finish-by', type=int, default=0, help='instante (epoch) depois do qual uma repetição não deve começar')
    parser.add_argument('--scenario', choices=['original', 'equivalente'], default='original', help='"equivalente": mesmo resultado para a pessoa em todas as versões')
    parser.add_argument('--encoder', choices=['cpu', 'vaapi', 'vaapi-strict'], default='vaapi')
    parser.add_argument('--size', choices=['1920x1080', '1280x720'], default='1920x1080')
    parser.add_argument('--bitrate-mbps', type=float, default=4)
    parser.add_argument('--network', choices=['livre', '4g', '4g-lento'], default='livre')
    parser.add_argument('--cpu-slowdown', type=float, default=1)
    parser.add_argument('--no-recording', dest='recording', action='store_false', help='sem as quatro câmeras sintéticas (dispensa MediaMTX)')
    parser.add_argument('--no-exports', dest='exports', action='store_false')
    parser.add_argument('--buyers', type=int, default=0, help='compradores em sequência (padrão: um para cada quatro pessoas)')
    parser.add_argument('--export-pause', type=float, default=4, help='segundos entre um vídeo pronto e a compra seguinte do mesmo comprador')
    parser.add_argument('--browser', help='endereço ws:// de um navegador do Playwright em outra máquina, para não medir os navegadores junto com o servidor')
    parser.add_argument('--long-minutes', type=float, default=0)
    parser.add_argument('--pause', type=float, default=20, help='segundos de descanso entre versões')
    parser.add_argument('--shared-ip', action='store_true', help='todos os visitantes no mesmo Wi-Fi (um só endereço público)')
    parser.add_argument('--r2-test', action='store_true', help='R2 real, somente o bucket exclusivo de homologação')
    parser.add_argument('--fast-delivery-mbps', type=int, default=0, help='simula a entrega sem o limite por fluxo da origem (como no R2); não mede o R2')
    parser.add_argument('--scope', default='Resultado válido somente para a máquina em que foi executado.')
    parser.add_argument('--chromium')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.version = args.version or [('referencia', '12f6a5e', {}), ('atual', 'HEAD', {})]
    if args.cache not in (['frio'], ['frio', 'quente'], ['parcial'], ['preparado']):
        parser.error('Use --cache frio, parcial, preparado, ou frio quente nesta ordem: o cache só fica quente depois da primeira passagem.')
    if len({v[0] for v in args.version}) != len(args.version) or not all(1 <= u <= 16 for u in args.users) or len(args.users) > 5 or not 1 <= args.rounds <= 10 or not 1 <= args.round <= 10 or not 0 <= args.orders <= 200:
        parser.error('Nomes repetidos ou parâmetros fora dos limites (1 a 16 usuários).')
    if args.repeat_of and not (args.repeat_of / 'resultado.json').is_file():
        parser.error('A medição anterior não terminou; não há o que repetir.')
    args.report.mkdir(parents=True)
    args.report = args.report.resolve()
    free = shutil.disk_usage(tempfile.gettempdir()).free / 2**30
    if free < 15:
        parser.error(f'Espaço livre insuficiente na pasta temporária: {free:.1f} GiB (mínimo 15).')
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    with tempfile.TemporaryDirectory(prefix='rejogada-comparativo-') as folder:
        return asyncio.run(run(args, Path(folder)))


# Read once and removed from the inherited environment, like the other suites.
R2_ENV = {k: os.environ[k] for k in tuple(os.environ) if k.startswith('ARENA_R2_')} if '--r2-test' in sys.argv else {}
for name in tuple(os.environ):
    if name.startswith(('ARENA_', 'MERCADO_PAGO_', 'MERCADOPAGO_', 'MP_')):
        del os.environ[name]

if __name__ == '__main__':
    if R2_ENV:
        os.environ.update(test_environment(R2_ENV))
    sys.exit(main())
