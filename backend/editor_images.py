"""Filmstrips and exact frames for the editor, generated on demand and only once.

A separate lane from video previews: its own queue, no video slot and no R2. The
files live beside the previews, with the same 24-hour lifetime, disk budget and
cleanup. Every request checks the 48-hour window and the source recording again.
"""
from datetime import UTC, datetime, timedelta
from threading import Lock
from uuid import uuid4

from fastapi import HTTPException

from backend.public_security import preview_capacity, private_file
from recorder.catalog import CatalogError, Piece, select_range
from recorder.deployment import StorageUnavailable, require_recording_capacity
from recorder.substreams import alternate_pieces
from video_worker.stills import generate_filmstrip, generate_frame

TILE_SECONDS = 10
FILMSTRIP_SECONDS = 120
QUEUE_SECONDS = 10
VERSION = 'editor-images-v1'


def tile_pieces(segments, start):
    """The recording at the middle of each tile, or None where nothing exists."""
    nearby = [s for s in segments if s.end > start and s.start < start + timedelta(seconds=FILMSTRIP_SECONDS)]
    result = []
    for index in range(FILMSTRIP_SECONDS // TILE_SECONDS):
        middle = start + timedelta(seconds=(index + .5) * TILE_SECONDS)
        segment = next((s for s in nearby if s.start <= middle < s.end), None)
        offset = (middle - segment.start).total_seconds() if segment else 0
        result.append(Piece(segment, offset, offset) if segment else None)
    return result


class EditorImages:
    def __init__(self, storage, directory, cache):
        self.storage, self.directory, self.cache = storage, directory, cache
        # A filmstrip in progress never delays the frame someone is waiting for.
        self.locks = {'filmstrip': Lock(), 'frame': Lock()}

    def _once(self, kind, court, pieces, extra, generate):
        """Return the image bytes; equal concurrent requests generate it once."""
        if any(not private_file(self.storage, piece.segment.path) for piece in pieces):
            raise HTTPException(404, 'Recording unavailable')

        def current_key():
            source = self.cache.key(court, pieces)
            return (VERSION, kind, extra, source) if source is not None else None

        def cached(key):
            identifier = self.cache.lookup(key, extension='webp')
            return (self.directory / f'{identifier}.webp').read_bytes() if identifier is not None else None

        key = current_key()
        if (data := cached(key)) is not None:
            return data
        if not self.locks[kind].acquire(timeout=QUEUE_SECONDS):
            raise HTTPException(503, 'Editor images busy. Please retry.', headers={'Retry-After': '5'})
        output = None
        try:
            if (data := cached(key)) is not None:
                return data
            if self.directory.is_symlink() or self.directory.parent.is_symlink():
                raise HTTPException(503, 'Preview storage unavailable')
            self.directory.mkdir(parents=True, exist_ok=True)
            try:
                require_recording_capacity(self.storage)
            except StorageUnavailable:
                raise HTTPException(503, 'Recording storage reserve protected') from None
            if not preview_capacity(self.directory):
                raise HTTPException(503, 'Preview storage temporarily unavailable')
            identifier = uuid4()
            output = self.directory / f'{identifier}.webp'
            generate(output)
            data = output.read_bytes()
            if key is not None and key == current_key():
                self.cache.remember(key, identifier)
            else:
                output.unlink(missing_ok=True)
            return data
        except Exception:
            if output is not None:
                output.unlink(missing_ok=True)
            raise
        finally:
            self.locks[kind].release()

    def filmstrip(self, court, segments, second):
        start = datetime.fromtimestamp(second, UTC)
        tiles = tile_pieces(segments, start)
        pieces = [tile for tile in tiles if tile is not None]
        if not pieces:
            raise HTTPException(404, 'Recording unavailable')

        def generate(output):
            chosen = tiles
            # The low-resolution stream is cheaper to read when it covers the unit.
            secondary = alternate_pieces(self.storage, court, start, start + timedelta(seconds=FILMSTRIP_SECONDS))
            if secondary is not None:
                chosen = tile_pieces([piece.segment for piece in secondary], start)
            generate_filmstrip([tile and (tile.segment.path, tile.start) for tile in chosen], output)

        return self._once('filmstrip', court, pieces, second, generate)

    def frame(self, court, segments, second, *, before):
        """Always from the original recording: this frame decides the cut."""
        moment = datetime.fromtimestamp(second, UTC)
        interval = (moment - timedelta(seconds=1), moment) if before else (moment, moment + timedelta(seconds=1))
        try:
            pieces = select_range(segments, *interval)
        except CatalogError:
            raise HTTPException(404, 'Recording unavailable') from None
        return self._once('frame', court, pieces, before, lambda output: generate_frame(pieces, output, before=before))
