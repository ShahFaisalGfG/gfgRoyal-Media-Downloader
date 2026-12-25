"""Run a program and every process it starts in its own session, so one signal ends them all.

A responsive group keeps one processor free (Keep the PC responsive); its processes inherit the
affinity. Finishing steps taking turns is Windows-only, where the app runs.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Callable
from typing import Mapping, Sequence


class ProcessGroup:
    """One program and its descendants, started together and killed together.

    `on_wait` and `turns` match the Windows group's; nothing waits its turn here.
    """

    def __init__(self, responsive: bool = False, on_wait: Callable[[bool], None] | None = None,
                 turns: object | None = None) -> None:
        self.process: subprocess.Popen[bytes] | None = None
        self.on_wait = on_wait
        self._responsive = responsive

    def launch(self, argv: Sequence[str], env: Mapping[str, str] | None = None,
               cwd: str | None = None, capture: bool = True,
               inherit: Sequence[int] = (), feed: bool = False) -> subprocess.Popen[bytes]:
        """Start argv in a new session (stdout and stderr piped when `capture`); `inherit` lists file
        descriptors it keeps besides its standard ones; `feed` pipes its input too, for the caller to
        write and close."""
        output = subprocess.PIPE if capture else subprocess.DEVNULL
        process = subprocess.Popen(
            list(argv), stdin=subprocess.PIPE if feed else subprocess.DEVNULL, stdout=output, stderr=output,
            env=dict(env) if env is not None else None, cwd=cwd, start_new_session=True, pass_fds=tuple(inherit),
        )
        self.process = process
        if self._responsive and sys.platform != "win32" and hasattr(os, "sched_setaffinity"):
            processors = os.sched_getaffinity(0)
            if len(processors) > 1:
                try:
                    os.sched_setaffinity(process.pid, processors - {min(processors)})
                except OSError:
                    pass  # it ended already; nothing is left to keep off the processor
        return process

    def kill(self) -> None:
        """End the program and everything in its session."""
        if self.process is None or self.process.poll() is not None or sys.platform == "win32":
            return
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # already gone

    def close(self) -> None:
        """Nothing to release on POSIX; the session ends with its processes."""
