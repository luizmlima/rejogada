"""Short-lived, per-court catalog listings. Never used to authorize purchases."""
from threading import Lock
import time


class CatalogCache:
    def __init__(self, courts, *, ttl=5, clock=time.monotonic):
        self.ttl = ttl
        self.clock = clock
        self.locks = {court: Lock() for court in courts}
        self.entries = {}

    def get(self, court, load):
        if self.ttl <= 0:
            return load()
        with self.locks[court]:
            entry = self.entries.get(court)
            if entry is not None and self.clock() < entry[0]:
                return list(entry[1])
            # A failed refresh does not serve stale data or poison the cache.
            result = tuple(load())
            self.entries[court] = (self.clock() + self.ttl, result)
            return list(result)
