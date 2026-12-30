"""Prepare reusable 30-second previews from finalized recordings, never from live files."""
from datetime import UTC, datetime
from math import ceil, floor


def warm_ranges(segments, now, *, lookback=600):
    """Complete editor blocks only; use the same window origin as the browser.

    The browser rounds the first available instant up to a whole second and
    partitions each contiguous recording at clock hours. Never cross gaps.
    """
    merged = []
    for s in sorted(segments, key=lambda s: s.start):
        a, b = s.start.timestamp(), s.end.timestamp()
        if merged and a == merged[-1][1]:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    cutoff = now.timestamp() - lookback
    ranges = set()
    for a, b in merged:
        if b <= cutoff:
            continue
        # Keep the original window anchor even when scanning a recent suffix.
        cursor = a
        while cursor < b:
            hour_end = (floor(cursor / 3600) + 1) * 3600
            stop = min(hour_end, b)
            anchor = ceil(cursor)
            if stop > cutoff:
                first = anchor + max(0, ceil((cutoff-anchor)/30))*30
                for t in range(first, floor(stop)-29, 30):
                    ranges.add((t, t+30))
            cursor = stop
    return [(datetime.fromtimestamp(a, UTC), datetime.fromtimestamp(b, UTC))
            for a, b in sorted(ranges, reverse=True)]
