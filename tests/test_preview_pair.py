"""Two blocks from one reading must be the same videos as when encoded alone."""
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from video_worker import encoding, processor
from video_worker.models import ClipRange

pytestmark = pytest.mark.skipif(not shutil.which('ffmpeg'), reason='FFmpeg')


@pytest.fixture(scope='module')
def files(tmp_path_factory):
    """Two consecutive minutes with a running clock, with B-frames as some cameras send."""
    folder, found = tmp_path_factory.mktemp('minutos'), []
    for n in range(2):
        found.append(folder / f'{n}.ts')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'testsrc2=size=160x90:rate=30:duration=60,hue=h={90*n}', '-c:v', 'libx264',
                        '-preset', 'ultrafast', '-bf', '2', '-g', '45', str(found[-1])], check=True)
    return found


def frames(path):
    return subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-map', '0:v', '-f', 'framemd5', '-'], check=True, capture_output=True).stdout


def piece(path, a, b):
    return SimpleNamespace(segment=SimpleNamespace(path=path), start=a, end=b)


@pytest.mark.parametrize('canvas, offset', [(None, 0), ('854x480', 7.4)])
def test_each_block_is_identical_to_the_one_encoded_alone(files, tmp_path, monkeypatch, canvas, offset):
    monkeypatch.setenv('ARENA_VIDEO_ENCODER', 'cpu')
    monkeypatch.setenv('ARENA_CPU_VIDEO_PRESET', 'veryfast')
    # With two threads x264 itself changes from one run to the next; with one, never.
    real = processor.h264_command
    def one_thread(*args, **options):
        command = list(real(*args, **options))
        command[command.index('-threads') + 1] = '1'
        return tuple(command)
    monkeypatch.setenv('ARENA_CPU_VIDEO_THREADS', '2')
    monkeypatch.setattr(processor, 'h264_command', one_thread)
    if canvas:
        monkeypatch.setenv('ARENA_PREVIEW_CANVAS', canvas)
    first = [piece(files[0], offset, offset + 30)]
    second = [piece(files[0], offset + 30, 60)] + ([piece(files[1], 0, offset)] if offset else [])
    alone = [tmp_path / 'a.mp4', tmp_path / 'b.mp4']
    processor.generate_preview(files[0], alone[0], clip=ClipRange(offset, offset + 30))
    if offset:
        processor.generate_preview_pieces(second, alone[1])
    else:
        processor.generate_preview(files[0], alone[1], clip=ClipRange(30, 60))
    pair = [tmp_path / 'x.mp4', tmp_path / 'y.mp4']
    processor.generate_preview_pair([first, second], pair)
    for one, other in zip(alone, pair):
        assert frames(one) == frames(other)
        assert processor.probe_video(other).duration == pytest.approx(30, abs=.05)
    assert sorted(p.name for p in tmp_path.iterdir()) == ['a.mp4', 'b.mp4', 'x.mp4', 'y.mp4']


def test_it_stops_at_once_and_leaves_nothing_when_somebody_needs_the_machine(files, tmp_path, monkeypatch):
    monkeypatch.setenv('ARENA_VIDEO_ENCODER', 'cpu')
    asked = []
    blocks = [[piece(files[0], 0, 30)], [piece(files[0], 30, 60)]]
    with encoding.give_way(lambda: asked.append(1) or len(asked) > 4), pytest.raises(encoding.VideoPreempted):
        processor.generate_preview_pair(blocks, [tmp_path / 'x.mp4', tmp_path / 'y.mp4'])
    assert not list(tmp_path.iterdir()) and encoding.video_idle()


def test_the_gpu_command_uploads_and_encodes_each_block_with_the_same_options(files, tmp_path, monkeypatch):
    monkeypatch.setenv('ARENA_VIDEO_ENCODER', 'vaapi-strict')
    monkeypatch.setenv('ARENA_VAAPI_PREVIEW_RATE_CONTROL', 'vbr')
    commands = []

    def run(*args, timeout=None):
        if args[0] == 'ffprobe':
            return real(*args, timeout=timeout)
        commands.append(args)
        raise processor.VideoProcessingError('no GPU here')
    real = processor._run
    monkeypatch.setattr(processor, '_run', run)
    with pytest.raises(processor.VideoProcessingError):
        processor.generate_preview_pair([[piece(files[0], 0, 30)], [piece(files[0], 30, 60)]], [tmp_path / 'x.mp4', tmp_path / 'y.mp4'])
    command, = commands
    graph = command[command.index('-filter_complex') + 1]
    assert command.count('-i') == 1 and command.count('-vaapi_device') == 1 and command.index('-vaapi_device') < command.index('-i')
    assert command.count('h264_vaapi') == command.count('VBR') == command.count('500k') / 2 == 2
    assert graph.count('format=nv12,hwupload[out') == 2 and graph.count('REJOGADA - PREVIA') == 2
