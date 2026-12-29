"""Which browser a sign-in opens in, and telling a clean close from one the app had to end."""

import subprocess
import sys
from pathlib import Path

import pytest

from gfgmd.services import browser_signin, browsers
from gfgmd.services.browser_signin import Browser, close_window, find_browsers


# A browser that doesn't close when asked to: by a window message on Windows, by a signal on Linux.
_DEAF = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready', flush=True); time.sleep(60)"


@pytest.fixture
def installed(monkeypatch):
    """Every browser is installed unless a test removes it; the system's default is set per test."""
    missing: set[str] = set()
    known = [(key, key.title(), f"/browsers/{key}", "firefox" if key == "firefox" else "chromium")
             for key in ("chrome", "edge", "brave", "vivaldi", "firefox")]
    monkeypatch.setattr(browsers, "installed", lambda: [entry for entry in known if entry[0] not in missing])

    def setup(default: str, *absent: str) -> list[str]:
        missing.update(absent)
        monkeypatch.setattr(browser_signin, "default_browser_key", lambda: default)
        return [browser.key for browser in find_browsers()]
    return setup


def test_chrome_comes_first_even_when_edge_is_the_windows_default(installed) -> None:
    assert installed("edge") == ["chrome", "edge", "brave", "vivaldi", "firefox"]


def test_the_windows_default_follows_chrome(installed) -> None:
    assert installed("firefox") == ["chrome", "firefox", "edge", "brave", "vivaldi"]


def test_without_chrome_the_windows_default_comes_first(installed) -> None:
    assert installed("brave", "chrome") == ["brave", "edge", "vivaldi", "firefox"]
    assert installed("") == ["edge", "brave", "vivaldi", "firefox"]


def test_a_browser_that_has_quit_closed_cleanly(tmp_path: Path) -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait(timeout=30)
    assert close_window(process, Browser("chrome", "Google Chrome", "chrome.exe"), tmp_path) is True


def test_a_browser_still_running_after_the_wait_is_ended(tmp_path: Path) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen([sys.executable, "-c", _DEAF], creationflags=flags, stdout=subprocess.PIPE)
    try:
        assert process.stdout is not None and process.stdout.readline()
        assert close_window(process, Browser("chrome", "Google Chrome", "chrome.exe"), tmp_path, timeout=0.3) is False
        assert process.poll() is not None
    finally:
        if process.poll() is None:
            process.kill()


def test_a_profile_still_locked_by_the_browser_counts_as_running(tmp_path: Path) -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait(timeout=30)
    (tmp_path / "lockfile").write_bytes(b"")
    assert close_window(process, Browser("edge", "Microsoft Edge", "msedge.exe"), tmp_path, timeout=0.3) is False
