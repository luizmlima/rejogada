"""Local video processing; no web, payment or camera dependencies."""

import json
import os
import subprocess
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from .encoding import h264_command, run_process, with_encoder, subprocess_command
from .exceptions import InvalidSelectionError, VideoProcessingError
from .models import ClipRange, VideoInfo


def _run(*args: str, timeout=None) -> str:
    try:
        result = run_process(subprocess_command(args),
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


def fitted() -> str:
    """Every preview has the same size, whatever the camera sends."""
    return ('scale=854:480:force_original_aspect_ratio=decrease:force_divisible_by=2,'
            'pad=854:480:(ow-iw)/2:(oh-ih)/2,setsar=1')


def preview_filter() -> str:
    """Same visible watermark for main and secondary streams."""
    return (f"{fitted()},drawtext=text='REJOGADA - PREVIA':fontcolor=white@0.65:"
            "fontsize=h/14:box=1:boxcolor=black@0.35:boxborderw=5:x=(w-tw)/2:y=(h-th)/2")


def _combined_graph(pieces, sources, name='v') -> list[str]:
    """One block made of parts of several files, ending in [out]."""
    graph = [f'{source}setpts=PTS-STARTPTS,trim=start={p.start:.6f}:end={p.end:.6f},'
             f'setpts=PTS-STARTPTS,fps=30,{fitted()}[{name}{i}]'
             for i, (p, source) in enumerate(zip(pieces, sources))]
    watermark = preview_filter().split(',drawtext=', 1)[1]
    graph.append(''.join(f'[{name}{i}]' for i in range(len(pieces))) +
                 f'concat=n={len(pieces)}:v=1:a=0,drawtext={watermark}[out]')
    return graph


def generate_preview_pair(blocks, destinations) -> None:
    """Two neighbouring blocks from one reading of their files, for work done in advance.

    Each block goes through the same filters and encoder options as alone, so its
    pictures are the same; only the decoding is shared. Both or none are published.
    """
    blocks = [list(pieces) for pieces in blocks]
    destinations = [Path(d).resolve() for d in destinations]
    sources = list(dict.fromkeys(p.segment.path.resolve() for pieces in blocks for p in pieces))
    if len(blocks) != 2 or len(destinations) != 2 or not all(blocks) or len(sources) > 8:
        raise InvalidSelectionError('Invalid pair of previews.')
    if destinations[0] == destinations[1] or set(destinations) & set(sources):
        raise InvalidSelectionError('Preview must not replace source.')
    durations = [sum(p.end - p.start for p in pieces) for pieces in blocks]
    if not all(0 < d <= 60 for d in durations):
        raise InvalidSelectionError('Invalid preview duration.')
    lengths = {source: probe_video(source).duration for source in sources}
    if any(p.end > lengths[p.segment.path.resolve()] + .12 for pieces in blocks for p in pieces):
        raise InvalidSelectionError('Preview extends beyond the source video.')
    bitrate = int(os.environ.get('ARENA_PREVIEW_BITRATE_KBPS', '500'))
    if not 250 <= bitrate <= 1000:
        raise ValueError('Invalid preview bitrate')
    # A file used by both blocks is decoded once and its pictures are handed to each.
    uses = {source: [] for source in sources}
    for n, pieces in enumerate(blocks):
        for i, p in enumerate(pieces):
            uses[p.segment.path.resolve()].append(f'[s{n}_{i}]')
    shared = [f'[{i}:v]split={len(uses[source])}' + ''.join(uses[source]) for i, source in enumerate(sources)]
    chains = []
    for n, pieces in enumerate(blocks):
        labels = [f'[s{n}_{i}]' for i in range(len(pieces))]
        if len(pieces) == 1:
            p = pieces[0]
            chains.append(f'{labels[0]}setpts=PTS-STARTPTS,trim=start={p.start:.6f}:end={p.end:.6f},'
                          f'setpts=PTS-STARTPTS,fps=30,{preview_filter()}[out]')
        else:
            chains.append(';'.join(_combined_graph(pieces, labels, f'v{n}_')))
    folder = destinations[0].parent
    folder.mkdir(parents=True, exist_ok=True)

    def operation(encoder):
        with TemporaryDirectory(prefix='preview-', dir=folder) as tmp:
            graph, outputs, head = list(shared), [], []
            for n, chain in enumerate(chains):
                final = Path(tmp) / f'preview-{n}.mp4'
                # The options of one block, exactly as when it is encoded alone.
                alone = list(h264_command(('ffmpeg', '-filter_complex', chain, '-map', '[out]', '-an', '-sn', '-dn',
                    *(('-t', str(durations[n])) if len(blocks[n]) == 1 else ('-threads', '2')),
                    '-c:v', 'libx264', '-preset', 'fast', '-b:v', f'{bitrate}k', '-maxrate', f'{bitrate}k',
                    '-bufsize', f'{2*bitrate}k', '-pix_fmt', 'yuv420p', '-bf', '0', '-g', '60',
                    '-movflags', '+empty_moov+default_base_moof+frag_keyframe', str(final)), encoder, preview=True))
                at = alone.index('-filter_complex')
                head = alone[1:at]  # the device, when there is one
                graph.append(alone[at+1].removesuffix('[out]') + f'[out{n}]')
                outputs += [f'[out{n}]' if arg == '[out]' else arg for arg in alone[at+2:]]
            _run('ffmpeg', '-hide_banner', '-v', 'error', '-xerror', '-nostdin', '-y', *head, '-filter_complex_threads', '2',
                 *(arg for source in sources for arg in ('-i', str(source))), '-filter_complex', ';'.join(graph), *outputs, timeout=180)
            finals = [Path(tmp) / f'preview-{n}.mp4' for n in range(2)]
            for final, duration in zip(finals, durations):
                info = probe_video(final)
                if info.codec != 'h264' or info.height > 480 or abs(info.duration - duration) > .12:
                    raise VideoProcessingError('Unexpected paired preview format or duration.')
            for final, destination in zip(finals, destinations):
                final.replace(destination)
    with_encoder(operation, (VideoProcessingError,))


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
    inputs = [arg for p in pieces for arg in ('-i', str(p.segment.path))]
    graph = _combined_graph(pieces, [f'[{i}:v]' for i in range(len(pieces))])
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
