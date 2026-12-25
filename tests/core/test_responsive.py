"""Keep the PC responsive: a free processor thread, finishing steps taking turns, and the wait shown."""

import ctypes
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import pytest

from gfgmd.core import platform as core_platform
from gfgmd.core import runner as core_runner
from gfgmd.core.progress import WAITING_TURN, ProgressTracker, parse_line
from gfgmd.core.runner import TURN_GO, TURN_STREAM, TURN_WAIT, ProcessRunner

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="job objects and turns are Windows-only")


@windows_only
def test_turn_changes_gives_the_turn_to_the_oldest_ready_step() -> None:
    """The oldest step past the settling time runs; later ones wait; young ones are left alone."""
    from gfgmd.core.platform.win_job import turn_changes
    steps = [("a", 10.0, False), ("b", 10.2, False), ("probe", 10.9, False)]
    assert turn_changes(steps, now=11.0, at_once=1, settle=0.5) == (["b"], [])
    # "a" ended: the held "b" goes on, and "c" (ready now) waits for it.
    steps = [("b", 10.2, True), ("c", 10.4, False)]
    assert turn_changes(steps, now=11.0, at_once=1, settle=0.5) == (["c"], ["b"])
    assert turn_changes(steps, now=11.0, at_once=2, settle=0.5) == ([], ["b"])


@windows_only
def test_only_ffmpeg_on_files_on_disk_is_a_finishing_step() -> None:
    from gfgmd.core.platform.win_job import is_finishing_step
    ffmpeg = r"C:\tools\FFmpeg.exe"
    assert is_finishing_step(ffmpeg, r'ffmpeg -i "C:\v\a.mp4" -i "C:\v\a.m4a" -c copy "C:\v\b.mp4"')
    assert not is_finishing_step(ffmpeg, "ffmpeg -i https://example.test/live.m3u8 -c copy out.ts")
    assert not is_finishing_step(ffmpeg, None)  # unreadable: it might be recording
    assert not is_finishing_step(r"C:\tools\yt-dlp.exe", r"yt-dlp -o C:\v\a.mp4")


def _affinity(pid: int) -> int:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p]
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    mask, system = ctypes.c_size_t(), ctypes.c_size_t()
    kernel32.GetProcessAffinityMask(handle, ctypes.byref(mask), ctypes.byref(system))
    kernel32.CloseHandle(wintypes.HANDLE(handle))
    return mask.value


@windows_only
def test_a_responsive_group_leaves_the_first_processor_free() -> None:
    from gfgmd.core.platform.win_job import ProcessGroup, spare_processor_mask
    spare = spare_processor_mask()
    if not spare:
        pytest.skip("one processor: there is none to leave free")
    for responsive, expected in ((True, spare), (False, None)):
        group = ProcessGroup(responsive=responsive)
        try:
            process = group.launch([sys.executable, "-c", "import time; time.sleep(5)"], capture=False)
            mask = _affinity(process.pid)
            if expected is None:
                assert mask & ~spare  # the first processor is allowed
            else:
                assert mask == expected
        finally:
            group.kill()
            group.close()


_STEP = """
import sys, time
ticks = open(sys.argv[1], "w")
for _ in range(int(sys.argv[2])):
    ticks.write(f"{time.monotonic()}\\n")
    ticks.flush()
    time.sleep(0.05)
"""


def _ticks(path: Path) -> list[float]:
    return [float(line) for line in path.read_text().split()]


@windows_only
def test_finishing_steps_take_turns(tmp_path: Path) -> None:
    """A second group's step is held while the first one's runs, then goes on, and says so."""
    from gfgmd.core.platform.win_job import FinishingTurns, ProcessGroup
    python = getattr(sys, "_base_executable", sys.executable)  # not the venv's launcher, a second process
    turns = FinishingTurns(interval=0.05, settle=0.2, is_step=lambda _image, line: bool(line and "turn-step" in line))
    waits: dict[str, list[bool]] = {"first": [], "second": []}
    groups = {name: ProcessGroup(responsive=True, turns=turns, on_wait=waits[name].append) for name in waits}
    try:
        first = groups["first"].launch([python, "-I", "-c", _STEP, str(tmp_path / "first"), "40", "turn-step"],
                                       capture=False)
        time.sleep(0.4)
        second = groups["second"].launch([python, "-I", "-c", _STEP, str(tmp_path / "second"), "20", "turn-step"],
                                         capture=False)
        assert first.wait(timeout=30) == 0
        assert second.wait(timeout=30) == 0
    finally:
        for group in groups.values():
            group.kill()
            group.close()
    assert waits == {"first": [], "second": [True, False]}
    # Left alone, the second (1 s of ticks) would end well before the first (2 s, started first);
    # held from its settling time until the first ended, most of its ticks come after.
    first_end = _ticks(tmp_path / "first")[-1]
    assert sum(tick > first_end for tick in _ticks(tmp_path / "second")) >= 10


def test_the_wait_shows_and_the_stage_comes_back() -> None:
    tracker = ProgressTracker()
    tracker.mark_stage("Putting the video together")
    assert parse_line(TURN_STREAM, TURN_WAIT).kind == "turn"
    tracker.feed(TURN_STREAM, TURN_WAIT)
    assert tracker.snapshot().stage == WAITING_TURN
    tracker.feed(TURN_STREAM, TURN_GO)
    assert tracker.snapshot().stage == "Putting the video together"
    # Something yt-dlp said in between wins over the old stage.
    tracker.feed(TURN_STREAM, TURN_WAIT)
    tracker.mark_stage("Adding subtitles")
    tracker.feed(TURN_STREAM, TURN_GO)
    assert tracker.snapshot().stage == "Adding subtitles"


def test_the_runner_follows_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tools start responsive by default, and at full speed once it is turned off."""
    made: list[bool] = []
    started = threading.Event()

    class Group:
        process = None

        def __init__(self, responsive: bool = False, on_wait: object = None) -> None:
            made.append(responsive)

        def launch(self, *_args: object, **_options: object) -> None:
            started.set()
            raise OSError("not started in this test")

        def close(self) -> None:
            pass

    monkeypatch.setattr(core_runner, "ProcessGroup", Group)
    for enabled in (True, False):
        core_platform.set_responsive(enabled)
        with pytest.raises(OSError):
            ProcessRunner(["tool"], lambda _stream, _line: None).start()
    assert made == [True, False]
