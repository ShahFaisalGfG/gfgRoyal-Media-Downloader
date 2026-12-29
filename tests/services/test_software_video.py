"""Videos Qt's player can't decode: the clock, the pictures read from FFmpeg, and when it takes over.

FFmpeg is a small Python program here that writes plain pictures, and the player is a stand-in.
"""

import sys
import time

import pytest

pytest.importorskip("PySide6.QtMultimedia")
from PySide6.QtCore import QObject, QUrl, Signal  # noqa: E402
from PySide6.QtMultimedia import QMediaMetaData, QMediaPlayer, QVideoFrame, QVideoSink  # noqa: E402

from gfgmd.core.tools import ToolSet, ToolsMissing  # noqa: E402
from gfgmd.services import software_video  # noqa: E402
from gfgmd.services.software_video import Clock, FrameReader, SoftwareVideo, picture_command, read_header  # noqa: E402

TOOLS = ToolSet("FAKE-YT-DLP", "FAKE-FFMPEG", "FAKE-FFPROBE", "deno")
# 25 pictures a second of 50 x 20 (lines Qt may pad), each one shade brighter than the last.
PICTURES = """
import sys
out = sys.stdout.buffer
out.write(b"YUV4MPEG2 W50 H20 F25:1 Ip A1:1 C420jpeg XCOLORRANGE=LIMITED\\n")
for number in range({count}):
    out.write(b"FRAME\\n" + bytes([16 + number]) * 1000 + bytes([128]) * 500)
"""


@pytest.fixture
def ffmpeg(monkeypatch):
    """Runs the program above instead of FFmpeg; returns the places it was started at."""
    starts: list[float] = []

    def command(_ffmpeg, _path, start_ms, _side, _hdr):
        starts.append(start_ms)
        return [sys.executable, "-c", PICTURES.format(count=50)]
    monkeypatch.setattr(software_video, "picture_command", command)
    return starts


def wait_for(qapp, condition, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.005)
    return condition()


def test_the_command_keeps_the_shape_and_asks_for_plain_pictures():
    command = picture_command("ffmpeg", "a.mp4", 61500, 1280, False)
    assert command[command.index("-ss") + 1] == "61.500" and command.index("-ss") < command.index("-i")
    scale = command[command.index("-vf") + 1]
    assert "min(1280,iw)" in scale and "min(1280,ih)" in scale and "bt709" in scale and command[-3:] == ["-f", "yuv4mpegpipe", "-"]
    hdr = picture_command("ffmpeg", "a.mp4", 0, 1920, True)
    assert "yuv420p10le" in hdr and "bt2020" in hdr[hdr.index("-vf") + 1]


def test_the_header_gives_the_size_and_speed():
    assert read_header(b"YUV4MPEG2 W1080 H1920 F30000:1001 Ip A1:1 C420jpeg\n") == (1080, 1920, pytest.approx(29.97, abs=0.01))
    with pytest.raises(ValueError):
        read_header(b"")


def test_the_clock_runs_between_reports_and_notices_a_seek():
    clock = Clock()
    assert clock.read(1000, 1.0, 10.0) == (1000, False)
    assert clock.read(1000, 1.0, 10.02) == (pytest.approx(1020), False)
    assert clock.read(1050, 1.0, 10.05) == (1050, False)
    assert clock.read(1050, 0.0, 11.0) == (1050, False)  # paused for a while
    assert clock.read(1060, 1.0, 11.02) == (1060, False)
    assert clock.read(9000, 1.0, 11.05) == (9000, True)
    assert clock.read(9080, 2.0, 11.09) == (9080, False)


def test_pictures_arrive_with_their_times(ffmpeg):
    reader = FrameReader(TOOLS, "a.mp4", 2000, 1920, "")
    reader.start()
    first, second = reader.frames.get(timeout=15), reader.frames.get(timeout=15)
    assert (first[0], second[0]) == (2000, 2040) and first[1].size().toTuple() == (50, 20)
    assert second[1].map(QVideoFrame.MapMode.ReadOnly)
    line = second[1].bytesPerLine(0)
    assert bytes(second[1].bits(0)[line:line + 50]) == bytes([17]) * 50  # its second line
    second[1].unmap()
    process = reader._process
    reader.stop()  # while it waits for room
    assert not reader.is_alive() and process is not None and process.poll() is not None


class FakePlayer(QObject):
    """What SoftwareVideo uses of QMediaPlayer."""

    sourceChanged = Signal(QUrl)
    positionChanged = Signal(int)
    mediaStatusChanged = Signal(QMediaPlayer.MediaStatus)

    def __init__(self, sound: bool = True) -> None:
        super().__init__()
        self.place, self.sound, self.sink, self.track, self.url = 0, sound, None, 0, QUrl.fromLocalFile("C:/a.mp4")
        self.state = QMediaPlayer.PlaybackState.PlayingState
        self.data = QMediaMetaData()

    def metaData(self): return self.data
    def hasVideo(self): return True
    def hasAudio(self): return self.sound
    def duration(self): return 60_000
    def playbackRate(self): return 1.0
    def playbackState(self): return self.state
    def position(self): return self.place
    def source(self): return self.url
    def setVideoSink(self, sink): self.sink = sink
    def setActiveVideoTrack(self, track): self.track = track
    def play(self): self.state = QMediaPlayer.PlaybackState.PlayingState

    def setSource(self, url):
        self.url = url
        self.sourceChanged.emit(url)

    def move(self, place):
        self.place = place
        self.positionChanged.emit(place)


@pytest.fixture
def window(qapp):
    """A player without pictures of its own, and the SoftwareVideo that watches it."""
    made = []

    def make(sound: bool = True, tools=lambda: TOOLS):
        video, player, sink, spare = SoftwareVideo(tools), FakePlayer(sound), QVideoSink(), QVideoSink()
        video.attach(player, sink, spare)
        shown: list[QVideoFrame] = []
        sink.videoFrameChanged.connect(lambda frame: shown.append(frame) if frame.isValid() else None)
        made.append((video, player, sink, spare))
        return video, player, sink, shown
    yield make
    for video, *_rest in made:
        video.shutdown()


def test_a_video_without_a_picture_is_taken_over_and_let_go(qapp, window, ffmpeg):
    video, player, sink, shown = window()
    player.move(0)
    player.move(500)
    assert not video.active
    player.move(700)
    assert video.active and player.sink is not sink and player.track == -1
    assert wait_for(qapp, lambda: len(shown) > 0)
    player.move(30_000)  # a seek
    assert wait_for(qapp, lambda: len(ffmpeg) == 2) and ffmpeg[1] >= 30_000
    reader = video._reader
    player.setSource(QUrl())
    assert not video.active and player.sink is sink and reader is not None and not reader.is_alive()


def test_a_video_that_shows_is_left_alone(window, ffmpeg):
    video, player, sink, _shown = window()
    from PySide6.QtCore import QSize
    from PySide6.QtMultimedia import QVideoFrameFormat
    player.move(0)
    sink.setVideoFrame(QVideoFrame(QVideoFrameFormat(QSize(16, 16), QVideoFrameFormat.PixelFormat.Format_NV12)))
    player.move(5000)
    assert not video.active and not video.holdsEnd() and ffmpeg == []


def test_a_silent_video_plays_against_a_silent_track(qapp, window, ffmpeg, monkeypatch, tmp_path):
    silence = tmp_path / "silence.flac"
    silence.write_bytes(b"x")
    lengths = []
    monkeypatch.setattr(software_video, "make_silence", lambda _ffmpeg, length: lengths.append(length) or str(silence))
    video, player, _sink, shown = window(sound=False)
    assert video.holdsEnd()  # the player ended at once, having nothing to play
    assert wait_for(qapp, lambda: video.active) and lengths == [60_000] and not video.holdsEnd()
    assert player.url == QUrl.fromLocalFile(str(silence)) and wait_for(qapp, lambda: len(shown) > 0)
    player.setSource(QUrl())
    assert not video.active and not silence.exists()


def test_without_ffmpeg_the_window_is_told(window):
    def missing():
        raise ToolsMissing(["ffmpeg"])
    video, player, _sink, _shown = window(tools=missing)
    failures = []
    video.failed.connect(lambda: failures.append(True))
    player.move(0)
    player.move(1000)
    player.move(2000)
    assert failures == [True] and not video.active


def test_a_file_ffmpeg_cant_read_either_is_told_too(qapp, window, monkeypatch):
    monkeypatch.setattr(software_video, "picture_command", lambda *_args: [sys.executable, "-c", "pass"])
    video, player, _sink, _shown = window()
    failures = []
    video.failed.connect(lambda: failures.append(True))
    player.move(0)
    player.move(1000)
    assert wait_for(qapp, lambda: bool(failures)) and failures == [True]
