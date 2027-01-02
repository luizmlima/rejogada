"""Opt-in H.264 hardware encoding, with operation-level software fallback."""
from __future__ import annotations

import logging
import os
import subprocess
import time
from collections.abc import Callable, Sequence
from typing import TypeVar
from threading import BoundedSemaphore, Lock
from contextlib import contextmanager
from contextvars import ContextVar

T = TypeVar('T')
logger = logging.getLogger(__name__)
_slots_lock = Lock()
_slots = None
_running = 0
_waiting = 0
_purchases = 0
_background = ContextVar('background_video', default=False)
_give_way = ContextVar('give_way', default=None)


# Completed operations since this process started, for the private panel only.
_results = {'hardware': 0, 'software': 0, 'fallback': 0, 'failed': 0}
_last_result = None


def _record(result):
    global _last_result
    with _slots_lock:
        _results[result] += 1
        _last_result = result


def encoder_status() -> dict:
    mode = os.environ.get('ARENA_VIDEO_ENCODER', 'cpu').lower()
    device = os.environ.get('ARENA_VAAPI_DEVICE', '/dev/dri/renderD128')
    with _slots_lock:
        return dict(_results) | {'mode': mode, 'last_result': _last_result,
                                 'device_present': os.path.exists(device) if mode != 'cpu' else None}


class VideoBusy(RuntimeError):
    pass


class VideoPreempted(VideoBusy):
    """Optional work stopped halfway because somebody needs the machine now."""


@contextmanager
def give_way(needed: Callable[[], bool]):
    """Optional work inside may be stopped, and discarded, as soon as `needed()` is true."""
    token = _give_way.set(needed)
    try:
        yield
    finally:
        _give_way.reset(token)


def run_process(args, *, timeout):
    """subprocess.run for media commands; the same exceptions, plus VideoPreempted."""
    needed = _give_way.get()
    if needed is None:
        return subprocess.run(args, check=True, capture_output=True, text=True, timeout=timeout)
    if needed():
        raise VideoPreempted('Video processing gave way')
    deadline = time.monotonic() + timeout
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
        try:
            while True:
                try:
                    out, err = process.communicate(timeout=.1)
                    break
                except subprocess.TimeoutExpired:
                    if needed():
                        raise VideoPreempted('Video processing gave way') from None
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(args, timeout) from None
        except BaseException:
            process.kill()
            raise
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, args, out, err)
    return subprocess.CompletedProcess(args, 0, out, err)


@contextmanager
def background_video():
    token = _background.set(True)
    try:
        yield
    finally:
        _background.reset(token)


def subprocess_command(args):
    # Only the optional warming job is niced; never change recorder priority.
    if _background.get() and args[0] == 'ffmpeg':
        return ('nice', '-n', '10', *args)
    return args



def video_idle() -> bool:
    """No encode of any kind running in this process now."""
    with _slots_lock:
        return _running == 0


@contextmanager
def purchase():
    """A paid export under way, also between its operations."""
    global _purchases
    with _slots_lock:
        _purchases += 1
    try:
        yield
    finally:
        with _slots_lock:
            _purchases -= 1


def exporting() -> bool:
    with _slots_lock:
        return _purchases > 0


def video_free() -> bool:
    """A slot to spare, and no purchase that could need it."""
    with _slots_lock:
        return not _purchases and not _waiting and _running < int(os.environ.get('ARENA_VIDEO_CONCURRENCY', '2'))


def video_wanted() -> bool:
    """A purchase or a visitor is waiting for a slot."""
    with _slots_lock:
        return _waiting > 0


@contextmanager
def video_slot():
    """Bound expensive work per process; never hold a slot across nested operations."""
    global _slots, _running, _waiting
    with _slots_lock:
        if _slots is None:
            limit = int(os.environ.get('ARENA_VIDEO_CONCURRENCY', '2'))
            if not 1 <= limit <= 8:
                raise ValueError('ARENA_VIDEO_CONCURRENCY must be between 1 and 8')
            _slots = BoundedSemaphore(limit)
        slot = _slots
    if not slot.acquire(blocking=False):
        if _background.get():
            raise VideoBusy('Video processing busy')
        with _slots_lock:
            _waiting += 1
        try:
            slot.acquire()
        finally:
            with _slots_lock:
                _waiting -= 1
    with _slots_lock:
        _running += 1
    try:
        yield
    finally:
        with _slots_lock:
            _running -= 1
        slot.release()


def _qp(name: str, default: int) -> str:
    value = int(os.environ.get(name, str(default)))
    if not 0 <= value <= 51:
        raise ValueError(f'{name} must be between 0 and 51')
    return str(value)


def purchase_qp() -> int:
    """Compression of purchased videos in high quality: higher means smaller files."""
    return int(_qp('ARENA_VAAPI_QP', 28))


def purchase_crf() -> int:
    """The same choice on the scale of the CPU encoder, for when the GPU fails.

    One setting moves both. Two points below keeps the sizes close and the fallback slightly
    sharper: docs/benchmarks/qualidade-2027-01-02.
    """
    return max(0, purchase_qp() - 2)


def h264_command(args: Sequence[str], encoder: str, *, preview: bool = False, social: bool = False) -> tuple[str, ...]:
    """Keep the established CPU command unchanged; translate only encode options."""
    if encoder == 'cpu':
        cmd = list(args)
        threads = os.environ.get('ARENA_CPU_VIDEO_THREADS')
        if threads is not None and '-threads' not in cmd:
            if not threads.isdigit() or not 1 <= int(threads) <= 8:
                raise ValueError('ARENA_CPU_VIDEO_THREADS must be between 1 and 8')
            cmd[-1:-1] = ['-threads', threads]
        preset = os.environ.get('ARENA_CPU_VIDEO_PRESET')
        if preset is not None and '-preset' in cmd:
            if preset not in ('fast', 'veryfast', 'faster'):
                raise ValueError('Invalid CPU video preset')
            cmd[cmd.index('-preset')+1] = preset
        if social and '-b:v' in cmd:
            index = cmd.index('-b:v')
            del cmd[index:index + 2]
        return tuple(cmd)
    if encoder != 'vaapi' or args[0] != 'ffmpeg' or 'libx264' not in args:
        raise ValueError('Expected a libx264 FFmpeg command and a supported encoder')
    cmd = list(args)
    if '-vf' in cmd:
        filter_index = cmd.index('-vf') + 1
        cmd[filter_index] += ',format=nv12,hwupload'
    else:
        filter_index = cmd.index('-filter_complex') + 1
        if not cmd[filter_index].endswith('[out]'):
            raise ValueError('Expected a final [out] video filter')
        cmd[filter_index] = cmd[filter_index][:-5] + ',format=nv12,hwupload[out]'
    cmd[cmd.index('libx264')] = 'h264_vaapi'
    # Previews and social copies have a size to respect; originals, a quality.
    bounded = preview or social
    remove = ('-preset', '-crf', '-pix_fmt')
    if not bounded:
        remove += ('-b:v', '-maxrate', '-bufsize')
    elif not all(flag in cmd for flag in ('-b:v', '-maxrate', '-bufsize')):
        raise ValueError('VBR preview requires explicit bitrate, maximum rate and buffer size')
    for flag in remove:
        if flag in cmd:
            index = cmd.index(flag)
            del cmd[index:index + 2]
    index = cmd.index('h264_vaapi') + 1
    if bounded:
        cmd[index:index] = ['-rc_mode', 'VBR']
    else:
        cmd[index:index] = ['-rc_mode', 'CQP', '-qp', str(purchase_qp())]
    cmd[1:1] = ['-vaapi_device', os.environ.get('ARENA_VAAPI_DEVICE', '/dev/dri/renderD128')]
    return tuple(cmd)


def with_encoder(operation: Callable[[str], T], errors: tuple[type[Exception], ...]) -> T:
    """Bound concurrent exports and retry the whole operation on CPU if needed."""
    with video_slot():
        return _with_encoder(operation, errors)


def _with_encoder(operation: Callable[[str], T], errors: tuple[type[Exception], ...]) -> T:
    mode = os.environ.get('ARENA_VIDEO_ENCODER', 'cpu').lower()
    if mode == 'cpu':
        result = operation('cpu')
        _record('software')
        return result
    if mode not in ('vaapi', 'vaapi-strict'):
        raise ValueError('ARENA_VIDEO_ENCODER must be cpu, vaapi or vaapi-strict')
    try:
        result = operation('vaapi')
        if os.environ.get('ARENA_PREVIEW_DIAGNOSTICS') == '1':
            logger.info('VAAPI operation completed')
        _record('hardware')
        return result
    except errors as exc:
        if mode == 'vaapi-strict':
            _record('failed')
            raise
        logger.warning('VAAPI export failed; retrying entire export on CPU: %s', exc)
        result = operation('cpu')
        _record('fallback')
        return result
