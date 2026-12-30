"""Daily operational counters for the private panel.

Counts only what this API already does: no customer data, identifiers, URLs or
extra requests to R2. Kept in memory and written at most once a minute.
"""
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from threading import Lock
import time

from recorder.continuous import ARENA_ZONE

LOG = logging.getLogger(__name__)
USAGE_FILE = '.usage.json'
KEEP_DAYS = 62  # current and previous month
FLUSH_SECONDS = 60
DAY = re.compile(r'\d{4}-\d{2}-\d{2}')


def read_usage(storage: Path) -> dict:
    """Counters by local day; an unreadable file never affects the service."""
    try:
        path = storage / USAGE_FILE
        if path.is_symlink():
            return {}
        days = json.loads(path.read_text(encoding='utf-8'))['days']
        return {day: {k: int(v) for k, v in values.items()} for day, values in days.items() if DAY.fullmatch(day)}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


class Usage:
    def __init__(self, storage: Path, clock=time.time):
        self.storage, self.clock = storage, clock
        self.lock = Lock()
        self.days = None  # loaded on first use, only by the API process
        self.dirty = False
        self.next_flush = 0.0

    def _today(self):
        if self.days is None:
            self.days = read_usage(self.storage)
        return self.days.setdefault(datetime.fromtimestamp(self.clock(), ARENA_ZONE).date().isoformat(), {})

    def add(self, name: str, amount: int = 1):
        if amount:
            with self.lock:
                today = self._today()
                today[name] = today.get(name, 0) + int(amount)
                self.dirty = True

    def peak(self, name: str, value: int):
        with self.lock:
            today = self._today()
            if name not in today or value > today[name]:
                today[name] = int(value)
                self.dirty = True

    def flush(self, *, force=False):
        if not force and time.monotonic() < self.next_flush:
            return
        with self.lock:
            self.next_flush = time.monotonic() + FLUSH_SECONDS
            if not self.dirty:
                return
            self.days = dict(sorted(self.days.items())[-KEEP_DAYS:])
            payload = json.dumps({'days': self.days})
            self.dirty = False
        self.storage.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(prefix='.usage-', suffix='.tmp', dir=self.storage)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                handle.write(payload)
            os.replace(name, self.storage / USAGE_FILE)
        except OSError:
            with self.lock:
                self.dirty = True
            raise
        finally:
            Path(name).unlink(missing_ok=True)
