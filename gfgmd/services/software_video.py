# software_video.py - the picture of a video Qt's player can't decode, from the app's own FFmpeg
#
# The FFmpeg inside Qt decodes AV1 on the graphics card only, so on a PC whose card can't, a video in
# AV1 (much of YouTube) plays its sound over a black window, without an error. When a playing video
# shows no picture, SoftwareVideo turns the player's own video track off and has the app's FFmpeg,
# which decodes everything on the processor, write plain pictures to a pipe. The player keeps the sound,
# the controls, and the time; each picture is shown when the player's clock reaches it. A video without
# sound has no clock once its picture is off, so the player gets a silent track of the same length.
#
# FFmpeg starts again at the new place after a seek. On a PC too slow for the video, the picture gets
# smaller until it keeps up.

from __future__ import annotations

import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO

from PySide6.QtCore import Property, QObject, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtMultimedia import QMediaMetaData, QMediaPlayer, QVideoFrame, QVideoFrameFormat, QVideoSink

from gfgmd.core.platform import hidden_window_flags
from gfgmd.core.tools import ToolSet, ToolsMissing
from gfgmd.services.tasks import TaskRunner
from gfgmd.utils.logging import write_log

# How far a video plays without a picture before FFmpeg takes over.
PATIENCE_MS = 600
# The longer side of the picture, at most; the next one is taken when the PC can't keep up.
SIDES = (1920, 1280, 854)
MAX_FPS = 60
# A clock this far from where it should be was moved by a seek.
JUMP_MS = 400
# Falling this far behind, this long after a start, means the PC can't keep up.
LATE_MS = 1000
SETTLE_S = 4.0
# FFmpeg starts this far ahead of the sound at first, and then as far as its last start took.
FIRST_LEAD_MS = 500
MOST_LEAD_MS = 1500
# A held slider asks for many places; FFmpeg starts again at most this often.
SEEK_PAUSE_S = 0.15
_BUFFERED = 6
# The pipe holds about a picture and a half: Windows' own size, 4 KB, would take hundreds of reads a picture.
_PIPE_BYTES = 4 * 1024 * 1024
# A PC that is behind still shows a picture this often.
_LATE_SHOW_S = 0.2
_TICK_MS = 5
_PAUSED_TICK_MS = 40
# FFmpeg's names of the two HDR kinds.
_HDR = {"smpte2084": QVideoFrameFormat.ColorTransfer.ColorTransfer_ST2084,
        "arib-std-b67": QVideoFrameFormat.ColorTransfer.ColorTransfer_STD_B67}


def picture_command(ffmpeg: str, path: str, start_ms: float, side: int, hdr: bool) -> list[str]:
    """The FFmpeg command that writes a video's pictures from `start_ms` on as YUV4MPEG2, `side` at most."""
    space, pixels = ("bt2020", ["-pix_fmt", "yuv420p10le", "-strict", "-1"]) if hdr else ("bt709", ["-pix_fmt", "yuv420p"])
    scale = (f"scale=w='trunc(iw*sar/2)*2':h=ih,scale=w='min({side},iw)':h='min({side},ih)'"
             f":force_original_aspect_ratio=decrease:force_divisible_by=2:out_color_matrix={space}:out_range=tv,setsar=1")
    return [ffmpeg, "-v", "error", "-nostdin", "-ss", f"{start_ms / 1000:.3f}", "-i", path, "-map", "0:V:0", "-an", "-sn",
            "-dn", "-vf", scale, *pixels, "-fps_mode", "cfr", "-fpsmax", str(MAX_FPS), "-f", "yuv4mpegpipe", "-"]


def read_header(line: bytes) -> tuple[int, int, float]:
    """The width, height, and frames per second a YUV4MPEG2 stream starts with; ValueError when it has none."""
    fields = line.decode("ascii", "replace").split()
    if not fields or fields[0] != "YUV4MPEG2":
        raise ValueError("FFmpeg wrote no pictures")
    named = {field[0]: field[1:] for field in fields[1:]}
    above, _, below = named["F"].partition(":")
    return int(named["W"]), int(named["H"]), int(above) / int(below or 1)


def _transfer(ffprobe: str, path: str) -> str:
    """How the video codes brightness, as FFmpeg names it ("" when it doesn't say)."""
    try:
        result = subprocess.run([ffprobe, "-v", "error", "-select_streams", "V:0", "-show_entries", "stream=color_transfer",
                                 "-of", "default=nw=1:nk=1", path], capture_output=True, text=True, check=False, timeout=20,
                                creationflags=hidden_window_flags())
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip()


def _start_ffmpeg(command: list[str]) -> tuple[subprocess.Popen[bytes], IO[bytes]]:
    """Start FFmpeg with a large pipe for its output; returns it and the end to read."""
    if sys.platform == "win32":
        import _winapi
        import msvcrt
        reading, writing = (msvcrt.open_osfhandle(handle, os.O_BINARY) for handle in _winapi.CreatePipe(None, _PIPE_BYTES))
    else:
        reading, writing = os.pipe()
    pipe = open(reading, "rb", buffering=0)
    try:
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=writing, stderr=subprocess.DEVNULL,
                                creationflags=hidden_window_flags()), pipe
    except BaseException:
        pipe.close()
        raise
    finally:
        os.close(writing)


class Clock:
    """The player's time between its reports, which come some 20 times a second."""

    def __init__(self) -> None:
        self._raw = -1.0
        self._place = 0.0
        self._since = 0.0

    def read(self, raw: float, rate: float, now: float) -> tuple[float, bool]:
        """The time now in ms, and whether it was moved (a seek, or starting over); `rate` is 0 when paused."""
        moved = False
        if raw != self._raw:
            moved = self._raw >= 0 and abs(raw - (self._place + (now - self._since) * 1000 * rate)) > JUMP_MS
            self._raw, self._place, self._since = raw, raw, now
        elif not rate:
            self._since = now
        return self._place + min((now - self._since) * 1000 * rate, JUMP_MS / 2), moved


class FrameReader(threading.Thread):
    """Runs FFmpeg from one place in the video and keeps the next few pictures ready."""

    def __init__(self, tools: ToolSet, path: str, start_ms: float, side: int, transfer: str | None) -> None:
        super().__init__(name="software-video", daemon=True)
        self.frames: queue.Queue[tuple[float, QVideoFrame]] = queue.Queue(_BUFFERED)
        self.start_ms = start_ms
        self.started = time.monotonic()
        self.took_ms = 0.0  # until the first picture
        self.transfer = transfer  # None until ffprobe has said
        self.count = 0
        self.ended = False
        self.wanted_ms = start_ms  # pictures before this one are passed over
        self._tools = tools
        self._path = path
        self._side = side
        self._stopped = False
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None

    def run(self) -> None:
        try:
            if self.transfer is None:
                self.transfer = _transfer(self._tools.ffprobe, self._path)
            self._read()
        except (OSError, ValueError, KeyError) as error:
            if not self._stopped:
                write_log(f"Decoding a video with FFmpeg failed: {type(error).__name__}", "critical")
        finally:
            self._end_process()
            self.ended = True

    def stop(self) -> None:
        """End FFmpeg, which lets go of the file."""
        self._stopped = True
        self._end_process()
        self.join(3)

    def _end_process(self) -> None:
        with self._lock:
            process, self._process = self._process, None
        if process is not None:
            process.kill()
            process.wait()

    def _read(self) -> None:
        command = picture_command(self._tools.ffmpeg, self._path, self.start_ms, self._side, self.transfer in _HDR)
        with self._lock:
            if self._stopped:
                return
            self._process, pipe = _start_ffmpeg(command)
        with pipe:
            self._read_pictures(pipe)

    def _read_pictures(self, pipe: IO[bytes]) -> None:
        width, height, fps = read_header(pipe.readline())
        shape = self._shape(width, height, fps)
        bytes_each = 2 if shape.pixelFormat() == QVideoFrameFormat.PixelFormat.Format_YUV420P10 else 1
        planes = [(width * bytes_each, height), (width // 2 * bytes_each, height // 2), (width // 2 * bytes_each, height // 2)]
        spare = memoryview(bytearray(sum(line * rows for line, rows in planes)))
        mark = memoryview(bytearray(len(b"FRAME\n")))
        offered = 0.0
        while not self._stopped and _fill(pipe, mark):
            place = self.start_ms + self.count * 1000 / fps
            if place + 1000 / fps < self.wanted_ms and time.monotonic() - offered < _LATE_SHOW_S:
                if not _fill(pipe, spare):
                    return
                self.count += 1
                continue
            frame = QVideoFrame(shape)
            if not frame.map(QVideoFrame.MapMode.WriteOnly):
                raise OSError("no memory for a picture")
            try:
                whole = all(_fill_plane(pipe, memoryview(frame.bits(index)), frame.bytesPerLine(index), line, rows, spare)
                            for index, (line, rows) in enumerate(planes))
            finally:
                frame.unmap()
            if not whole:
                return
            self.count += 1
            self.took_ms = self.took_ms or (time.monotonic() - self.started) * 1000
            self._offer(place, frame)
            offered = time.monotonic()

    def _shape(self, width: int, height: int, fps: float) -> QVideoFrameFormat:
        transfer = _HDR.get(self.transfer or "")
        pixels, space = (QVideoFrameFormat.PixelFormat.Format_YUV420P, QVideoFrameFormat.ColorSpace.ColorSpace_BT709) \
            if transfer is None else \
            (QVideoFrameFormat.PixelFormat.Format_YUV420P10, QVideoFrameFormat.ColorSpace.ColorSpace_BT2020)
        shape = QVideoFrameFormat(QSize(width, height), pixels)
        shape.setColorSpace(space)
        shape.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Video)
        shape.setColorTransfer(transfer or QVideoFrameFormat.ColorTransfer.ColorTransfer_BT709)
        shape.setStreamFrameRate(fps)
        return shape

    def _offer(self, place: float, frame: QVideoFrame) -> None:
        while not self._stopped:
            try:
                self.frames.put((place, frame), timeout=0.1)
                return
            except queue.Full:
                continue


def _fill(pipe: IO[bytes], target: memoryview) -> bool:
    """Read exactly as much as `target` holds; False when the stream ends first."""
    done = 0
    while done < len(target):
        read = pipe.readinto(target[done:])  # type: ignore[attr-defined]  # a raw pipe
        if not read:
            return False
        done += read
    return True


def _fill_plane(pipe: IO[bytes], target: memoryview, stride: int, line: int, rows: int, spare: memoryview) -> bool:
    """Read one plane of a picture into a frame, whose lines may be longer than the picture's."""
    if stride == line:
        return _fill(pipe, target[:line * rows])
    if not _fill(pipe, spare[:line * rows]):
        return False
    for row in range(rows):
        target[row * stride:row * stride + line] = spare[row * line:(row + 1) * line]
    return True


def make_silence(ffmpeg: str, duration_ms: float) -> str:
    """A silent track of this length in a temporary file; the caller deletes it."""
    with tempfile.NamedTemporaryFile(prefix="gfgmd-silence-", suffix=".flac", delete=False) as target:
        path = target.name
    try:
        subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "anullsrc=r=8000:cl=mono", "-t",
                        f"{duration_ms / 1000:.3f}", "-c:a", "flac", path], check=True, capture_output=True, timeout=120,
                       creationflags=hidden_window_flags())
    except (OSError, subprocess.SubprocessError):
        Path(path).unlink(missing_ok=True)
        raise
    return path


class SoftwareVideo(QObject):
    """Watches the video window's player, and shows its video through FFmpeg when Qt shows no picture."""

    activeChanged = Signal()
    # No picture can be shown this way either.
    failed = Signal()

    def __init__(self, tools: Callable[[], ToolSet], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._find_tools = tools
        self._tools: ToolSet | None = None
        self._runner = TaskRunner(1, self)
        self._player: QMediaPlayer | None = None
        self._sink: QVideoSink | None = None
        self._spare: QVideoSink | None = None
        self._reader: FrameReader | None = None
        self._next: tuple[float, QVideoFrame] | None = None
        self._clock = Clock()
        self._path = ""
        self._silence = ""
        self._pictured = False  # Qt showed a picture of this video itself
        self._first_place = -1
        self._taken = False  # FFmpeg has this video, or is about to
        self._active = False
        self._swapping = False
        self._waiting = False  # the first picture after a start hasn't come
        self._seek_wanted = False
        self._shown_ms = 0.0
        self._side = 0
        self._lead_ms = float(FIRST_LEAD_MS)
        self._transfer: str | None = None
        # Codecs this PC showed no picture of: the next video in one starts here at once.
        self._codecs: set[str] = set()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

    @Property(bool, notify=activeChanged)
    def active(self) -> bool:
        """True while the picture comes from FFmpeg."""
        return self._active

    @Slot(QObject, QObject, QObject)
    def attach(self, player: QMediaPlayer, sink: QVideoSink, spare: QVideoSink) -> None:
        """The window's player, the sink it shows pictures in, and one for the player to have meanwhile."""
        self._player, self._sink, self._spare = player, sink, spare
        sink.videoFrameChanged.connect(self._frame_came)
        spare.subtitleTextChanged.connect(sink.setSubtitleText)
        player.sourceChanged.connect(self._source_changed)
        player.positionChanged.connect(self._position_changed)
        player.mediaStatusChanged.connect(self._status_changed)

    @Slot(result=bool)
    def holdsEnd(self) -> bool:
        """True when the player says the video ended only because it has neither sound nor a picture it can
        decode: FFmpeg shows it from the start."""
        player = self._player
        if player is not None and not self._taken and not self._pictured and player.hasVideo():
            self._take_over()
        return self._taken and not self._active

    @Slot()
    def shutdown(self) -> None:
        """Stop, for good."""
        self._stop()
        self._runner.shutdown(3000)

    # ── Watching the player ───────────────────────────────────────────────

    def _source_changed(self, _source: QUrl | None = None) -> None:
        if self._swapping:
            return
        self._stop()
        self._pictured, self._first_place, self._side, self._transfer = False, -1, 0, None

    def _frame_came(self, frame: QVideoFrame) -> None:
        if not self._pictured and not self._taken and frame.isValid():
            self._pictured = True

    def _position_changed(self, position: int) -> None:
        if self._pictured or self._taken or self._player is None or not self._player.hasVideo():
            return
        if self._first_place < 0 or position < self._first_place:
            self._first_place = position
        elif position - self._first_place >= PATIENCE_MS:
            self._take_over()

    def _status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia and not self._taken and self._codec() in self._codecs:
            self._take_over()

    def _codec(self) -> str:
        return self._player.metaData().stringValue(QMediaMetaData.Key.VideoCodec) if self._player is not None else ""

    # ── Taking over ───────────────────────────────────────────────────────

    def _take_over(self) -> None:
        player = self._player
        if player is None:
            return
        self._taken, self._path = True, player.source().toLocalFile()
        # Only an HDR video is asked which kind of HDR it has.
        self._transfer = None if player.metaData().value(QMediaMetaData.Key.HasHdrContent) else ""
        codec = self._codec()
        if codec and codec not in self._codecs:
            self._codecs.add(codec)
            write_log(f"Qt's player shows no picture for {codec} video on this PC; FFmpeg decodes it")
        try:
            self._tools = self._find_tools()
        except ToolsMissing:
            self.failed.emit()
            return
        if player.hasAudio():
            self._begin()
        else:
            path = self._path
            self._runner.start(make_silence, self._tools.ffmpeg, player.duration(),
                               on_done=lambda silence: self._silence_made(path, silence),
                               on_error=lambda _message: self.failed.emit() if path == self._path else None)

    def _silence_made(self, path: str, silence: str) -> None:
        player = self._player
        if path != self._path or player is None:  # another video plays by now
            Path(silence).unlink(missing_ok=True)
            return
        self._silence = silence
        self._swapping = True
        try:
            player.setSource(QUrl.fromLocalFile(silence))
        finally:
            self._swapping = False
        self._begin()
        player.play()

    def _begin(self) -> None:
        player = self._player
        assert player is not None and self._spare is not None
        player.setVideoSink(self._spare)
        if not self._silence:
            player.setActiveVideoTrack(-1)
        self._active = True
        self.activeChanged.emit()
        self._clock = Clock()
        self._start(player.position())
        self._timer.start(_TICK_MS)

    def _start(self, place: float) -> None:
        """Have FFmpeg write pictures from this place on."""
        player = self._player
        assert self._tools is not None and player is not None
        if self._reader is not None:
            self._reader.stop()
            self._lead_ms = min(self._reader.took_ms or self._lead_ms, MOST_LEAD_MS)
        if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            place = min(place + self._lead_ms * player.playbackRate(), max(place, player.duration() - LATE_MS))
        self._next, self._waiting, self._seek_wanted, self._shown_ms = None, True, False, place
        self._reader = FrameReader(self._tools, self._path, place, SIDES[self._side], self._transfer)
        self._reader.start()

    def _stop(self) -> None:
        self._timer.stop()
        if self._reader is not None:
            self._reader.stop()
            self._reader = None
        self._next, self._path, self._taken = None, "", False
        if self._silence:
            silence, self._silence = self._silence, ""
            try:
                Path(silence).unlink(missing_ok=True)
            except OSError:  # the player still has it; the temporary folder is cleaned up by Windows
                pass
        if self._active:
            self._active = False
            if self._player is not None and self._sink is not None:
                self._sink.setSubtitleText("")
                self._sink.setVideoFrame(QVideoFrame())
                self._player.setVideoSink(self._sink)
            self.activeChanged.emit()

    # ── Showing pictures ──────────────────────────────────────────────────

    def _tick(self) -> None:
        player, reader = self._player, self._reader
        if player is None or reader is None or self._sink is None:
            return
        playing = player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        now = time.monotonic()
        place, moved = self._clock.read(player.position(), player.playbackRate() if playing else 0.0, now)
        self._seek_wanted = self._seek_wanted or moved
        if self._seek_wanted:
            if now - reader.started >= SEEK_PAUSE_S:
                self._transfer = reader.transfer
                self._start(place)
            return
        reader.wanted_ms = place
        frame = self._due(reader, place)
        if frame is not None:
            self._shown_ms, self._waiting = frame[0], False
            self._sink.setVideoFrame(frame[1])
        elif reader.ended and reader.count == 0 and place < max(player.duration() - LATE_MS, 1):
            self._timer.stop()
            self.failed.emit()
            return
        elif playing and not reader.ended and place - self._shown_ms > LATE_MS and now - reader.started > SETTLE_S \
                and self._side + 1 < len(SIDES):
            self._side += 1
            write_log(f"This PC is too slow for the video at full size; showing it at {SIDES[self._side]} pixels")
            self._transfer = reader.transfer
            self._start(place)
        interval = _TICK_MS if playing or self._waiting else _PAUSED_TICK_MS
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)

    def _due(self, reader: FrameReader, place: float) -> tuple[float, QVideoFrame] | None:
        """The newest picture whose time has come; after a start or a seek, the first there is."""
        due = None
        while True:
            if self._next is None:
                try:
                    self._next = reader.frames.get_nowait()
                except queue.Empty:
                    return due
            if self._next[0] > place and not (self._waiting and due is None):
                return due
            due, self._next = self._next, None


__all__ = ["Clock", "FrameReader", "SoftwareVideo", "make_silence", "picture_command", "read_header"]
