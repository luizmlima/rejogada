"""Local video processing; no web, payment or camera dependencies."""

import json
import os
import subprocess
from collections.abc import Iterable
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from .encoding import h264_command, with_encoder, subprocess_command
from .exceptions import InvalidSelectionError, VideoProcessingError
from .models import ClipRange, VideoInfo


def _run(*args: str, timeout=None) -> str:
    try:
        result = subprocess.run(subprocess_command(args), check=True, capture_output=True, text=True,
                                timeout=timeout if timeout is not None else (15 if args[0] == "ffprobe" else 900))
    except FileNotFoundError as exc:
        raise VideoProcessingError(f"Required executable not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise VideoProcessingError("Video processing exceeded its time limit.") from exc
    except subprocess.CalledProcessError as exc:
        raise VideoProcessingError(exc.stderr.strip() or str(exc)) from exc
    return result.stdout


def probe_video(source: str | Path) -> VideoInfo:
    path = Path(source).resolve()
    if not path.is_file():
        raise VideoProcessingError(f"Source file not found: {path}")
    raw = _run(
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=duration,width,height,codec_name:format=duration",
        "-of", "json", str(path),
    )
    try:
        data = json.loads(raw)
        stream = data["streams"][0]
        duration = stream.get("duration")
        if duration in (None, "N/A"):
            duration = data["format"]["duration"]
        duration = float(duration)
        if not isfinite(duration) or duration <= 0:
            raise ValueError("Invalid duration")
        return VideoInfo(duration, stream["width"], stream["height"], stream["codec_name"])
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise VideoProcessingError("Unable to determine video properties.") from exc


def _validate_ranges(clips: Iterable[ClipRange], duration: float) -> list[ClipRange]:
    ordered = sorted(clips, key=lambda clip: clip.start)
    if not ordered:
        raise InvalidSelectionError("Select at least one clip.")
    for index, clip in enumerate(ordered):
        if clip.end > duration:
            raise InvalidSelectionError("Clip extends beyond the source video.")
        if index and clip.start < ordered[index - 1].end:
            raise InvalidSelectionError("Selected clips must not overlap.")
    return ordered


def _encode_clip(source: Path, clip: ClipRange, destination: Path, encoder: str = "cpu") -> None:
    _run(*h264_command((
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-xerror", "-nostdin", "-y",
        "-ss", str(clip.start), "-i", str(source), "-t", str(clip.duration),
        "-map", "0:v:0", "-an", "-sn", "-dn",
        "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(destination),
    ), encoder))


def export_highlights(
    source: str | Path, clips: Iterable[ClipRange], destination: str | Path,
) -> Path:
    """Encode clips in chronological order and concatenate them into one silent MP4.

    Existing destination files are replaced only after successful processing.
    The source must be one finite video file (not an RTSP stream).
    Cuts are limited by frame timing; the source resolution is retained if even.
    """
    source = Path(source).resolve()
    destination = Path(destination).resolve()
    if source == destination:
        raise InvalidSelectionError("Destination must not be the source video.")
    if destination.suffix.lower() != ".mp4":
        raise InvalidSelectionError("Destination must be an MP4 file.")
    ordered = _validate_ranges(clips, probe_video(source).duration)
    destination.parent.mkdir(parents=True, exist_ok=True)
    return with_encoder(
        lambda encoder: _export_highlights_encoded(source, ordered, destination, encoder),
        (VideoProcessingError,),
    )


def _export_highlights_encoded(source: Path, ordered: list[ClipRange], destination: Path, encoder: str) -> Path:
    with TemporaryDirectory(prefix="replay-", dir=destination.parent) as directory:
        work = Path(directory)
        names = []
        for index, clip in enumerate(ordered):
            name = f"clip_{index:04d}.mp4"
            _encode_clip(source, clip, work / name, encoder)
            names.append(name)
        if len(names) == 1:
            final = work / names[0]
        else:
            manifest = work / "concat.txt"
            manifest.write_text("".join(f"file '{name}'\n" for name in names), encoding="utf-8")
            final = work / "result.mp4"
            _run(
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-xerror", "-nostdin", "-y",
                "-f", "concat", "-safe", "1", "-i", str(manifest),
                "-map", "0:v:0", "-c", "copy", "-movflags", "+faststart", str(final),
            )
        probe_video(final)
        final.replace(destination)
    return destination


def export_clip(source: str | Path, clip: ClipRange, destination: str | Path) -> Path:
    """Export a single selection using the same validation and encoding pipeline."""
    return export_highlights(source, [clip], destination)


def generate_preview(source: str | Path, destination: str | Path, *,
                     clip: ClipRange | None = None) -> Path:
    """Create a low-resolution watermarked preview; optionally trim in the same pass."""
    source = Path(source).resolve()
    destination = Path(destination).resolve()
    if source == destination or destination.suffix.lower() != ".mp4":
        raise InvalidSelectionError("Preview must be a different MP4 file.")
    info = probe_video(source)
    if clip is not None and clip.end > info.duration + 0.12:
        raise InvalidSelectionError("Preview extends beyond the source video.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    video_filter = preview_filter()
    if clip is not None:
        video_filter = (f"setpts=PTS-STARTPTS,trim=start={clip.start:.6f}:end={clip.end:.6f},"
                        f"setpts=PTS-STARTPTS,fps=30,{video_filter}")
    return with_encoder(
        lambda encoder: _generate_preview_encoded(source, destination, video_filter, encoder,
                                                  expected=clip.duration if clip else None),
        (VideoProcessingError,),
    )


def _generate_preview_encoded(source: Path, destination: Path, video_filter: str, encoder: str,
                              *, expected: float | None = None) -> Path:
    bitrate = int(os.environ.get('ARENA_PREVIEW_BITRATE_KBPS', '500'))
    if not 250 <= bitrate <= 1000:
        raise ValueError('ARENA_PREVIEW_BITRATE_KBPS must be between 250 and 1000')
    with TemporaryDirectory(prefix="preview-", dir=destination.parent) as directory:
        final = Path(directory) / "preview.mp4"
        _run(*h264_command((
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-xerror", "-nostdin", "-y",
            "-i", str(source), "-map", "0:v:0", "-an", "-sn", "-dn", "-vf", video_filter,
            *( ("-t", str(expected)) if expected is not None else () ),
            "-c:v", "libx264", "-preset", "fast", "-b:v", f"{bitrate}k", "-maxrate", f"{bitrate}k",
            "-bufsize", f"{2*bitrate}k", "-pix_fmt", "yuv420p",
            "-bf", "0", "-g", "60", "-movflags", "+empty_moov+default_base_moof+frag_keyframe", str(final),
        ), encoder, preview=True), timeout=120)
        info = probe_video(final)
        if info.codec != "h264" or info.height > 480:
            raise VideoProcessingError("Unexpected preview format.")
        if expected is not None and abs(info.duration - expected) > 0.12:
            raise VideoProcessingError("Decoded preview duration differs from selection.")
        final.replace(destination)
    return destination


def preview_filter() -> str:
    """Same visible watermark for main and secondary streams."""
    canvas = os.environ.get('ARENA_PREVIEW_CANVAS', '')
    if canvas not in ('', '854x480'):
        raise ValueError('ARENA_PREVIEW_CANVAS must be empty or 854x480')
    scale = ('scale=854:480:force_original_aspect_ratio=decrease:force_divisible_by=2,'
             'pad=854:480:(ow-iw)/2:(oh-ih)/2,setsar=1') if canvas else "scale=-2:'min(480,trunc(ih/2)*2)'"
    return (scale + ",drawtext=text='REJOGADA - PREVIA':fontcolor=white@0.65:"
            "fontsize=h/14:box=1:boxcolor=black@0.35:boxborderw=5:x=(w-tw)/2:y=(h-th)/2")


def generate_preview_pieces(pieces, destination: Path) -> Path:
    """Decode each finalized piece once, trim and concatenate before one encode.

    A fixed output canvas prevents different source dimensions from breaking
    the concat filter or switching dimensions at a virtual-player boundary.
    """
    pieces = list(pieces)
    if not 1 <= len(pieces) <= 64:
        raise InvalidSelectionError('Invalid number of preview pieces.')
    duration = sum(p.end-p.start for p in pieces)
    if not 0 < duration <= 60:
        raise InvalidSelectionError('Invalid preview duration.')
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if any(destination == p.segment.path.resolve() for p in pieces):
        raise InvalidSelectionError('Preview must not replace source.')
    inputs, graph = [], []
    # Without an explicit fixed canvas, preserve the normal source aspect ratio.
    first = probe_video(pieces[0].segment.path)
    height = min(480, first.height // 2 * 2)
    width = max(2, round(first.width * height / first.height / 2) * 2)
    if os.environ.get('ARENA_PREVIEW_CANVAS') == '854x480':
        width, height = 854, 480
    for i, p in enumerate(pieces):
        inputs += ['-i', str(p.segment.path)]
        graph.append(f'[{i}:v]setpts=PTS-STARTPTS,trim=start={p.start:.6f}:end={p.end:.6f},'
                     f'setpts=PTS-STARTPTS,fps=30,scale={width}:{height}:force_original_aspect_ratio=decrease:'
                     f'force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1[v{i}]')
    watermark = preview_filter().split(',drawtext=', 1)[1]
    graph.append(''.join(f'[v{i}]' for i in range(len(pieces))) +
                 f'concat=n={len(pieces)}:v=1:a=0,drawtext={watermark}[out]')
    bitrate = int(os.environ.get('ARENA_PREVIEW_BITRATE_KBPS', '500'))
    if not 250 <= bitrate <= 1000:
        raise ValueError('Invalid preview bitrate')
    def operation(encoder):
        with TemporaryDirectory(prefix='preview-', dir=destination.parent) as tmp:
            final = Path(tmp) / 'preview.mp4'
            _run(*h264_command(('ffmpeg','-hide_banner','-v','error','-xerror','-nostdin','-y',
                '-filter_complex_threads','2', *inputs, '-filter_complex',';'.join(graph), '-map','[out]',
                '-an','-c:v','libx264','-preset','fast','-threads','2','-b:v',f'{bitrate}k',
                '-maxrate',f'{bitrate}k','-bufsize',f'{2*bitrate}k','-pix_fmt','yuv420p','-bf','0','-g','60',
                '-movflags','+empty_moov+default_base_moof+frag_keyframe',str(final)), encoder, preview=True), timeout=120)
            info = probe_video(final)
            if info.codec != 'h264' or info.height > 480 or abs(info.duration-duration) > .12:
                raise VideoProcessingError('Unexpected combined preview format or duration.')
            final.replace(destination)
            return destination
    return with_encoder(operation, (VideoProcessingError,))
