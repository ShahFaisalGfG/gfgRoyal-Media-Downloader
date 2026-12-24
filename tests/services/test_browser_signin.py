"""Which browser a sign-in opens in, and telling a clean close from one the app had to end."""

import subprocess
import sys
from pathlib import Path

import pytest

from gfgmd.services import browser_signin
from gfgmd.services.browser_signin import Browser, close_window, find_browsers


@pytest.fixture
def installed(monkeypatch):
    """Every browser is installed unless a test removes it; the Windows default is set per test."""
    missing: set[str] = set()
    monkeypatch.setattr(browser_signin, "_app_path", lambda exe: "" if exe in missing else rf"C:\Browsers\{exe}")
    monkeypatch.setattr(browser_signin, "_known_path", lambda folders, exe: "")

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
    assert installed("brave", "chrome.exe") == ["brave", "edge", "vivaldi", "firefox"]
    assert installed("") == ["edge", "brave", "vivaldi", "firefox"]


def test_a_browser_that_has_quit_closed_cleanly(tmp_path: Path) -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait(timeout=30)
    assert close_window(process, Browser("chrome", "Google Chrome", "chrome.exe"), tmp_path) is True


def test_a_browser_still_running_after_the_wait_is_ended(tmp_path: Path) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=flags)
    try:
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
