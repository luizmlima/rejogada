"""Read completed recording manifests and export timestamp-selected replays."""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import subprocess
import time
from dataclasses import dataclass
from functools import lru_cache
from datetime import UTC, datetime, timedelta
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from recorder.continuous import ARENA_ZONE, COURTS
from video_worker import probe_video
from video_worker.encoding import h264_command, with_encoder, subprocess_command
from video_worker.exceptions import VideoProcessingError


logger = logging.getLogger(__name__)


class CatalogError(ValueError):
    """Invalid catalog, missing coverage, or failed export."""


class StartupPending(CatalogError):
    """The first segment needs corroboration by a second finalized segment."""


@dataclass(frozen=True)
class Segment:
    path: Path
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Piece:
    segment: Segment
    start: float
    end: float


def utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise CatalogError("Timestamp must include a UTC offset.")
    return value.astimezone(UTC)


def _video_timing(path: Path) -> tuple[float, float]:
    """Read video stream start PTS and duration (seconds), not container offsets."""
    try:
        stat = path.stat()
        return _cached_video_timing(path, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    except OSError as exc:
        raise CatalogError(f"Cannot read segment timing: {path}") from exc


@lru_cache(maxsize=2048)
def _cached_video_timing(path: Path, device, inode, size, mtime_ns, ctime_ns):
    try:
        output = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=start_time,duration", "-of", "json", str(path)],
            check=True, capture_output=True, text=True, timeout=15,
        )
        stream = json.loads(output.stdout)["streams"][0]
        start, duration = float(stream["start_time"]), float(stream["duration"])
        if not (isfinite(start) and isfinite(duration) and duration > 0):
            raise ValueError("invalid video timing")
        return start, duration
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise CatalogError(f"Cannot read segment timing: {path}") from exc


def _first_segment_begin(rows: list[tuple[Path, float, float]]) -> float:
    """Exclude a startup PTS offset only when the next segment corroborates it."""
    path, begin, end = rows[0]
    if begin != 0 or not _usable(path):
        return begin
    pts, duration = _video_timing(path)
    deficit = end - begin - duration
    tolerance = 0.05  # timestamp/frame rounding; not the export duration tolerance
    if abs(deficit) <= tolerance:
        return begin
    if deficit > 0 and len(rows) == 1:
        raise StartupPending(f"Unverified startup timestamp discrepancy: {path}")
    if deficit > 0 and len(rows) > 1:
        next_path, next_begin, next_end = rows[1]
        if abs(next_begin - end) <= 0.000002 and _usable(next_path):
            next_pts, next_duration = _video_timing(next_path)
            if (abs((pts - next_pts) - deficit) <= tolerance
                    and abs(next_end - next_begin - next_duration) <= tolerance):
                return end - duration
    raise CatalogError(f"Unverified startup timestamp discrepancy: {path}")


def _usable(path: Path) -> bool:
    return path.is_file() and not path.is_symlink() and path.stat().st_size > 0


def session_anchor(folder: Path) -> datetime:
    stamp, suffix = folder.name.rsplit("-", 1)
    if not re.fullmatch(r"[0-9a-f]{8}", suffix):
        raise ValueError("invalid session ID")
    return datetime.strptime(stamp, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=UTC)


def read_manifest(manifest: Path) -> tuple[list[tuple[Path, float, float]], bool]:
    """Return finalized rows and whether an unfinished tail was ignored.

    FFmpeg ends every row with a newline. A tail without one is a row still
    being written or cut by a power loss: its numbers cannot be trusted, even if
    they parse. Damage anywhere else invalidates the whole session.
    """
    content = manifest.read_bytes()
    complete = content[:content.rfind(b"\n") + 1]
    rows = []
    for name, begin, end in csv.reader(complete.decode("utf-8").splitlines(), strict=True):
        if not re.fullmatch(r"[0-9]+\.ts", name):
            raise ValueError("invalid segment filename")
        a, b = float(begin), float(end)
        if not (isfinite(a) and isfinite(b) and 0 <= a < b):
            raise ValueError("invalid segment interval")
        rows.append((manifest.parent / name, a, b))
    return rows, len(complete) != len(content)


@lru_cache(maxsize=1024)
def _report(manifest: Path, reason: str) -> None:
    # The catalog is reread on every request; log each distinct problem once.
    logger.warning("Isolated recording data in %s: %s", manifest, reason)


def _load_session(manifest: Path, *, strict: bool) -> list[Segment]:
    try:
        anchor = session_anchor(manifest.parent)
        rows, unfinished = read_manifest(manifest)
        if unfinished and strict:
            raise ValueError("unfinished manifest row")
        if rows:
            try:
                rows[0] = (rows[0][0], _first_segment_begin(rows), rows[0][2])
            except StartupPending:
                # Expected for about one segment after every camera reconnection.
                if strict:
                    raise
                rows = rows[1:]
            except CatalogError as exc:
                # Only the first segment depends on this correction. Withhold it;
                # later rows keep the manifest times they would have anyway.
                if strict:
                    raise
                _report(manifest, str(exc))
                rows = rows[1:]
        result = []
        for path, a, b in rows:
            if not _usable(path):
                continue
            start, finish = anchor + timedelta(seconds=a), anchor + timedelta(seconds=b)
            if finish <= start:
                raise ValueError("segment is shorter than timestamp precision")
            result.append(Segment(path, start, finish))
        return result
    except StartupPending:
        raise
    except (OSError, ValueError, csv.Error, OverflowError) as exc:
        raise CatalogError(f"Invalid manifest {manifest}: {exc}") from exc


def load_catalog(root: str | Path, court: str, *, strict: bool = False) -> list[Segment]:
    """Read finalized segments; wall time is estimated from process-start UTC.

    A damaged session is isolated: it never contributes a segment, and never
    hides the valid sessions of the same court. ``strict`` raises instead.
    If nothing could be read, fail rather than report an empty court.
    """
    if court not in COURTS:
        raise CatalogError(f"Unknown court: {court}")
    result = []
    failure = None
    readable = False
    court_dir = Path(root).resolve() / court
    for manifest in sorted(court_dir.glob("*/*/segments.csv")):
        try:
            result.extend(_load_session(manifest, strict=strict))
            readable = True
        except CatalogError as exc:
            if strict:
                raise
            _report(manifest, str(exc))
            if isinstance(exc.__cause__, OSError):
                failure = exc
    if failure is not None and not readable:
        raise failure
    return sorted(result, key=lambda item: (item.start, item.end, item.path))


def damaged_sessions(root: str | Path, court: str) -> int:
    """Count isolated manifests for operators, without running ffprobe.

    An unfinished tail alone is normal while a row is being written, so it only
    counts once the manifest has been idle for ten minutes.
    """
    total = 0
    for manifest in (Path(root) / court).glob("*/*/segments.csv"):
        try:
            anchor = session_anchor(manifest.parent)
            rows, unfinished = read_manifest(manifest)
            for _, _, finish in rows:
                anchor + timedelta(seconds=finish)  # must be a representable date
            total += unfinished and time.time() - manifest.stat().st_mtime > 600
        except (OSError, ValueError, csv.Error, OverflowError):
            total += 1
    return total


def select_range(segments: list[Segment], start: datetime, end: datetime) -> list[Piece]:
    """Resolve a half-open wall-time interval; fail on gaps or ambiguous overlap."""
    start, end = utc(start), utc(end)
    if start >= end:
        raise CatalogError("Expected start < end.")
    cursor = start
    pieces = []
    for item in sorted(segments, key=lambda s: (s.start, s.end)):
        a, b = max(item.start, start), min(item.end, end)
        if a >= b:
            continue
        if a > cursor:
            raise CatalogError(f"Recording gap begins at {cursor.isoformat()}")
        if a < cursor:
            raise CatalogError(f"Ambiguous overlapping recordings at {a.isoformat()}")
        pieces.append(Piece(item, (a - item.start).total_seconds(), (b - item.start).total_seconds()))
        cursor = b
    if cursor < end:
        raise CatalogError(f"Recording gap begins at {cursor.isoformat()}")
    return pieces


def _run(*args: str, timeout=180) -> None:
    try:
        subprocess.run(subprocess_command(args), check=True, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise CatalogError(getattr(exc, "stderr", None) or str(exc)) from exc


def export_ranges(segments: list[Segment], ranges: list[tuple[datetime, datetime]], destination: str | Path, *, delivery_quality: str | None = None) -> Path:
    """Export chronological non-overlapping ranges to a silent 30 FPS MP4."""
    if delivery_quality not in (None, 'original', 'social'):
        raise CatalogError('Invalid delivery quality.')
    ordered = sorted((utc(a), utc(b)) for a, b in ranges)
    if not ordered:
        raise CatalogError("Select at least one range.")
    pieces = []
    for i, (start, end) in enumerate(ordered):
        if i and start < ordered[i - 1][1]:
            raise CatalogError("Selected ranges overlap.")
        pieces.extend(select_range(segments, start, end))
    destination = Path(destination).resolve()
    if destination.suffix.lower() != ".mp4":
        raise CatalogError("Destination must be an MP4 file.")
    if any(destination == s.path.resolve() for s in segments):
        raise CatalogError("Destination must not replace a source file.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    mode = os.environ.get('ARENA_STREAM_COPY', 'aligned').lower()
    if mode not in ('off', 'aligned', 'hybrid'):
        raise ValueError('ARENA_STREAM_COPY must be off, aligned or hybrid')
    full_hour = len(ordered) == 1 and (ordered[0][1]-ordered[0][0]).total_seconds() == 3600

    def operation(encoder):
        # Paid deliverables require an embedded watermark; stream copy cannot add it.
        if delivery_quality is None and full_hour and mode != 'off':
            from recorder.fast_export import export_fast, FastExportError
            try:
                result = export_fast(pieces, destination, encoder, hybrid=mode == 'hybrid',
                                     expected_seconds=3600)
                logger.info('Fast full-hour export succeeded (%s)', mode)
                return result
            except FastExportError as exc:
                logger.warning('Fast export unavailable; using full exact encode: %s', exc)
        return _export_ranges_encoded(pieces, destination, encoder, delivery_quality=delivery_quality)

    return with_encoder(operation, (CatalogError, VideoProcessingError))


def _export_ranges_encoded(pieces: list[Piece], destination: Path, encoder: str, *, delivery_quality: str | None = None) -> Path:
    with TemporaryDirectory(prefix="catalog-", dir=destination.parent) as tmp:
        work = Path(tmp)
        names = []
        first = probe_video(pieces[0].segment.path)
        dimensions = (first.width // 2 * 2, first.height // 2 * 2)
        for i, piece in enumerate(pieces):
            source = piece.segment.path
            info = probe_video(source)
            if (info.width // 2 * 2, info.height // 2 * 2) != dimensions:
                raise CatalogError("Resolution changed during selection; export one resolution at a time.")
            name = f"piece{i:05d}.mp4"
            output = work / name
            filters = (f"setpts=PTS-STARTPTS,trim=start={piece.start:.6f}:end={piece.end:.6f},"
                       f"setpts=PTS-STARTPTS,scale={dimensions[0]}:{dimensions[1]},fps=30")
            if delivery_quality == 'social':
                ratio = min(1, 1280 / dimensions[0], 720 / dimensions[1])
                filters += f",scale={max(2, int(dimensions[0]*ratio)//2*2)}:{max(2, int(dimensions[1]*ratio)//2*2)}"
            if delivery_quality is not None:
                filters += (",drawtext=text='REJOGADA':fontcolor=white@0.8:"
                            "fontsize=max(10\\,h/36):box=1:boxcolor=black@0.25:boxborderw=3:"
                            "x=w-tw-max(8\\,w/60):y=h-th-max(8\\,h/60)")
            crf = '25' if delivery_quality == 'social' else '18' if delivery_quality == 'original' else '20'
            rate = ('-b:v', '1400k', '-maxrate', '1800k', '-bufsize', '3600k') if delivery_quality == 'social' else ()
            _run(*h264_command(("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-y", "-i", str(source),
                 "-map", "0:v:0", "-an", "-vf", filters, "-t", str(piece.end-piece.start), "-c:v", "libx264", "-preset", "fast",
                 "-crf", crf, *rate, "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)), encoder, social=delivery_quality == 'social'))
            actual = probe_video(output).duration
            if abs(actual - (piece.end - piece.start)) > 0.12:
                raise CatalogError(f"Decoded duration differs from manifest: {source}")
            names.append(name)
        if len(names) == 1:
            # Already encoded and checked; no concat/remux for a single piece.
            (work / names[0]).replace(destination)
            return destination
        manifest = work / "concat.txt"
        manifest.write_text("".join(f"file '{name}'\n" for name in names), encoding="utf-8")
        result = work / "result.mp4"
        _run("ffmpeg", "-v", "error", "-xerror", "-nostdin", "-y", "-f", "concat", "-safe", "1",
             "-i", str(manifest), "-map", "0:v:0", "-c", "copy", "-movflags", "+faststart", str(result), timeout=600)
        probe_video(result)
        result.replace(destination)
    return destination


def parse_timestamp(value: str) -> datetime:
    try:
        return utc(datetime.fromisoformat(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use ISO timestamp with offset, e.g. 2026-11-25T19:00:05-03:00") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("list", "export"):
        cmd = sub.add_parser(action)
        cmd.add_argument("--root", type=Path, default=Path("storage/recordings"))
        cmd.add_argument("--court", choices=COURTS, required=True)
        if action == "export":
            cmd.add_argument("--range", nargs=2, action="append", required=True, type=parse_timestamp, metavar=("START", "END"))
            cmd.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from recorder.storage_lock import storage_lock
    try:
        with storage_lock(args.root.resolve().parent):
            segments = load_catalog(args.root, args.court)
            if args.action == "list":
                for item in segments:
                    print(f"{item.start.astimezone(ARENA_ZONE).isoformat(timespec='microseconds')} -> "
                          f"{item.end.astimezone(ARENA_ZONE).isoformat(timespec='microseconds')}  {item.path.name}")
                print(f"{len(segments)} segments (estimated wall-clock timestamps)")
            else:
                print(export_ranges(segments, args.range, args.output))
    except (CatalogError, RuntimeError, OSError) as exc:
        parser.exit(1, f"Catalog error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
