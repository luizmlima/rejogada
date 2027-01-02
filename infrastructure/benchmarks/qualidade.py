#!/usr/bin/env python3
"""Short comparison of compression levels for purchased videos in high quality.

One synthetic 12 s clip (court, four players, fast ball, sensor noise), recorded like a
camera, goes through the real export once per
level; sizes are shown for 30 s. Nothing is read from or written to the
storage of the arena, and the configuration in use is not changed.

  --encoder vaapi     the GPU of the server, without falling back to the CPU
  --encoder cpu       what the customer receives when the GPU fails
  --encoder simulado  x264 with constant QP: only the proportion between levels is useful

Similarity (SSIM, PSNR) is measured against a lossless export of the same clip.
"""
import argparse
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from infrastructure.benchmarks.sintetico import isolated
import recorder.catalog as catalog
from video_worker import probe_video

SCENES = {'dia': (0.0, 5), 'noite': (-0.28, 12)}  # brightness, sensor noise
START = datetime(2027, 1, 1, tzinfo=UTC)


def ffmpeg(*args):
    return subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-y', *args], check=True, capture_output=True, text=True, timeout=300).stderr


def camera(path, scene, seconds, mbps):
    light, noise = SCENES[scene]
    people = [('0xd8e04a', 340, 420, 210, 2.3), ('0xe8e8e8', 1250, 400, 260, 1.9), ('0x2b4fb0', 420, 640, 330, 1.4), ('0xb03030', 1150, 660, 300, 1.7)]
    inputs = ['-f', 'lavfi', '-i', 'color=0x2f6b4f:s=1920x1080:r=1:d=1']
    graph = ['[0]noise=alls=26:allf=p,gblur=1.2,drawbox=160:260:1600:760:white:6,drawbox=160:560:1600:5:white:fill,drawbox=957:260:5:760:white:fill,'
             'drawgrid=w=24:h=24:t=1:c=white@0.10,loop=-1:1:0,fps=30[b0]']
    for i, (color, x, y, reach, speed) in enumerate(people):
        inputs += ['-f', 'lavfi', '-i', f'color={color}:s=54x150:r=30']
        graph.append(f"[{i+1}]noise=alls=20:allf=p,drawbox=0:0:54:38:0x9a6a4a:fill,drawbox=0:90:54:60:0x222222:fill[p{i}]")
        graph.append(f"[b{i}][p{i}]overlay=x='{x}+{reach}*sin(t*{speed})':y='{y}+70*sin(t*{speed*1.7:.2f})'[b{i+1}]")
    inputs += ['-f', 'lavfi', '-i', 'color=0xd9f03c:s=12x12:r=30']
    graph.append(f"[b4][5]overlay=x='960+760*sin(t*3.1)':y='520-260*abs(sin(t*4.7))',eq=brightness={light},noise=alls={noise}:allf=t,format=yuv420p[v]")
    ffmpeg('-v', 'error', *inputs, '-filter_complex', ';'.join(graph), '-map', '[v]', '-t', str(seconds), '-c:v', 'libx264', '-preset', 'veryfast',
           '-b:v', f'{mbps}M', '-maxrate', f'{mbps}M', '-bufsize', f'{2*mbps}M', '-g', '60', '-bf', '0', '-f', 'mpegts', str(path))


def replaced(**options):
    """The real export command with only the rate control exchanged, always on the CPU."""
    def command(args, _encoder, **_):
        cmd = list(args)
        at = cmd.index('-crf')
        cmd[at:at + 2] = options['rate']
        cmd[cmd.index('-preset') + 1] = options['preset']
        return tuple(cmd)
    return patch.object(catalog, 'h264_command', command)


def export(source, target, seconds):
    before, begun = resource.getrusage(resource.RUSAGE_CHILDREN), time.monotonic()
    segment = catalog.Segment(source, START, START + timedelta(seconds=seconds))
    catalog.export_ranges([segment], [(START, segment.end)], target, delivery_quality='original')
    elapsed, after = time.monotonic() - begun, resource.getrusage(resource.RUSAGE_CHILDREN)
    return elapsed, after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime


def similarity(video, reference):
    text = ffmpeg('-i', str(video), '-i', str(reference), '-lavfi', '[0:v]split[a][b];[1:v]split[c][d];[a][c]ssim;[b][d]psnr', '-f', 'null', '-')
    return float(re.search(r'All:([\d.]+)', text)[1]), float(re.search(r'average:([\d.]+)', text)[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--encoder', choices=('vaapi', 'cpu', 'simulado'), default='vaapi')
    parser.add_argument('--qp', type=int, nargs='+', default=[24, 26, 28, 30])
    parser.add_argument('--scene', choices=SCENES, nargs='+', default=list(SCENES))
    parser.add_argument('--seconds', type=int, default=12)
    parser.add_argument('--camera-mbps', type=int, default=4)
    parser.add_argument('--report', type=Path, required=True, help='new directory for the table and the pictures')
    args = parser.parse_args()
    args.report.mkdir(parents=True)
    environment = isolated({'vaapi': 'vaapi-strict'}.get(args.encoder, 'cpu'))
    if device := os.environ.get('ARENA_VAAPI_DEVICE'):
        environment['ARENA_VAAPI_DEVICE'] = device
    os.environ.clear(); os.environ.update(environment)
    rows = []
    with tempfile.TemporaryDirectory(prefix='rejogada-qualidade-') as tmp:
        work = Path(tmp)
        for scene in args.scene:
            source, reference = work / f'{scene}.ts', work / f'{scene}-ref.mp4'
            camera(source, scene, args.seconds, args.camera_mbps)
            with patch.dict(os.environ, ARENA_VIDEO_ENCODER='cpu'), replaced(rate=['-qp', '0'], preset='ultrafast'):
                export(source, reference, args.seconds)
            print(f'\n{scene}: câmera sintética com {source.stat().st_size / 1e6:.1f} MB\n  QP   MB/30 s   Mbps  tempo s  CPU s    SSIM   PSNR', flush=True)
            for qp in args.qp:
                os.environ['ARENA_VAAPI_QP'] = str(qp)
                target = args.report / f'{scene}-qp{qp}.mp4'
                if args.encoder == 'simulado':
                    with replaced(rate=['-qp', str(qp), '-bf', '2', '-threads', '2'], preset='veryfast'):
                        elapsed, cpu = export(source, target, args.seconds)
                else:
                    elapsed, cpu = export(source, target, args.seconds)
                info, size = probe_video(target), target.stat().st_size
                ssim, psnr = similarity(target, reference)
                row = {'cena': scene, 'qp': qp, 'mb_30s': round(size / args.seconds * 30 / 1e6, 1), 'mbps': round(size * 8 / info.duration / 1e6, 2),
                       'tempo_s': round(elapsed, 1), 'cpu_s': round(cpu, 1), 'ssim': round(ssim, 4),
                       'psnr': round(psnr, 1), 'resolucao': f'{info.width}x{info.height}', 'duracao': round(info.duration, 3)}
                rows.append(row)
                print(f"  {qp:<3}{row['mb_30s']:>9}{row['mbps']:>7}{row['tempo_s']:>9}{row['cpu_s']:>7}{row['ssim']:>8}{row['psnr']:>7}", flush=True)
                ffmpeg('-v', 'error', '-ss', str(args.seconds / 2), '-i', str(target), '-frames:v', '1', str(args.report / f'{scene}-qp{qp}.png'))
    (args.report / 'resultados.json').write_text(json.dumps({'sintetico': True, 'codificador': args.encoder, 'segundos': args.seconds,
        'camera_mbps': args.camera_mbps, 'linhas': rows}, ensure_ascii=False, indent=1) + '\n')
    print(f'\nVídeos, imagens e resultados.json em {args.report}')


if __name__ == '__main__':
    main()
