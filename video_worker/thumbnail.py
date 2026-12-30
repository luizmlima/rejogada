"""Small, explicitly requested, watermarked stills; never expose raw frames."""
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

from .encoding import video_slot
from .exceptions import InvalidSelectionError, VideoProcessingError

MAX_THUMBNAIL_BYTES = 64 * 1024


def generate_thumbnail(source: Path, destination: Path, *, offset: float) -> Path:
    if not isfinite(offset) or offset < 0 or destination.suffix != '.jpg' or source.resolve() == destination.resolve():
        raise InvalidSelectionError('Invalid still preview selection.')
    # Share expensive-work admission with previews and exports. No full-video encode.
    with video_slot(), TemporaryDirectory(prefix='preview-', dir=destination.parent) as temp:
        output = Path(temp) / 'still.jpg'
        for quality in ('7', '15'):
            try:
                subprocess.run([
                    'ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                    '-ss', f'{offset:.6f}', '-i', str(source), '-map', '0:v:0',
                    '-frames:v', '1', '-an', '-sn', '-dn', '-threads', '1',
                    '-vf', "scale=320:240:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                           "drawtext=text='REJOGADA - PREVIA':fontcolor=white@0.8:"
                           "fontsize=w/21:box=1:boxcolor=black@0.5:x=(w-tw)/2:y=(h-th)/2",
                    '-q:v', quality, '-f', 'image2', '-update', '1', str(output),
                ], check=True, capture_output=True, timeout=20)
            except (OSError, subprocess.SubprocessError) as exc:
                raise VideoProcessingError('Still preview generation failed.') from exc
            if output.is_file() and 0 < output.stat().st_size <= MAX_THUMBNAIL_BYTES:
                output.replace(destination)
                return destination
        raise VideoProcessingError('Still preview exceeded its size limit.')
