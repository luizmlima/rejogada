"""Optional lower-resolution RTSP recordings. Never a source for paid exports."""
import json
import math
import os
from datetime import timedelta
from pathlib import Path


def secondary_base():
    """Use a local MediaMTX prefix; never place camera credentials in process args."""
    base = os.getenv('ARENA_SUBSTREAM_RTSP_BASE', '').rstrip('/')
    if base and not base.startswith('rtsp://127.0.0.1:8554/'):
        raise ValueError('Substream base must be a local MediaMTX RTSP prefix')
    if any(c in base for c in ('?', '#', '@', '\n', '\r', ' ')):
        raise ValueError('Invalid substream prefix')
    return base


def configured_offsets():
    """Explicit calibration only. An offset shifts secondary catalog timestamps.

    Independent RTSP sessions estimate their anchors; never silently assume sync.
    """
    from recorder.continuous import COURTS
    raw = json.loads(os.getenv('ARENA_PREVIEW_SUBSTREAM_OFFSETS', '{}'))
    if not isinstance(raw, dict) or any(k not in COURTS or isinstance(v, bool) or
        not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v)>10 for k,v in raw.items()):
        raise ValueError('Invalid calibrated substream offsets')
    return raw


def alternate_pieces(storage, court, start, end):
    """Return calibrated, fully covering secondary pieces or None (main fallback)."""
    if os.getenv('ARENA_USE_SUBSTREAM') != '1':
        return None
    from backend.public_security import private_file
    from recorder.catalog import Segment, load_catalog, select_range
    try:
        offsets = configured_offsets()
        if court not in offsets:
            return None
        root = Path(storage) / 'recordings' / 'substreams'
        if root.is_symlink() or not root.is_dir():
            return None
        delta = timedelta(seconds=offsets[court])
        segments = [Segment(s.path, s.start+delta, s.end+delta)
                    for s in load_catalog(root, court)]
        pieces = select_range(segments, start, end)
        if all(private_file(storage, p.segment.path) for p in pieces):
            return pieces
    except (OSError, ValueError, RuntimeError):
        pass
    return None
