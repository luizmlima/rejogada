#!/usr/bin/env python3
"""What following a match being recorded costs: four courts recording, 1, 5, 10 and 20 visitors.

Synthetic cameras go through the recorder's own command (same files, same minute), only the
input changes: a file at real speed instead of RTSP. Each visitor opens the list of one
court, watches the same blocks of the hour being recorded and, in "depois", looks at the
list again exactly as the site does. "antes" is the same visitor without those looks. The server is the
same in both: what is measured is the difference the looks make. R2 is a stand-in that only
counts. Never uses production folders, settings or credentials.

  python infrastructure/benchmarks/andamento.py --clientes 20 --modo depois --segundos 130 --saida x.json
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
from math import ceil
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'infrastructure' / 'benchmarks')]
import sintetico  # noqa: E402
from recorder.continuous import COURTS, ffmpeg_command, new_session  # noqa: E402

LOOK = 60  # frontend/src/timeline.mjs


def source(path, seconds=60):
    subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=30', '-t', str(seconds),
                    '-an', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-g', '60', '-bf', '0', '-b:v', '4M', '-maxrate', '4M',
                    '-bufsize', '8M', '-f', 'mpegts', str(path)], check=True, timeout=120)


def history(storage, minute, days):
    """Seven days of evenings already recorded, so that each list costs what it costs in
    the arena. Older than 48 hours, so that preparing them does not hide the difference
    being measured. The files are links to one minute: only the manifests are read."""
    now = datetime.now(UTC)
    for court in COURTS:
        for day in range(1, days + 1):
            begun = now - timedelta(days=day + 2)
            folder = storage / 'recordings' / court / begun.date().isoformat() / f'{begun:%Y%m%dT%H%M%S.%fZ}-{day:08x}'
            folder.mkdir(parents=True)
            for i in range(420):
                os.link(minute, folder / f'{i:06d}.ts')
            (folder / 'segments.csv').write_text(''.join(f'{i:06d}.ts,{i * 60}.000000,{(i + 1) * 60}.000000\n' for i in range(420)))


def record(storage, file, court):
    session = new_session(storage / 'recordings', court)
    command = ffmpeg_command('CAMERA', session, 60)
    at = command.index('-rtsp_transport')
    command[at:command.index('CAMERA') + 1] = ['-re', '-stream_loop', '-1', '-i', str(file)]
    return session, subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Visitor:
    def __init__(self, base, number, follow, until):
        self.base, self.court, self.follow, self.until = base, COURTS[number % 4], follow, until
        self.headers = {'CF-Connecting-IP': f'10.0.0.{number + 1}'}
        self.lists, self.bytes, self.video, self.blocks, self.failures, self.delays, self.times = 0, 0, 0, 0, [], [], []
        self.end, self.looked = 0, 0

    def get(self, path, body=None):
        request = Request(self.base + path, data=json.dumps(body).encode() if body else None,
                          headers=self.headers | ({'Content-Type': 'application/json'} if body else {}))
        with urlopen(request, timeout=60) as answer:
            return answer.read()

    def look(self, first=False):
        self.looked = begun = time.time()
        try:
            data = self.get(f'/api/courts/{self.court}/recordings?compact=true')
        except (HTTPError, OSError) as exc:
            self.failures.append(str(exc))
            return
        self.times.append(time.time() - begun)
        self.lists, self.bytes = self.lists + 1, self.bytes + len(data)
        last = json.loads(data)['segments'][-1]
        begun, end = (datetime.fromisoformat(last[k]).timestamp() for k in ('start', 'end'))
        if first:  # the site asks for blocks of 30 seconds counted from the start of the recording
            self.grid, self.known = ceil(begun), int((end - ceil(begun)) // 30)
        if end > self.end and not first:
            # The end of the minute has just become available; its beginning is a minute older.
            self.delays.append(time.time() - end)
        self.end = max(self.end, end)

    def watch(self):
        """What was recorded when the page was opened, at playing speed."""
        start = datetime.fromtimestamp(self.grid + self.blocks % self.known * 30, UTC)
        try:
            answer = json.loads(self.get(f'/api/courts/{self.court}/preview', {'start': start.isoformat(), 'end': (start + timedelta(seconds=30)).isoformat()}))
            self.video += len(self.get(answer['local_url'] if 'local_url' in answer else answer['url']))
        except (HTTPError, OSError) as exc:
            self.failures.append(f'video {exc}')
        self.blocks += 1

    def run(self, wait):
        time.sleep(wait)
        self.look(first=True)
        blocks = time.time()
        while time.time() < self.until:
            now = time.time()
            if self.follow and now >= self.looked + LOOK:
                self.look()
            if now >= blocks:
                self.watch()
                blocks = now + 30
            time.sleep(.5)


def memory(pid):
    return next(int(line.split()[1]) / 1024 for line in Path(f'/proc/{pid}/status').read_text().splitlines() if line.startswith('VmRSS'))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--clientes', type=int, required=True)
    parser.add_argument('--modo', choices=['antes', 'depois'], required=True)
    parser.add_argument('--segundos', type=int, default=130)
    parser.add_argument('--dias', type=int, default=7)
    parser.add_argument('--saida', type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='rejogada-andamento-') as tmp:
        storage, dist, minute = Path(tmp) / 'storage', Path(tmp) / 'dist', Path(tmp) / 'minuto.ts'
        storage.mkdir()
        shutil.copytree(ROOT / 'frontend' / 'dist', dist)
        source(minute)
        history(storage, minute, args.dias)
        cameras = {court: record(storage, minute, court) for court in COURTS}
        sock = sintetico.reserve_api_socket(0)
        base = f'http://127.0.0.1:{sock.getsockname()[1]}'
        log = (Path(tmp) / 'api.log').open('w+')
        environment = sintetico.isolated('cpu') | {'BENCH_R2': 'conta', 'ARENA_TRUST_CLOUDFLARE': '1', 'ARENA_MEDIA_TOTAL_MBPS': '28', 'ARENA_PREVIEW_LANES': '2'}  # encoding is the same in both modes
        code = (ROOT / 'infrastructure' / 'benchmarks' / 'servidor_medido.py').read_text()
        server = subprocess.Popen([sys.executable, '-c', code, str(dist), str(storage), str(sock.fileno())], cwd=ROOT, env=environment,
                                  pass_fds=[sock.fileno()], stdout=log, stderr=log)
        try:
            # Two closed minutes: the first needs the second to be confirmed.
            while min(count for count, _ in sintetico.manifest_stats(storage).values()) < args.dias * 420 + 2:
                time.sleep(1)
            until = time.time() + args.segundos
            visitors = [Visitor(base, n, args.modo == 'depois', until) for n in range(args.clientes)]
            size = lambda: sum(f.stat().st_size for f in (storage / 'previews').rglob('*') if f.is_file()) if (storage / 'previews').exists() else 0
            snapshot, disk = sintetico.process_snapshot(), size()
            begin = {'api': sintetico.tree_ticks(snapshot, {server.pid}), 'rec': sintetico.tree_ticks(snapshot, {c.pid for _, c in cameras.values()}),
                     'own': Path(f'/proc/{server.pid}/stat').read_text().rsplit(')', 1)[1].split()[11:13]}
            peak, stop = [memory(server.pid)], threading.Event()

            def sample():
                while not stop.wait(1):
                    peak.append(memory(server.pid))
            threading.Thread(target=sample, daemon=True).start()
            with ThreadPoolExecutor(args.clientes) as pool:
                for job in [pool.submit(v.run, 20 * i / args.clientes) for i, v in enumerate(visitors)]:
                    job.result()
            stop.set()
            snapshot = sintetico.process_snapshot()
            own = Path(f'/proc/{server.pid}/stat').read_text().rsplit(')', 1)[1].split()[11:13]
            seconds = lambda ticks: round(ticks / sintetico.HZ, 2)
            log.flush()
            text = (Path(tmp) / 'api.log').read_text()
            args.saida.with_suffix('.log').write_text(text)
            delays = sorted(d for v in visitors for d in v.delays)
            times = sorted(t for v in visitors for t in v.times)
            manifests = sintetico.manifest_stats(storage)
            result = {'clientes': args.clientes, 'modo': args.modo, 'segundos': args.segundos,
                      'cpu_servidor_s': seconds(sum(map(int, own)) - sum(map(int, begin['own']))),
                      'cpu_servidor_e_ffmpeg_s': seconds(sintetico.tree_ticks(snapshot, {server.pid}) - begin['api']),
                      'cpu_gravacao_s': seconds(sintetico.tree_ticks(snapshot, {c.pid for _, c in cameras.values()}) - begin['rec']),
                      'memoria_max_mib': round(max(peak), 1), 'listas': sum(v.lists for v in visitors), 'listas_bytes': sum(v.bytes for v in visitors),
                      'video_bytes': sum(v.video for v in visitors), 'previas_disco_bytes': size() - disk,
                      'r2_envios': text.count('R2 stand-in upload'), 'codificacoes': text.count('Encode metric'),
                      'lista_ms_mediana': round(1000 * times[len(times) // 2], 1), 'lista_ms_max': round(1000 * times[-1], 1),
                      'atraso_fim_do_minuto_s': {'mediana': round(delays[len(delays) // 2], 1), 'max': round(delays[-1], 1)} if delays else None,
                      'falhas': [f for v in visitors for f in v.failures],
                      'gravacao_segundos': {court: round(total - args.dias * 420 * 60, 1) for court, (_, total) in manifests.items()},
                      'cameras_ativas': sum(c.poll() is None for _, c in cameras.values())}
        finally:
            sintetico.stop_process(server)
            for _, camera in cameras.values():
                sintetico.stop_process(camera)
            log.close()
            sock.close()
    args.saida.write_text(json.dumps(result, indent=1, ensure_ascii=False) + '\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
