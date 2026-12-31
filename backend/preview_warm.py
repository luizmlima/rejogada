"""Prepare reusable 30-second previews from finalized recordings, never from live files.

Recent blocks always go first. With ARENA_PREVIEW_BACKLOG=1, idle periods also
prepare what was left behind in the public window, newest first.
"""
from datetime import UTC, datetime, timedelta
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


def pair_of(block, offset, blocks):
    """The neighbour whose files are mostly the same, if it is also to be prepared.

    `offset` is where the block begins inside its (one minute) file. A block beginning
    in the first half shares its file with the next one; otherwise, with the previous."""
    step = timedelta(seconds=30) if offset < 30 else timedelta(seconds=-30)
    other = block[0] + step, block[1] + step
    return other if other in blocks else None


class PairTimes:
    """How long encodes have taken here, to decide if a pair is worth waiting for."""

    def __init__(self):
        self.average = {1: None, 2: None}

    def add(self, blocks, seconds):
        last = self.average[blocks]
        self.average[blocks] = seconds if last is None else .7 * last + .3 * seconds

    def stop(self, elapsed, mine, others):
        """Somebody waits: for a block of this pair (mine) or for another one (others).
        A visitor never waits for the second block when starting over is faster."""
        if others:
            return True
        single, pair = self.average[1], self.average[2]
        if not mine:
            return False
        return elapsed < 2 if single is None or pair is None else pair - elapsed > single


# A visitor who needed an encode a moment ago is probably still choosing.
QUIET_SECONDS = 30
RESCAN_SECONDS = 120
# How long older blocks may be prepared before looking for new recordings again.
BACKLOG_SECONDS = 20
# Old blocks leave the public window soon: not worth preparing.
MARGIN = timedelta(hours=1)


class Backlog:
    """What is still missing, court by court. In memory only: after a restart the
    blocks already prepared are found again in the preview cache, without encoding."""

    def __init__(self, courts, window: timedelta, clock):
        self.courts, self.window, self.clock = list(courts), window, clock
        self.visited, self.missing, self.scanned = set(), {}, {}

    def refresh(self, court, segments, now):
        """Newest first. A block is offered once: evicted or damaged, it is not insisted on."""
        oldest = now - self.window + MARGIN
        ranges = [r for r in warm_ranges(segments, now, lookback=(now - oldest).total_seconds()) if r[0] >= oldest]
        self.visited = {v for v in self.visited if v[0] != court or v[1] >= oldest}
        self.missing[court] = [r for r in ranges if (court, r[0]) not in self.visited]
        self.scanned[court] = self.clock()

    def due(self, court):
        return self.clock() - self.scanned.get(court, float('-inf')) >= RESCAN_SECONDS

    def next(self):
        """The newest block missing in any court, or None."""
        ready = [(ranges[0][0], court) for court, ranges in self.missing.items() if ranges]
        if not ready:
            return None
        court = max(ready)[1]
        return court, self.missing[court][0]

    def visit(self, court, block):
        self.visited.add((court, block[0]))
        self.missing[court].remove(block)

    def left(self):
        return sum(map(len, self.missing.values()))
