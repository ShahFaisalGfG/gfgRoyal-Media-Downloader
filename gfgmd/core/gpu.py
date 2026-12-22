"""Video encoding on the graphics card where the app encodes video again (an Exact cut of a Part).

The ffmpeg the app installs carries NVIDIA NVENC, AMD AMF, and Intel Quick Sync encoders. Which one
works depends on the graphics card and its driver, and none works in many virtual machines or over
Remote Desktop, so a tiny test encode with each finds out, in that order, the first time an Exact cut
runs. The answer is kept in the yt-dlp cache folder for that ffmpeg build and checked again after a
month, for a new driver. Without one the processor encodes (libx264), as before.
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gfgmd.core.platform import hidden_window_flags

# Each encoder's options for about libx264's default quality (CRF 23): hardware encoders take a little
# more size for the same picture. nv12 is the 8-bit picture all three take, whatever the source.
ENCODERS: dict[str, tuple[str, ...]] = {
    "h264_nvenc": ("-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "23", "-b:v", "0", "-pix_fmt", "nv12"),
    "h264_amf": ("-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "21", "-qp_p", "23", "-qp_b", "25",
                 "-pix_fmt", "nv12"),
    "h264_qsv": ("-c:v", "h264_qsv", "-global_quality", "23", "-pix_fmt", "nv12"),
}
RECHECK_SECONDS = 30 * 24 * 3600
CACHE_NAME = "gpu-encoder.json"
# Half a second of a generated 360p picture: enough for an encoder to start and prove it works.
_TEST_INPUT = ("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30", "-frames:v", "15")
_TEST_TIMEOUT = 30
# Downloads starting together test once.
_lock = threading.Lock()

Works = Callable[[list[str]], bool]  # runs a test command; True when it encoded


def find_encoder(ffmpeg: str, works: Works | None = None) -> str:
    """The first of ENCODERS that encodes a test picture with this ffmpeg, or "" when none does."""
    test = works or _encodes
    for name, options in ENCODERS.items():
        if test([ffmpeg, "-hide_banner", "-v", "error", *_TEST_INPUT, *options, "-f", "null", "-"]):
            return name
    return ""


def gpu_encoder(ffmpeg: str, cache_dir: Path, works: Works | None = None,
                now: Callable[[], float] = time.time) -> str:
    """The graphics card encoder this ffmpeg can use ("" for none), tested once and remembered."""
    try:
        stat = Path(ffmpeg).stat()
    except OSError:
        return ""  # no ffmpeg to test; the download reports that itself
    build = f"{Path(ffmpeg).resolve()}|{stat.st_size}|{stat.st_mtime_ns}"
    cache = cache_dir / CACHE_NAME
    with _lock:
        saved = _read(cache)
        checked = saved.get("checked")
        if (saved.get("build") == build and isinstance(checked, (int, float))
                and 0 <= now() - checked < RECHECK_SECONDS and saved.get("encoder") in ("", *ENCODERS)):
            return str(saved["encoder"])
        encoder = find_encoder(ffmpeg, works)
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"build": build, "checked": now(), "encoder": encoder}), encoding="utf-8")
        except OSError:
            pass  # not remembered: the next Exact cut tests again
        return encoder


def cut_args(encoder: str) -> list[str]:
    """yt-dlp options that make an Exact cut's ffmpeg encode with `encoder` ("" or unknown: none)."""
    if encoder not in ENCODERS:
        return []
    return ["--downloader-args", "ffmpeg_o:" + " ".join(ENCODERS[encoder])]


def _encodes(command: list[str]) -> bool:
    try:
        result = subprocess.run(command, capture_output=True, check=False, timeout=_TEST_TIMEOUT,
                                creationflags=hidden_window_flags())
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def _read(cache: Path) -> dict[str, Any]:
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
