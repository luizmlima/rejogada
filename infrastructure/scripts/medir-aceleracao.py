#!/usr/bin/env python3
"""Measures each video operation of the product alone, on synthetic video.

Shows which encoder really ran and how much CPU remains outside the GPU. With VAAPI
the same FFmpeg command is repeated decoding on the GPU too, only as a measurement:
the product is not changed. Never reads recordings, orders or credentials.
"""
import argparse
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
for name in tuple(os.environ):
    if name.startswith(('ARENA_', 'MERCADO_PAGO_', 'MERCADOPAGO_', 'MP_')):
        del os.environ[name]
from recorder import benchmark as base_bench
from recorder import catalog
from video_worker import encoding, filmstrip, processor
from video_worker.models import ClipRange


def measured(work):
    before, begun = resource.getrusage(resource.RUSAGE_CHILDREN), time.monotonic()
    work()
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.monotonic() - begun, after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime


def decoding_on_gpu(command):
    """The same command with VAAPI decoding; frames return to memory for the filters."""
    changed = []
    for part in command:
        if part == '-i':
            changed += ['-hwaccel', 'vaapi']
        changed.append(part)
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--encoder', choices=['vaapi', 'vaapi-strict', 'cpu'], default='vaapi')
    parser.add_argument('--repeat', type=int, default=3)
    parser.add_argument('--size', choices=['1920x1080', '1280x720'], default='1920x1080')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    args.report.mkdir(parents=True)

    class Profile:
        encoder, optimized, dual_stream, r2_test, payment_delay = args.encoder, True, False, False, 0
    os.environ.update({k: v for k, v in base_bench.benchmark_environment(Profile, 'rtsp://127.0.0.1:8554/medida').items() if k.startswith('ARENA_')})
    used, commands = [], []
    record, run = encoding._record, subprocess.run

    def noted(result):
        used.append(result)
        record(result)

    def watched(command, *rest, **options):
        if any(x in ('libx264', 'h264_vaapi') for x in command):
            commands.append(list(command))
        return run(command, *rest, **options)
    encoding._record = noted
    rows = []
    with tempfile.TemporaryDirectory(prefix='rejogada-aceleracao-') as folder:
        work = Path(folder)
        clip, minute = work / 'clip.mp4', work / '000000.ts'
        run(base_bench.source_command(clip, 4, args.size, 30), check=True)
        run(['ffmpeg', '-v', 'error', '-nostdin', '-stream_loop', '4', '-i', str(clip), '-t', '60', '-c', 'copy', '-f', 'mpegts', str(minute)], check=True)
        start = datetime(2026, 1, 1, tzinfo=UTC)
        segments = []
        for i in range(2):
            path = work / f'{i:06d}.ts'
            if i:
                os.link(minute, path)
            segments.append(catalog.Segment(path, start + timedelta(minutes=i), start + timedelta(minutes=i + 1)))
        at = lambda a, b: (start + timedelta(seconds=a), start + timedelta(seconds=b))
        pieces = catalog.select_range(segments, *at(45, 75))
        out = work / 'saida.mp4'
        export = lambda ranges, quality: lambda: catalog.export_ranges(segments, ranges, out, delivery_quality=quality)
        operations = [
            ('Prévia, 1ª metade do minuto', lambda: processor.generate_preview(minute, out, clip=ClipRange(0, 30))),
            ('Prévia, 2ª metade do minuto', lambda: processor.generate_preview(minute, out, clip=ClipRange(30, 60))),
            ('Prévia que cruza dois arquivos', lambda: processor.generate_preview_pieces(pieces, out)),
            ('Recorte de 30 s, alta qualidade, início do arquivo', export([at(0, 30)], 'original')),
            ('Recorte de 30 s, alta qualidade, fim do arquivo', export([at(30, 60)], 'original')),
            ('Recorte de 30 s, redes sociais', export([at(0, 30)], 'social')),
            ('Compilado de dois recortes de 15 s', export([at(0, 15), at(60, 75)], 'original')),
            ('Hora completa, por minuto de vídeo', export([at(0, 60)], 'original')),
            ('Faixa de miniaturas', lambda: filmstrip.generate_filmstrip([(minute, x) for x in range(5, 60, 10)], work / 'faixa.webp')),
        ]
        for name, operation in operations:
            used.clear()
            commands.clear()
            subprocess.run = watched  # keeps the commands of the product, unchanged
            try:
                samples = [measured(operation) for _ in range(args.repeat)]
            finally:
                subprocess.run = run
            row = {'operacao': name, 'codificador': sorted(set(used)) or ['CPU, por projeto'], 's': statistics.median(s for s, _ in samples), 'cpu_s': statistics.median(c for _, c in samples)}
            hardware = [c for c in commands[:len(commands) // args.repeat] if 'h264_vaapi' in c]
            if hardware:
                try:
                    variant = [measured(lambda: [run([*decoding_on_gpu(c)[:-1], str(work / 'variante.mp4')], check=True, capture_output=True, timeout=300) for c in hardware]) for _ in range(args.repeat)]
                    same = [measured(lambda: [run([*c[:-1], str(work / 'variante.mp4')], check=True, capture_output=True, timeout=300) for c in hardware]) for _ in range(args.repeat)]
                    row['so_ffmpeg'] = {'s': statistics.median(s for s, _ in same), 'cpu_s': statistics.median(c for _, c in same)}
                    row['decodificando_na_gpu'] = {'s': statistics.median(s for s, _ in variant), 'cpu_s': statistics.median(c for _, c in variant)}
                except subprocess.SubprocessError as error:
                    row['decodificando_na_gpu'] = {'erro': type(error).__name__}
            rows.append(row)
            print(f"{name}: {row['s']:.1f} s", flush=True)
    show = lambda value: '—' if not value else value.get('erro') or f"{value['s']:.1f} / {value['cpu_s']:.1f}"
    text = ['# Aceleração por operação', '', f'Encoder pedido: {args.encoder}. Vídeo sintético {args.size}, 30 quadros por segundo, 4 Mbps, uma operação por vez, mediana de {args.repeat}. Segundos: duração / CPU gasta.', '',
            '| Operação | Codificador usado | Produto | Só o FFmpeg | O mesmo, decodificando na GPU (experimento) |', '|---|---|---:|---:|---:|']
    text += [f"| {r['operacao']} | {', '.join(r['codificador'])} | {show(r)} | {show(r.get('so_ffmpeg'))} | {show(r.get('decodificando_na_gpu'))} |" for r in rows]
    text += ['', '`hardware`: codificado na GPU. `software`: configurado para CPU. `fallback`: a GPU falhou e a CPU refez.', '']
    (args.report / 'resultado.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    (args.report / 'relatorio.md').write_text('\n'.join(text))
    print('\n'.join(text))
    return args.encoder != 'cpu' and any(set(r['codificador']) & {'software', 'fallback', 'failed'} for r in rows)


if __name__ == '__main__':
    sys.exit(main())
