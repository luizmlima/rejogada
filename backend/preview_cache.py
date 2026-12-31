"""Bounded reuse of protected previews, including across API restarts."""
from collections import OrderedDict
from contextlib import closing
import hashlib
import logging
import os
from pathlib import Path
import sqlite3
from uuid import UUID
from threading import RLock
import time

from backend.public_security import PREVIEW_SPARE_SECONDS, PREVIEW_TTL_SECONDS, preview_shortage, private_file

log = logging.getLogger(__name__)
# Change this version when the watermark/filter/encoding semantics change.
PROFILE_VERSION = 'protected-preview-v4-fragmented'
# Longer than any playback of a 60-second block, including retries.
EVICTION_GRACE_SECONDS = 15 * 60
EVICTION_LOW_WATERMARK = 0.9
PROFILE_SETTINGS = ('ARENA_PREVIEW_BITRATE_KBPS', 'ARENA_VIDEO_ENCODER',
                    'ARENA_VAAPI_PREVIEW_RATE_CONTROL', 'ARENA_VAAPI_PREVIEW_QP',
                    'ARENA_VAAPI_DEVICE', 'ARENA_PREVIEW_SINGLE_PASS', 'ARENA_STREAM_COPY',
                    'ARENA_VAAPI_QP', 'ARENA_PREVIEW_MULTIPASS', 'ARENA_USE_SUBSTREAM',
                    'ARENA_PREVIEW_CANVAS', 'ARENA_PREVIEW_SUBSTREAM_OFFSETS',
                    'ARENA_CPU_VIDEO_PRESET', 'ARENA_CPU_VIDEO_THREADS')


class PreviewCache:
    """Called under the API preview lock; cache failure falls back to encoding.

    Only opaque UUIDs and hashes are persisted. Media is still served using the
    existing path, authorization boundary, TTL and disk admission policy.
    """

    def __init__(self, storage: Path, directory: Path, *, max_entries: int = 4096):
        self.storage = storage
        self.directory = directory
        self.index = directory.parent / 'reuse.sqlite3'
        self.max_entries = max_entries
        self.lock = RLock()
        self.entries: OrderedDict[tuple, UUID] = OrderedDict()
        self.used: OrderedDict[UUID, float] = OrderedDict()

    def touch(self, identifier):
        """Record actual use; the file mtime stays the origin of its TTL."""
        with self.lock:
            self.used[identifier] = time.time()
            self.used.move_to_end(identifier)
            while len(self.used) > self.max_entries:
                self.used.popitem(last=False)

    def reclaim(self, limit, *, background=False):
        """Free disposable previews. Caller holds the preview lock.

        Expired files go first, then the ones older than a day and at last the
        recent ones, least recently used first, down to a low watermark so that
        a full cache does not evict on every request. Optional warming stops
        before the recent ones. Files used within the grace period may still be
        playing and are never removed. A disk below its free reserve also gives
        up previews older than a day, even when the budget is not full.
        Only regular files with a preview name are considered.
        """
        now = time.time()
        if self.directory.is_symlink() or self.directory.parent.is_symlink():
            return 0
        expired, spare, idle, total = [], [], [], 0
        for path in self.directory.iterdir():
            if path.is_symlink() or not path.is_file():
                continue
            stat = path.stat()
            total += stat.st_size
            if path.suffix not in ('.mp4', '.jpg', '.webp'):
                continue
            try:
                identifier = UUID(path.stem)
            except ValueError:
                continue
            with self.lock:
                last = max(stat.st_mtime, self.used.get(identifier, 0))
            if stat.st_mtime <= now - PREVIEW_TTL_SECONDS:
                expired.append((last, path, stat.st_size))
            elif last <= now - EVICTION_GRACE_SECONDS:
                group = spare if stat.st_mtime <= now - PREVIEW_SPARE_SECONDS else idle
                group.append((last, path, stat.st_size))
        target = limit * EVICTION_LOW_WATERMARK
        shortage = preview_shortage(self.directory)
        removed = 0
        for group in (expired, spare) if background else (expired, spare, idle):
            for _, path, size in sorted(group, key=lambda item: item[0]):
                if group is not expired and total <= target and (group is idle or shortage <= 0):
                    break
                path.unlink(missing_ok=True)
                total -= size
                shortage -= size
                removed += 1
        if removed:
            log.info('Preview cache reclaimed %d files; %d bytes remain', removed, total)
        return removed

    def key(self, court, pieces):
        """Bind a preview to its exact interval, sources and encoding profile."""
        parts = []
        try:
            for piece in pieces:
                source = piece.segment.path
                if not private_file(self.storage, source):
                    return None
                stat = source.stat()
                parts.append((source, stat.st_dev, stat.st_ino, stat.st_size,
                              stat.st_mtime_ns, stat.st_ctime_ns,
                              piece.segment.start, piece.segment.end, piece.start, piece.end))
        except OSError:
            return None
        profile = (PROFILE_VERSION, tuple((name, os.environ.get(name)) for name in PROFILE_SETTINGS))
        return (profile, court, tuple(parts)) if parts else None

    def _digest(self, key):
        return hashlib.sha256(repr(key).encode('utf-8')).hexdigest()

    def _connect(self):
        if self.index.parent.is_symlink() or self.index.is_symlink():
            raise OSError('Unsafe preview index')
        self.index.parent.mkdir(parents=True, exist_ok=True)
        # SQLite can create auxiliary files; do not follow preexisting symlinks.
        if any(Path(str(self.index)+suffix).is_symlink() for suffix in ('-journal', '-wal', '-shm')):
            raise OSError('Unsafe preview index auxiliary file')
        db = sqlite3.connect(self.index, timeout=0.25)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS preview_reuse '
                       '(digest TEXT PRIMARY KEY, identifier TEXT NOT NULL, created REAL NOT NULL)')
            db.commit()
            return db
        except Exception:
            db.close()
            raise

    def _disk_lookup(self, key):
        try:
            with closing(self._connect()) as db:
                row = db.execute('SELECT identifier FROM preview_reuse WHERE digest=? AND created>?',
                                 (self._digest(key), time.time()-PREVIEW_TTL_SECONDS)).fetchone()
                return UUID(row[0]) if row else None
        except (OSError, sqlite3.Error, ValueError, TypeError):
            log.warning('Preview reuse index unavailable; using local memory cache')
            return None

    def _remember_memory(self, key, identifier):
        with self.lock:
            self.entries[key] = identifier
            self.entries.move_to_end(key)
            while len(self.entries) > self.max_entries:
                self.entries.popitem(last=False)

    def lookup(self, key, *, extension='mp4', touch=True):
        if key is None:
            return None
        with self.lock:
            identifier = self.entries.get(key)
        identifier = identifier or self._disk_lookup(key)
        if identifier is None:
            return None
        path = self.directory / f'{identifier}.{extension}'
        try:
            if private_file(self.storage, path):
                stat = path.stat()
                if stat.st_size > 0 and stat.st_mtime > time.time() - PREVIEW_TTL_SECONDS:
                    self._remember_memory(key, identifier)
                    if touch:  # checking what is already prepared is not using it
                        self.touch(identifier)
                    return identifier
        except OSError:
            pass
        with self.lock:
            self.entries.pop(key, None)
        return None

    def remember(self, key, identifier):
        if key is None:
            return
        self._remember_memory(key, identifier)
        now = time.time()
        try:
            with closing(self._connect()) as db, db:
                db.execute('DELETE FROM preview_reuse WHERE created<=?', (now-PREVIEW_TTL_SECONDS,))
                db.execute('INSERT OR REPLACE INTO preview_reuse VALUES (?, ?, ?)',
                           (self._digest(key), str(identifier), now))
                db.execute('DELETE FROM preview_reuse WHERE digest IN '
                           '(SELECT digest FROM preview_reuse ORDER BY created DESC, digest DESC LIMIT -1 OFFSET ?)',
                           (self.max_entries,))
        except (OSError, sqlite3.Error):
            log.warning('Could not persist preview reuse index; keeping memory cache')
