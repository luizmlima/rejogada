"""Bounded optional preview queue: encoding never waits for warm uploads."""
from collections import OrderedDict
from threading import Lock
import logging

from recorder.storage_lock import StorageBusy, storage_lock

log = logging.getLogger(__name__)


class PreviewUploads:
    def __init__(self, cloud, limit=64):
        self.cloud, self.limit = cloud, limit
        self.lock = Lock()
        self.pending = OrderedDict()
        self.active = None

    def offer(self, identifier, path, start, *, demand=False):
        if self.cloud.has_preview(identifier):
            return False
        with self.lock:
            if self.active == identifier:
                return False
            old = self.pending.get(identifier)
            if old:
                if demand and not old[2]:
                    self.pending[identifier] = (path, start, True)
                return True
            if len(self.pending) >= self.limit:
                if not demand:
                    return False
                warm = next((k for k,v in self.pending.items() if not v[2]), None)
                if warm is None:
                    return False
                self.pending.pop(warm)
            self.pending[identifier] = (path, start, demand)
            return True

    def take(self):
        with self.lock:
            if not self.pending:
                return None
            identifier = next((k for k,v in self.pending.items() if v[2]), next(iter(self.pending)))
            self.active = identifier
            return identifier, self.pending.pop(identifier)

    def done(self):
        with self.lock:
            self.active = None

    def run(self, storage, stop):
        while not stop.is_set():
            item = self.take()
            if item is None:
                stop.wait(.2)
                continue
            identifier, (path, start, demand) = item
            try:
                with storage_lock(storage):
                    self.cloud.publish_preview(identifier, path, start, demand=demand, wait=True)
            except StorageBusy:
                # Maintenance is authoritative. Demand/warming may enqueue again.
                pass
            except Exception:
                log.warning('Optional preview upload unavailable; local media retained')
            finally:
                self.done()
