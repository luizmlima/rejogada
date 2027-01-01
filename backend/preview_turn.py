"""Preview encodes in order of arrival, one at a time unless `lanes` allows two.
Who gave up is skipped.

What waits is the block of video, not each visitor: everybody asking for the block
that has just been prepared is served at once, and who waited too long or found the
server full keeps the original place of that block for a short while.
"""
from threading import Event, Lock
import time

# Longer than the pause between two tries of the page (previewRetry.mjs).
KEEP_SECONDS = 30
# A block asked while the player still has 30 s to show counts as if asked this much
# later. It never waits forever: after that, it is as old as the others.
AHEAD_DELAY = 15
MAX_KEPT = 64


class Waiter:
    def __init__(self, key, arrival):
        self.key, self.arrival, self.event, self.prepared = key, arrival, Event(), False


class PreviewTurn:
    def __init__(self, clock=time.monotonic, lanes=lambda: 1):
        self.lock, self.queue, self.clock, self.lanes = Lock(), [], clock, lanes
        self.running = []  # blocks of each encode under way
        self.optional = False  # the one under way is work in advance
        self.asked = float('-inf')  # last time a visitor needed an encode
        self.kept = {}  # block: (arrival, until when the place is kept)

    @property
    def busy(self):
        return bool(self.running)

    def _advance(self):
        """Called with the lock held. Hand the free places to who may use them now."""
        while self.queue:
            if self.running and (self.optional or len(self.running) >= self.lanes()):
                return
            # Nobody encodes a block that is already being encoded.
            under_way = {key for keys in self.running for key in keys if key is not None}
            following = next((w for w in self.queue if w.key not in under_way), None)
            if following is None:
                return
            self.queue.remove(following)
            self.kept.pop(following.key, None)
            self.running.append({following.key})
            following.event.set()

    def together(self):
        with self.lock:
            return len(self.running) > 1

    def spare(self, key):
        """Is this the newest of two at the same time, the one that gives way to a purchase?"""
        with self.lock:
            return len(self.running) > 1 and key in self.running[-1]

    def also(self, key):
        """The work in advance under way prepares this block too."""
        with self.lock:
            self.running[0].add(key)

    def _arrival(self, key, delay=0):
        """Called with the lock held. The oldest claim still valid for this block."""
        now = self.clock()
        self.kept = {k: v for k, v in self.kept.items() if v[1] > now}
        if key is None:
            return now + delay
        known = [w.arrival for w in self.queue if w.key == key]
        if key in self.kept:
            known.append(self.kept[key][0])
        return min([*known, now + delay])

    def _keep(self, key, arrival):
        if key is not None and (key in self.kept or len(self.kept) < MAX_KEPT):
            self.kept[key] = arrival, self.clock() + KEEP_SECONDS

    def keep(self, key, delay=0):
        """For who could not even wait here: remember when the block was first asked."""
        with self.lock:
            self._keep(key, self._arrival(key, delay))

    def quiet(self, seconds):
        """Nobody served, waiting, or needing an encode for this long."""
        with self.lock:
            return not self.busy and not self.queue and self.clock() - self.asked >= seconds

    def wanted(self, keys):
        """(somebody waits for one of these blocks, somebody waits for another one)"""
        with self.lock:
            mine = any(w.key in keys for w in self.queue)
            return mine, any(w.key not in keys for w in self.queue)

    def try_acquire(self, key=None):
        """For optional work: never while somebody is being served or waiting."""
        with self.lock:
            if self.busy or self.queue:
                return False
            self.running.append({key})
            self.optional = True
            return True

    def acquire(self, timeout, abandoned=None, key=None, delay=0):
        """True: it is this caller's turn, to be released. None: somebody else has just
        prepared the same block. False: gave up or waited too long."""
        with self.lock:
            arrival = self._arrival(key, delay)
            for other in self.queue:
                if key is not None and other.key == key:
                    other.arrival = min(other.arrival, arrival)
            self.asked = self.clock()
            mine = Waiter(key, arrival)
            self.queue.append(mine)
            self.queue.sort(key=lambda w: w.arrival)  # stable: ties keep their order
            self._advance()
        gone = lambda: abandoned is not None and abandoned.is_set()
        deadline = time.monotonic() + timeout
        while not mine.event.wait(max(0, min(.5, deadline - time.monotonic()))):
            if time.monotonic() >= deadline or gone():
                with self.lock:
                    if not mine.event.is_set():
                        self.queue.remove(mine)
                        if not gone():
                            self._keep(key, arrival)
                        return False
                break  # the turn arrived at the same time: it must be used or released
            with self.lock:
                self._advance()  # a second place may have opened meanwhile
        if mine.prepared:
            return None
        if gone():
            self.release(held=key)
            return False
        return True

    def release(self, *prepared, held=None):
        """`prepared` are the blocks now ready: nobody else needs a turn for them.
        `held` is the block of the turn being returned."""
        with self.lock:
            for key in prepared:
                self.kept.pop(key, None)
                for waiter in [w for w in self.queue if w.key == key]:
                    self.queue.remove(waiter)
                    waiter.prepared = True
                    waiter.event.set()
            if self.running:
                self.running.pop(next((i for i, keys in enumerate(self.running) if held in keys), 0))
            self.optional = False
            self._advance()
