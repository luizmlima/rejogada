import subprocess
from pathlib import Path

import pytest

from video_worker import (
    ClipRange, InvalidSelectionError, VideoProcessingError,
    generate_preview, probe_video,
)


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("video") / "source.mp4"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "color=red:size=640x540:rate=25:duration=2",
        "-f", "lavfi", "-i", "color=blue:size=640x540:rate=25:duration=2",
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
        "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path),
    ], check=True)
    return path


def test_probe(source: Path) -> None:
    info = probe_video(source)
    assert info.duration == pytest.approx(4, abs=0.04)
    assert (info.width, info.height, info.codec) == (640, 540, "h264")


@pytest.mark.parametrize("start,end", [(-1, 2), (2, 1), (1, 1), (float("nan"), 2)])
def test_invalid_clip(start: float, end: float) -> None:
    with pytest.raises(InvalidSelectionError):
        ClipRange(start, end)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(VideoProcessingError):
        probe_video(tmp_path / "missing.mp4")


def test_preview(source: Path, tmp_path: Path) -> None:
    out = generate_preview(source, tmp_path / "preview.mp4")
    info = probe_video(out)
    assert info.height == 480
    assert info.duration == pytest.approx(4, abs=0.08)
    # An initialization segment and media fragments are required for MSE.
    data = out.read_bytes()
    assert b"moov" in data and b"moof" in data and b"mdat" in data


def test_trimmed_preview_duration_content_and_watermark(source, tmp_path):
    out = generate_preview(source, tmp_path / 'trimmed.mp4', clip=ClipRange(2.2, 3.4))
    info = probe_video(out)
    assert info.duration == pytest.approx(1.2, abs=0.12)
    assert (info.width, info.height, info.codec) == (854, 480, 'h264')
    # A source frame is uniformly blue; bright pixels in the centre establish
    # that the watermark was burned into the decoded output, not just metadata.
    raw = subprocess.check_output(['ffmpeg','-v','error','-i',str(out),'-frames:v','1',
                                   '-pix_fmt','rgb24','-f','rawvideo','-'])
    assert len(raw) == info.width * info.height * 3
    side = 3 * (info.width // 2)  # the source is narrower: black bars, then the picture
    assert max(raw[:3]) < 30 and raw[side+2] > 200 and raw[side] < 60
    assert any(raw[i] > 100 and raw[i+1] > 100 for i in range(0,len(raw),3))
    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(out),'-f','null','-'],check=True)


def test_trimmed_preview_rejects_out_of_bounds(source, tmp_path):
    out = tmp_path / 'bad.mp4'
    with pytest.raises(InvalidSelectionError):
        generate_preview(source, out, clip=ClipRange(3, 5))
    assert not out.exists()


def test_trimmed_preview_never_overwrites_source(source):
    with pytest.raises(InvalidSelectionError):
        generate_preview(source, source, clip=ClipRange(0, 1))


def test_trimmed_preview_rejects_bad_encoded_duration(source, tmp_path, monkeypatch):
    import video_worker.processor as processor
    from video_worker.models import VideoInfo
    original = processor.probe_video
    monkeypatch.setattr(processor, 'probe_video', lambda p: original(p) if Path(p) == source else VideoInfo(0.2, 568, 480, 'h264'))
    out = tmp_path / 'invalid.mp4'
    with pytest.raises(VideoProcessingError, match='duration'):
        generate_preview(source, out, clip=ClipRange(0, 1))
    assert not out.exists()
    assert not list(tmp_path.iterdir())
