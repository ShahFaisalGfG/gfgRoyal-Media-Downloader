"""Run one external program, hand each output line to a callback, and stop it on request; or run a
long list of work in batches, a few at a time."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import IO, TypeVar

from gfgmd.core.platform import ProcessGroup, responsive

T = TypeVar("T")

# A line longer than this is dropped rather than kept growing (a runaway program printing without
# newlines); yt-dlp's own lines, including the JSON this app asks for, are far shorter.
MAX_LINE_BYTES = 1024 * 1024
_READ_SIZE = 64 * 1024
# How long the last output may take to arrive once the program has ended.
READERS_S = 30.0

# The runner's own notes, on a stream the program can't write to: with Keep the PC responsive, the
# program's finishing step waits for another download's to end, or goes on (see ProcessGroup).
TURN_STREAM = "turn"
TURN_WAIT = "wait"
TURN_GO = "go"

LineHandler = Callable[[str, str], object]  # (stream "out", "err", or TURN_STREAM, line); result ignored
# How a program is run: run_to_completion, or a stand-in a test gives (command, on_line, stop) -> (code, killed).
Runner = Callable[..., tuple[int, bool]]


def child_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """This process's environment with UTF-8 output forced for Python-based tools such as yt-dlp."""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if extra:
        env.update(extra)
    return env


class ProcessRunner:
    """Start argv once; `on_line` receives every stdout and stderr line, from reader threads. `feed` is
    what the program reads from its input (nothing without it)."""

    def __init__(self, argv: Sequence[str], on_line: LineHandler, env: Mapping[str, str] | None = None,
                 cwd: str | None = None, max_line_bytes: int = MAX_LINE_BYTES, feed: bytes = b"") -> None:
        self._argv = list(argv)
        self._on_line = on_line
        self._max_line = max_line_bytes
        self._env = child_environment(env)
        self._cwd = cwd
        self._input = feed
        self._group: ProcessGroup | None = None
        self._readers: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._killed = False

    @property
    def killed(self) -> bool:
        """True once stop() ended the program."""
        return self._killed

    def start(self) -> None:
        """Launch the program; raises OSError when it can't be started."""
        group = ProcessGroup(responsive=responsive(), on_wait=self._turn)
        try:
            process = group.launch(self._argv, self._env, self._cwd, feed=bool(self._input))
        except OSError:
            group.close()
            raise
        with self._lock:
            self._group = group
            if self._killed:  # stop() came while launching
                group.kill()
        assert process.stdout is not None and process.stderr is not None
        self._readers = [
            threading.Thread(target=self._read, args=(process.stdout, "out"), daemon=True, name="gfgmd-out"),
            threading.Thread(target=self._read, args=(process.stderr, "err"), daemon=True, name="gfgmd-err"),
        ]
        if process.stdin is not None:
            # More than a pipe holds waits for the program to read it, so not on this thread.
            self._readers.append(threading.Thread(target=self._write, args=(process.stdin,), daemon=True,
                                                  name="gfgmd-in"))
        for reader in self._readers:
            reader.start()

    def wait(self) -> int:
        """Wait for the program and its output to end; returns the exit code."""
        group = self._group
        if group is None or group.process is None:
            raise RuntimeError("The program was not started")
        while True:
            # Short waits keep Ctrl+C responsive; an endless wait on Windows can't be interrupted.
            try:
                code = group.process.wait(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                continue
        deadline = time.monotonic() + READERS_S
        for reader in self._readers:
            reader.join(max(0.0, deadline - time.monotonic()))
        if any(reader.is_alive() for reader in self._readers):
            group.kill()  # a program it started lives on and holds its output open
            for reader in self._readers:
                reader.join(READERS_S)
        group.close()
        return code

    def stop(self) -> None:
        """End the program and every process it started; safe to call from any thread, any time."""
        with self._lock:
            self._killed = True
            group = self._group
        if group is not None:
            group.kill()

    def _turn(self, waiting: bool) -> None:
        """Pass on that the program's finishing step waits its turn, or goes on."""
        self._on_line(TURN_STREAM, TURN_WAIT if waiting else TURN_GO)

    def _write(self, stream: IO[bytes]) -> None:
        """Hand the program its input, then end it."""
        try:
            with stream:
                stream.write(self._input)
        except (OSError, ValueError):
            pass  # the program ended without reading it all

    def _read(self, stream: IO[bytes], name: str) -> None:
        """Split a pipe into lines on "\\n" and "\\r" (ffmpeg redraws progress with "\\r").

        Only each new chunk is split, and an unfinished line is kept in pieces, so a line of many
        megabytes (a long playlist's JSON) costs time in proportion to its size. A line longer than
        the limit is skipped to its end.
        """
        pending: list[bytes] = []  # the pieces of the line not finished yet
        size = 0
        skipping = False
        try:
            while True:
                chunk = stream.read1(_READ_SIZE) if hasattr(stream, "read1") else stream.read(_READ_SIZE)  # type: ignore[attr-defined]
                if not chunk:
                    break
                *lines, rest = chunk.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
                if lines:
                    first = b"".join([*pending, lines[0]])
                    if not skipping:
                        self._deliver(name, first)
                    for line in lines[1:]:
                        self._deliver(name, line)
                    pending, size, skipping = [], 0, False
                if rest:
                    pending.append(rest)
                    size += len(rest)
                if size > self._max_line:
                    pending, size, skipping = [], 0, True
            if pending and not skipping:
                self._deliver(name, b"".join(pending))
        except (OSError, ValueError):
            pass  # the pipe closed while the program was being stopped
        finally:
            stream.close()

    def _deliver(self, name: str, raw: bytes) -> None:
        if not raw or len(raw) > self._max_line:
            return
        self._on_line(name, raw.decode("utf-8", errors="replace"))


def run_to_completion(argv: Sequence[str], on_line: LineHandler, stop_event: threading.Event | None = None,
                      env: Mapping[str, str] | None = None, cwd: str | None = None,
                      max_line_bytes: int = MAX_LINE_BYTES, feed: bytes = b"") -> tuple[int, bool]:
    """Run argv until it exits or `stop_event` is set; returns (exit code, stopped)."""
    runner = ProcessRunner(argv, on_line, env, cwd, max_line_bytes, feed)
    runner.start()
    watcher: threading.Thread | None = None
    done = threading.Event()
    if stop_event is not None:
        def watch() -> None:
            while not done.is_set():
                if stop_event.wait(0.2):
                    runner.stop()
                    return
        watcher = threading.Thread(target=watch, daemon=True, name="gfgmd-stop")
        watcher.start()
    try:
        code = runner.wait()
    except BaseException:
        # Ctrl+C or an error while waiting: the program runs in its own session or job and would
        # otherwise outlive this one, so end it before passing the interruption on.
        runner.stop()
        raise
    finally:
        done.set()
        if watcher is not None:
            watcher.join()
    return code, runner.killed


def run_batches(items: Sequence[T], size: int, runs: int, work: Callable[[list[T]], object],
                stop: threading.Event | None = None, name: str = "gfgmd-batch") -> None:
    """Split items into batches of `size` and call `work` on each, `runs` batches at a time (each
    usually one program run); batches not yet started are skipped once `stop` is set."""
    batches = [list(items[start:start + size]) for start in range(0, len(items), max(size, 1))]

    def run(batch: list[T]) -> None:
        if stop is None or not stop.is_set():
            work(batch)

    with ThreadPoolExecutor(max_workers=max(runs, 1), thread_name_prefix=name) as pool:
        list(pool.map(run, batches))
