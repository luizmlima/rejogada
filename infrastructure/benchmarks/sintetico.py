"""What every physical measurement shares: synthetic cameras, an isolated environment for
the API under test and readings of the processes. Never uses production settings."""
import csv
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
from urllib.request import Request, urlopen

from recorder.health import COURTS

HZ = os.sysconf('SC_CLK_TCK')
# The homologated profile for a version of any age: the current one ignores the old names,
# because what they chose became the only behaviour.
PROFILE = {
    'ARENA_VIDEO_CONCURRENCY': '2', 'ARENA_EXPORT_WORKERS': '2', 'ARENA_PREVIEW_BITRATE_KBPS': '500',
    'ARENA_CPU_VIDEO_PRESET': 'veryfast', 'ARENA_CPU_VIDEO_THREADS': '2', 'ARENA_PREVIEW_WARM': '1',
    'ARENA_SPECULATIVE_EXPORT': '1', 'ARENA_SPECULATIVE_MAX_RECENT': '32', 'ARENA_PREVIEW_DIAGNOSTICS': '1',
    'ARENA_PREVIEW_MULTIPASS': '0', 'ARENA_PREVIEW_PARALLEL_HITS': '1', 'ARENA_PREVIEW_CANVAS': '854x480',
    'ARENA_VAAPI_PREVIEW_RATE_CONTROL': 'vbr'}


def source_command(path: Path, mbps: float, size: str, fps: int) -> list[str]:
    rate = str(round(mbps * 1000)) + 'k'
    return ['ffmpeg', '-hide_banner', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi',
            '-i', f'testsrc2=size={size}:rate={fps}', '-t', '12', '-an', '-c:v', 'libx264',
            '-preset', 'veryfast', '-threads', '4', '-pix_fmt', 'yuv420p', '-g', str(fps * 2),
            '-keyint_min', str(fps * 2), '-sc_threshold', '0', '-bf', '0', '-b:v', rate,
            '-minrate', rate, '-maxrate', rate, '-bufsize', str(round(mbps * 2000)) + 'k',
            '-x264-params', 'nal-hrd=cbr:force-cfr=1', str(path)]


def publisher_command(path: Path, url: str) -> list[str]:
    # Encoding is deliberately outside the measurement window; publishers only remux.
    return ['ffmpeg', '-hide_banner', '-v', 'warning', '-nostdin', '-re', '-stream_loop', '-1',
            '-i', str(path), '-map', '0:v:0', '-an', '-c:v', 'copy', '-f', 'rtsp',
            '-rtsp_transport', 'tcp', url]


def isolated(encoder):
    """The profile and nothing else: no mount, camera address or credential of production."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith(('ARENA_', 'MERCADO_PAGO_', 'MERCADOPAGO_', 'MP_'))}
    return clean | PROFILE | {'ARENA_VIDEO_ENCODER': encoder}


def stage_metrics(log):
    result = {'render': [], 'upload': []}
    for line in log.splitlines():
        for label, prefix in [('render','Render metric: '), ('upload','Upload metric: ')]:
            if prefix in line:
                try:
                    result[label].append(json.loads(line.split(prefix,1)[1]))
                except ValueError:
                    continue
    return result


def process_snapshot():
    result = {}
    for p in Path('/proc').iterdir():
        if not p.name.isdecimal():
            continue
        try:
            fields = (p / 'stat').read_text().rsplit(')', 1)[1].split()
            # Includes CPU of reaped children; active descendants are added separately.
            result[int(p.name)] = (int(fields[1]), sum(int(fields[i]) for i in (11, 12, 13, 14)))
        except (OSError, ValueError, IndexError):
            continue
    return result


def tree_ticks(snapshot, roots):
    family = set(roots) & snapshot.keys()
    while True:
        new = family | {pid for pid, (parent, _) in snapshot.items() if parent in family}
        if new == family:
            return sum(snapshot[p][1] for p in family)
        family = new


def manifest_stats(storage):
    result = {}
    for court in COURTS:
        count, seconds = 0, 0.0
        for path in (storage / 'recordings' / court).glob('*/*/segments.csv'):
            try:
                with path.open(newline='') as f:
                    for row in csv.reader(f):
                        if len(row) != 3:
                            continue  # possible concurrent incomplete write
                        try:
                            a, b = float(row[1]), float(row[2])
                            if 0 <= a < b and (path.parent / row[0]).is_file() and (path.parent / row[0]).stat().st_size > 0:
                                count += 1
                                seconds += b - a
                        except ValueError:
                            continue
            except OSError:
                continue
        result[court] = (count, round(seconds, 2))
    return result


def api(base, path, body=None, token=None, timeout=120):
    headers = ({'Content-Type': 'application/json'} if body is not None else {}) | ({'X-Order-Token': token} if token else {})
    request = Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)


def stop_process(proc, group=False):
    if proc.poll() is not None:
        return
    try:
        if group:
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            proc.send_signal(signal.SIGINT)
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        if group:
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
        proc.wait()
    except ProcessLookupError:
        pass


def reserve_api_socket(port):
    """Reserve a loopback-only listening socket until the API inherits it."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(('127.0.0.1', port))
        sock.listen(128)
        return sock
    except BaseException:
        sock.close()
        raise
