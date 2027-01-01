"""When a second preview may be encoded at the same time (ARENA_PREVIEW_LANES=1 disables it).

Only while no purchase is being exported, a video slot is free, and this machine really
gains from it: if two at once take almost twice as long as one, the second lane closes
for a while. Heat and memory close it as well. Nothing is reserved for previews.
"""
from pathlib import Path
import time

from recorder.host import cpu_temperature_c

HOT_C = 88  # the processor slows itself down at about 100
# Work for later has no hurry: it waits for a cooler machine.
CALM_C = 80
MIN_AVAILABLE_KB = 1024**2
HOST_SECONDS = 2
SAMPLES = 4
# Two at once delivering less than 11% more than one after the other are not worth it.
WORTH = 1.8
CLOSED_SECONDS = 300


def available_kb(path=Path('/proc/meminfo')):
    try:
        for line in path.read_text().splitlines():
            if line.startswith('MemAvailable:'):
                return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def calm(temperature=cpu_temperature_c, memory=available_kb):
    """May the older blocks of the 48 h be prepared now?"""
    heat, free = temperature(), memory()
    return (heat is None or heat < CALM_C) and (free is None or free >= MIN_AVAILABLE_KB)


class SecondLane:
    def __init__(self, limit, free, clock=time.monotonic, temperature=cpu_temperature_c, memory=available_kb):
        """`free()`: no purchase needs the machine and there is a video slot to use."""
        if limit not in (1, 2):
            raise ValueError('ARENA_PREVIEW_LANES must be 1 or 2')
        self.limit, self.free, self.clock, self.temperature, self.memory = limit, free, clock, temperature, memory
        self.closed_until = self.read_at = float('-inf')
        self.healthy = True
        self.times = {False: [], True: []}
        self.used = self.closed = 0

    def host(self):
        now = self.clock()
        if now - self.read_at >= HOST_SECONDS:
            self.read_at = now
            heat, memory = self.temperature(), self.memory()
            # An unknown temperature does not block: the comparison below still applies.
            self.healthy = (heat is None or heat < HOT_C) and (memory is None or memory >= MIN_AVAILABLE_KB)
        return self.healthy

    def lanes(self):
        if self.limit == 1 or self.clock() < self.closed_until or not self.free() or not self.host():
            return 1
        return 2

    def record(self, seconds, together):
        """Duration of one encode, alone from start to end or together from start to end."""
        if self.limit == 1:
            return
        self.used += together
        times = self.times[together]
        times.append(seconds)
        del times[:-2 * SAMPLES]
        alone, shared = self.times[False], self.times[True]
        if min(len(alone), len(shared)) >= SAMPLES and sum(shared) / len(shared) > WORTH * sum(alone) / len(alone):
            self.closed += 1
            self.closed_until = self.clock() + CLOSED_SECONDS
            shared.clear()  # measured again when it reopens

    def status(self):
        return {'limit': self.limit, 'together': self.used, 'closed_times': self.closed, 'open': self.clock() >= self.closed_until}
