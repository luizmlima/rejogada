"""One preview encode at a time, in order of arrival, skipping who gave up."""
from collections import deque
from threading import Event, Lock
import time


class PreviewTurn:
    def __init__(self):
        self.lock, self.busy, self.queue = Lock(), False, deque()

    def try_acquire(self):
        """For optional work: never while somebody is being served or waiting."""
        with self.lock:
            if self.busy or self.queue:
                return False
            self.busy = True
            return True

    def acquire(self, timeout, abandoned=None):
        with self.lock:
            if not self.busy and not self.queue:
                self.busy = True
                return True
            mine = Event()
            self.queue.append(mine)
        deadline = time.monotonic() + timeout
        while not mine.wait(max(0, min(.5, deadline - time.monotonic()))):
            if time.monotonic() >= deadline or (abandoned is not None and abandoned.is_set()):
                with self.lock:
                    if not mine.is_set():
                        self.queue.remove(mine)
                        return False
                break  # the turn arrived at the same time: it must be used or released
        if abandoned is not None and abandoned.is_set():
            self.release()
            return False
        return True

    def release(self):
        with self.lock:
            if self.queue:
                self.queue.popleft().set()  # handed over, still busy
            else:
                self.busy = False
