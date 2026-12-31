"""Watermarked low-resolution filmstrips for the editor timeline.

They never take a video slot, the preview lock or the GPU. One thread at low CPU
and disk priority is enough, so recording and paid exports always go first.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess

from .exceptions import VideoProcessingError

TILE_WIDTH, TILE_HEIGHT = 160, 90
MAX_FILMSTRIP_BYTES = 96 * 1024
TILE_FILTER = (f'scale={TILE_WIDTH}:{TILE_HEIGHT}:force_original_aspect_ratio=decrease,'
               f'pad={TILE_WIDTH}:{TILE_HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p')
# Centred and narrow: still readable where the timeline crops each picture.
TILE_WATERMARK = ("drawtext=text='REJOGADA':fontcolor=white@0.7:fontsize=9:box=1:boxcolor=black@0.35:"
                  'boxborderw=1:x=(w-tw)/2:y=h-th-5')


def _low_priority():
    return ('nice', '-n', '19') + (('ionice', '-c', '3') if shutil.which('ionice') else ())


def _webp(arguments, destination):
    with TemporaryDirectory(prefix='preview-', dir=destination.parent) as temp:
        output = Path(temp) / 'still.webp'
        for quality in ('45', '20'):
            try:
                subprocess.run([*_low_priority(), 'ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                                *arguments, '-frames:v', '1', '-an', '-sn', '-dn', '-threads', '1',
                                '-c:v', 'libwebp', '-quality', quality, '-f', 'webp', str(output)],
                               check=True, capture_output=True, timeout=20)
            except (OSError, subprocess.SubprocessError) as exc:
                raise VideoProcessingError('Editor image generation failed.') from exc
            size = output.stat().st_size if output.is_file() else 0
            if size < 100:  # an empty container: nothing was decoded
                break
            if size <= MAX_FILMSTRIP_BYTES:
                output.replace(destination)
                return destination
    raise VideoProcessingError('Filmstrip empty or above its size limit.')


def generate_filmstrip(tiles, destination: Path) -> Path:
    """One row of tiles. Each item is (source, offset in seconds), or None for a gap.

    Reads one key frame near each offset, stepping back so that the end of a file
    still has one: seeking costs about a third of walking through the recording,
    and no video is encoded. The pictures are approximate on purpose.
    """
    inputs, graph, names, sources = [], [], [], 0
    for tile in tiles:
        name = f'[t{len(names)}]'
        if tile is None:
            graph.append(f'color=black:s={TILE_WIDTH}x{TILE_HEIGHT}:d=1,format=yuv420p,trim=end_frame=1{name}')
        else:
            source, offset = tile
            graph.append(f'[{sources}:v:0]trim=end_frame=1,setpts=PTS-STARTPTS,{TILE_FILTER},{TILE_WATERMARK}{name}')
            inputs += ['-threads', '1', '-probesize', '2000000', '-noaccurate_seek', '-skip_frame', 'nokey',
                       '-ss', f'{max(0, offset - 3):.6f}', '-t', '8', '-i', str(source)]
            sources += 1
        names.append(name)
    graph.append(f'{"".join(names)}hstack=inputs={len(names)}[out]')
    return _webp([*inputs, '-filter_complex_threads', '1', '-filter_complex', ';'.join(graph), '-map', '[out]'], destination)
