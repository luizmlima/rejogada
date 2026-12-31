#!/usr/bin/env python3
"""Short measurements (about 5 minutes) of what limits this machine, on synthetic video.

  - how many previews per minute, one or two at a time;
  - what a preview costs in each half of a file and across two files, and what one
    reading for two blocks saves (ARENA_PREVIEW_PAIR=1);
  - speed, power and heat of the processor and use of the GPU meanwhile.

Everything is repeated in rounds, alternating the order, so heat favours nobody.

Reads only /sys and /proc, changes no setting, and never touches recordings or orders.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
for name in tuple(os.environ):
    if name.startswith(('ARENA_', 'MERCADO_PAGO_', 'MERCADOPAGO_', 'MP_')):
        del os.environ[name]
from recorder import benchmark as base_bench
from recorder.host import cpu_temperature_c
from recorder.intel_gpu import GpuSampler
from video_worker import encoding, processor
from video_worker.models import ClipRange

CPU = Path('/sys/devices/system/cpu')
POWER = Path('/sys/class/powercap/intel-rapl:0')


def text(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def profile():
    """The energy settings in force. Absent files are shown as unknown."""
    first = CPU / 'cpu0/cpufreq'
    found = {'driver': text(first / 'scaling_driver'), 'governor': text(first / 'scaling_governor'), 'epp': text(first / 'energy_performance_preference'),
             'minimo_mhz': text(first / 'scaling_min_freq'), 'maximo_mhz': text(first / 'scaling_max_freq'), 'maximo_do_processador_mhz': text(first / 'cpuinfo_max_freq'),
             'pstate': text(CPU / 'intel_pstate/status'), 'sem_turbo': text(CPU / 'intel_pstate/no_turbo'), 'perfil_da_plataforma': text('/sys/firmware/acpi/platform_profile')}
    for key in ('minimo_mhz', 'maximo_mhz', 'maximo_do_processador_mhz'):
        found[key] = found[key] and int(found[key]) // 1000
    for index in (0, 1):
        name, limit = text(POWER / f'constraint_{index}_name'), text(POWER / f'constraint_{index}_power_limit_uw')
        if name and limit:
            found[f'limite_{name}_w'] = int(limit) / 1e6
    return found


class Watch(threading.Thread):
    """Speed and heat every half second; power needs permission to read energy_uj."""

    def __init__(self):
        super().__init__(daemon=True)
        self.over, self.mhz, self.heat = threading.Event(), [], []
        self.energy, self.begun = text(POWER / 'energy_uj'), time.monotonic()
        self.slowed = self.throttled()
        self.sampler, self.gpu, self.last = GpuSampler(), [], None

    @staticmethod
    def throttled():
        values = [int(v) for p in CPU.glob('cpu[0-9]*/thermal_throttle/package_throttle_total_time_ms') if (v := text(p))]
        return max(values) if values else None

    def run(self):
        while not self.over.wait(.5):
            now = time.monotonic(), self.sampler.read(base_bench.process_snapshot(), [os.getpid()])
            if self.last:
                self.gpu.append(GpuSampler.rates(self.last[1], now[1], now[0] - self.last[0]))
            self.last = now
            speeds = [int(v) / 1000 for p in CPU.glob('cpu[0-9]*/cpufreq/scaling_cur_freq') if (v := text(p))]
            if speeds:
                self.mhz.append(max(speeds))
            if (heat := cpu_temperature_c()) is not None:
                self.heat.append(heat)

    def finish(self):
        self.over.set()
        self.join()
        energy, slowed = text(POWER / 'energy_uj'), self.throttled()
        spent = int(energy) - int(self.energy) if energy and self.energy else None
        engine = lambda name: statistics.mean(v) if (v := [g[name] for g in self.gpu if g[name] is not None]) else None
        return {'gpu_video_pct': engine('gpu_video_pct'), 'gpu_ocupada_pct': engine('gpu_ocupada_pct'), 'mhz': statistics.mean(self.mhz) if self.mhz else None, 'c_max': max(self.heat, default=None),
                'w': spent / 1e6 / (time.monotonic() - self.begun) if spent and spent > 0 else None,
                'reduzida_por_calor_ms': None if slowed is None else slowed - self.slowed}


def measured(work):
    before, begun, watch = resource.getrusage(resource.RUSAGE_CHILDREN), time.monotonic(), Watch()
    watch.start()
    work()
    seconds, after = time.monotonic() - begun, resource.getrusage(resource.RUSAGE_CHILDREN)
    return {'s': seconds, 'cpu_s': after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime, **watch.finish()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--encoder', choices=['vaapi', 'cpu'], default='vaapi')
    parser.add_argument('--batch', type=int, default=8, help='prévias em cada medição de vazão')
    parser.add_argument('--rounds', type=int, choices=range(1, 6), default=3)
    parser.add_argument('--label', default='', help='nome desta medição, por exemplo o perfil de energia em uso')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)

    class Profile:
        encoder, optimized, dual_stream, r2_test, payment_delay = args.encoder, True, False, False, 0
    os.environ.update({k: v for k, v in base_bench.benchmark_environment(Profile, 'rtsp://127.0.0.1:8554/medida').items() if k.startswith('ARENA_')})
    rows = []
    with tempfile.TemporaryDirectory(prefix='rejogada-capacidade-') as folder:
        work = Path(folder)
        clip, minute = work / 'clip.mp4', work / 'minuto.ts'
        subprocess.run(base_bench.source_command(clip, 4, '1920x1080', 30), check=True)
        subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-stream_loop', '4', '-i', str(clip), '-t', '60', '-c', 'copy', '-f', 'mpegts', str(minute)], check=True)
        piece = lambda a, b: SimpleNamespace(segment=SimpleNamespace(path=minute), start=a, end=b)
        second = work / 'seguinte.ts'
        second.write_bytes(minute.read_bytes())
        other = lambda a, b: SimpleNamespace(segment=SimpleNamespace(path=second), start=a, end=b)
        half = lambda n, out: processor.generate_preview(minute, work / out, clip=ClipRange(30 * (n % 2), 30 * (n % 2) + 30))

        def pair(first):
            """Two neighbours in one reading, the first one beginning at this second of the file."""
            blocks = [[piece(first, first + 30)], [piece(first + 30, 60)] + ([other(0, first)] if first else [])]
            processor.generate_preview_pair(blocks, [work / 'x.mp4', work / 'y.mp4'])

        def many(lanes):
            with ThreadPoolExecutor(lanes) as pool:
                list(pool.map(lambda n: half(n, f'v{n}.mp4'), range(args.batch)))
        half(0, 'aquecimento.mp4')
        operations = (
                ('Prévia, 1ª metade do arquivo', lambda: half(0, 'a.mp4'), 1),
                ('Prévia, 2ª metade do arquivo', lambda: half(1, 'b.mp4'), 1),
                ('Prévia que cruza dois arquivos', lambda: processor.generate_preview_pieces([piece(45, 60), other(0, 15)], work / 'c.mp4'), 1),
                ('Par: as duas metades do arquivo', lambda: pair(0), 2),
                ('Par: blocos que cruzam o arquivo', lambda: pair(15), 2),
                (f'{args.batch} prévias, uma por vez', lambda: many(1), args.batch),
                (f'{args.batch} prévias, duas por vez', lambda: many(2), args.batch))
        found = {name: [] for name, *_ in operations}
        for turn in range(args.rounds):
            for name, operation, _ in operations if turn % 2 == 0 else reversed(operations):
                found[name].append(measured(operation))
            (args.report / 'parcial.json').write_text(json.dumps({'operacoes': found}, ensure_ascii=False))
        for name, _, videos in operations:
            samples = found[name]
            row = {'operacao': name, 'videos': videos, **{k: None if any(s[k] is None for s in samples) else statistics.median(s[k] for s in samples) for k in samples[0]}, 'rodadas_s': [round(s['s'], 2) for s in samples]}
            rows.append(row)
            print(f"{name}: {row['s']:.1f} s", flush=True)
    show = lambda v, digits=1: '—' if v is None else f'{v:.{digits}f}'.replace('.', ',')
    settings, encoder = profile(), encoding.encoder_status()
    lines = [f'# Capacidade de preparo{": " + args.label if args.label else ""}', '', f"Encoder {args.encoder}; {encoder['hardware']} na GPU, {encoder['software']} na CPU, {encoder['fallback']} refeitas na CPU. Mediana de {args.rounds} rodada(s). Vídeo sintético 1080p30, 4 Mbps, sem gravação nem visitantes ao mesmo tempo.", '',
             '| Operação | Duração (s) | Menor a maior (s) | CPU gasta por vídeo (s) | Vídeos por minuto | Motor de vídeo (%) | GPU fora do repouso (%) | MHz (núcleo mais rápido) | W | °C máx. | Reduzida por calor (ms) |', '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    lines += [f"| {r['operacao']} | {show(r['s'])} | {show(min(r['rodadas_s']))} a {show(max(r['rodadas_s']))} | {show(r['cpu_s'] / r['videos'])} | {show(60 * r['videos'] / r['s'])} | {show(r['gpu_video_pct'], 0)} | {show(r['gpu_ocupada_pct'], 0)} | {show(r['mhz'], 0)} | {show(r['w'])} | {show(r['c_max'], 0)} | {show(r['reduzida_por_calor_ms'], 0)} |" for r in rows]
    lines += ['', '## Energia', '', *(f'- {k}: {"desconhecido" if v is None else v}' for k, v in settings.items()), '',
              'Quatro quadras gravando fecham 8 blocos de 30 s por minuto: abaixo disso, o preparo antecipado não acompanha.', '']
    (args.report / 'resultado.json').write_text(json.dumps({'medicao': args.label, 'operacoes': rows, 'energia': settings, 'codificador': encoder}, ensure_ascii=False, indent=1))
    (args.report / 'relatorio.md').write_text('\n'.join(lines))
    print('\n'.join(lines))
    return bool(args.encoder == 'vaapi' and (encoder['fallback'] or encoder['software']))


if __name__ == '__main__':
    sys.exit(main())
