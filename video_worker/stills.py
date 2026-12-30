"""Watermarked still images for the editor: filmstrips and one exact frame.

They never take a video slot, the preview lock or the GPU. One thread at low CPU
and disk priority is enough, so recording and paid exports always go first.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess

from .exceptions import VideoProcessingError
from .processor import preview_filter

TILE_WIDTH, TILE_HEIGHT = 160, 90
MAX_FILMSTRIP_BYTES = 96 * 1024
MAX_FRAME_BYTES = 160 * 1024
# Seconds to step back before decoding, and how late the frame may be. The last
# attempt also accepts cameras with fewer frames per second.
SEEKS = ((0, .03), (3, .03), (10, .12))
TILE_FILTER = (f'scale={TILE_WIDTH}:{TILE_HEIGHT}:force_original_aspect_ratio=decrease,'
               f'pad={TILE_WIDTH}:{TILE_HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p')
# Centred and narrow: still readable where the timeline crops each picture.
TILE_WATERMARK = ("drawtext=text='REJOGADA':fontcolor=white@0.7:fontsize=9:box=1:boxcolor=black@0.35:"
                  'boxborderw=1:x=(w-tw)/2:y=h-th-5')


def _low_priority(*, idle):
    """Idle disk class only for filmstrips: somebody is waiting for a frame."""
    disk = ('ionice', '-c', '3') if idle else ('ionice', '-c', '2', '-n', '7')
    return ('nice', '-n', '19' if idle else '10') + (disk if shutil.which('ionice') else ())


def _webp(arguments, destination, limit, *, idle):
    with TemporaryDirectory(prefix='preview-', dir=destination.parent) as temp:
        output = Path(temp) / 'still.webp'
        for quality in ('45', '20'):
            try:
                subprocess.run([*_low_priority(idle=idle), 'ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                                *arguments, '-frames:v', '1', '-an', '-sn', '-dn', '-threads', '1',
                                '-c:v', 'libwebp', '-quality', quality, '-f', 'webp', str(output)],
                               check=True, capture_output=True, timeout=20)
            except (OSError, subprocess.SubprocessError) as exc:
                raise VideoProcessingError('Editor image generation failed.') from exc
            size = output.stat().st_size if output.is_file() else 0
            if size < 100:  # an empty container: nothing was decoded
                return False
            if size <= limit:
                output.replace(destination)
                return True
        raise VideoProcessingError('Editor image exceeded its size limit.')


def generate_filmstrip(tiles, destination: Path) -> Path:
    """One row of tiles. Each item is (source, offset in seconds), or None for a gap.

    Reads one key frame near each offset, stepping back so that the end of a file
    still has one: seeking costs about a third of
    walking through the recording, and no video is encoded.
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
    if not _webp([*inputs, '-filter_complex_threads', '1', '-filter_complex', ';'.join(graph), '-map', '[out]'],
                 destination, MAX_FILMSTRIP_BYTES, idle=True):
        raise VideoProcessingError('Empty filmstrip.')
    return destination


def generate_frame(pieces, destination: Path, *, before=False) -> Path:
    """The first frame of an interval or, with `before`, its last one.

    Same size and watermark as the video preview, decoded from the original
    recording, so it matches what the exported cut starts or ends with.
    """
    scale, watermark = preview_filter().split(',drawtext=', 1)
    for piece in reversed(pieces) if before else pieces:
        for back, window in SEEKS:
            # A fixed seek may land after the wanted frame: MPEG-TS has no index.
            # Accept only a picture inside the expected window, or go further back.
            low, high = (max(piece.start, piece.end - .12), piece.end) if before else (piece.start, min(piece.end, piece.start + window))
            seek = max(0, low - back)
            picture = (f'trim=start={low - seek:.6f}:end={high - seek:.6f},{scale}{",reverse" if before else ""},'
                       f'drawtext={watermark}')
            if _webp(['-threads', '1', '-ss', f'{seek:.6f}', '-t', f'{high - seek + .1:.6f}', '-i', str(piece.segment.path),
                      '-map', '0:v:0', '-vf', picture], destination, MAX_FRAME_BYTES, idle=False):
                return destination
    raise VideoProcessingError('No frame in the selected interval.')
