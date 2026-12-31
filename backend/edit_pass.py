"""Fifteen more minutes for a visitor who was already editing an expiring recording.

The server signs which court and clock hour were being edited, and when. A pass
only covers a moment of the recording that was still public when it was issued,
until 48 hours and 15 minutes after that moment. Both limits come from the
recording, so nothing the visitor does later can move them: a newer pass covers
less, never more. Nothing is stored, and no account or address is involved.
"""
import hashlib
import hmac
from math import ceil
import re
import secrets

GRACE_SECONDS = 15 * 60
HEADER = 'X-Edit-Pass'
MAX_PASSES = 4  # one minute more than 15 can only touch two clock hours
PASS = re.compile(r'([0-9]{1,10})\.([0-9]{1,10})\.([0-9a-f]{64})')


class EditPasses:
    def __init__(self, window_seconds, grace=GRACE_SECONDS):
        self.window, self.grace = window_seconds, grace
        self.key = secrets.token_bytes(32)  # a restart withdraws every pass

    def _signature(self, court, hour, issued):
        return hmac.new(self.key, f'edit/{court}/{hour}/{issued}'.encode(), hashlib.sha256).hexdigest()

    def issue(self, court, start, now):
        hour, issued = int(start // 3600), ceil(now)
        return f'{hour}.{issued}.{self._signature(court, hour, issued)}'

    def allows(self, court, start, now, passes):
        """May this start be used although it left the public window?"""
        limit = start + self.window
        if passes is None or now > limit + self.grace:
            return False
        for value in passes.split(',', MAX_PASSES)[:MAX_PASSES]:
            match = PASS.fullmatch(value.strip())
            if match is None:
                continue
            hour, issued = int(match[1]), int(match[2])
            if (hmac.compare_digest(self._signature(court, hour, issued), match[3])
                    and hour == int(start // 3600) and issued <= limit):
                return True
        return False
