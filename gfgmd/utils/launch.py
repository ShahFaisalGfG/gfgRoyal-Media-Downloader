# launch.py - the request a launch hands to the running app
#
# Standard library only, so the companion's native-messaging host (a small console program) can
# reach the running app without Qt. The app listens on a local channel of this user (see
# single_instance.py and system/channel.py); a sender writes only to one served by its own account,
# so another account can't take the name and read the links or sign-in data.

from __future__ import annotations

import json
import time
from dataclasses import dataclass

from gfgmd.system import channel

APP_PREFIX = "gfgRoyal-Media-Downloader"
_ACK = b"OK\n"
_CONNECT_MS = 2000


@dataclass(frozen=True)
class LaunchRequest:
    """What one launch asks for: a mode, its values (links, or a site and cookies), and a notice ("" if none)."""

    mode: str = ""
    paths: tuple[str, ...] = ()
    notice: str = ""

    def encode(self) -> bytes:
        """The request as one line of JSON (json.dumps escapes any newline inside a value)."""
        return json.dumps({"mode": self.mode, "paths": list(self.paths), "notice": self.notice}).encode("utf-8") + b"\n"

    @classmethod
    def decode(cls, line: bytes) -> LaunchRequest:
        """Parse a line written by encode(); raises ValueError for anything else."""
        payload = json.loads(line)
        if not isinstance(payload, dict):
            raise ValueError("the message is not a JSON object")
        mode, paths, notice = payload.get("mode", ""), payload.get("paths", []), payload.get("notice", "")
        if not (isinstance(mode, str) and isinstance(notice, str) and isinstance(paths, list)
                and all(isinstance(path, str) for path in paths)):
            raise ValueError("the message has fields of the wrong type")
        return cls(mode, tuple(paths), notice)


def own_account() -> str:
    """The account this process runs as, or "" if it can't be read."""
    try:
        return channel.own_account()
    except OSError:
        return ""


def send(request: LaunchRequest, timeout: float = 10.0, prefix: str = APP_PREFIX) -> bool:
    """Hand a request to the running app without Qt; True once it answered."""
    account = own_account()
    try:
        connection = channel.connect(channel.address(prefix), _CONNECT_MS)
    except OSError:
        return False
    if connection is None:
        return False
    try:
        if not account or connection.owner() != account:
            return False
        deadline = time.monotonic() + timeout
        if not connection.send(request.encode(), deadline):
            return False
        answer = b""
        while b"\n" not in answer and (step := connection.receive(16, deadline)):
            answer += step
        return answer.startswith(_ACK)
    finally:
        connection.close()
