"""The COM layer under the Browser page: callbacks, their lifetime, and starting the runtime's loader."""

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("WebView2 is part of Windows", allow_module_level=True)

from gfgmd.services import webview2
from gfgmd.services.webview2 import Browser, WebViewError, WebViewEvents, _Callback, _Com, _handlers, _switches

IID = "4e8a3389-c9d8-4bd2-b6b5-124fee6cc14d"
OTHER = "6c4819f3-c9b7-4260-8127-c9f5bde7f68c"


def invoke(address: int, first: int, second: int) -> None:
    """Call a callback the way WebView2 does, through its call table."""
    _Com(address).call(3, (ctypes.c_void_p, ctypes.c_void_p), first, second)


def test_a_callback_runs_with_what_webview2_passes():
    got = []
    with _Callback(IID, lambda first, second: got.append((first, second))) as address:
        invoke(address, 0, 7)
        invoke(address, 5, 0)
    assert got == [(0, 7), (5, 0)] and address not in _handlers


def test_a_callback_lives_as_long_as_webview2_holds_it():
    got = []
    with _Callback(IID, lambda first, _second: got.append(first)) as address:
        held = _Com(address).add_ref()
    invoke(address, 1, 0)
    assert got == [1] and address in _handlers
    held.release()
    held.release()  # a second release does nothing
    assert address not in _handlers


def test_a_callback_answers_only_to_its_own_interface():
    with _Callback(IID, lambda _first, _second: None) as address:
        with _Com(address).query(IID) as same:  # type: ignore[union-attr]
            assert same.ptr == address
        assert _Com(address).query(OTHER) is None
        assert _handlers[address].references == 1


def test_a_failing_callback_is_logged_without_its_words(monkeypatch):
    lines = []
    monkeypatch.setattr(webview2, "write_log", lambda message, _level: lines.append(message))

    def fail(_first: int, _second: int) -> None:
        raise ValueError("https://site.test/secret")

    with _Callback(IID, fail) as address:
        invoke(address, 0, 0)
    assert len(lines) == 1 and "ValueError in fail" in lines[0] and "site.test" not in lines[0]


def test_the_switches_are_given_only_while_the_browser_starts(monkeypatch):
    name, own = webview2._SWITCHES, webview2._UNREACHABLE
    monkeypatch.delenv(name, raising=False)
    with _switches("http://proxy.test:8080"):
        assert os.environ[name] == f"{own} --proxy-server=http://proxy.test:8080"
    assert name not in os.environ
    monkeypatch.setenv(name, "--mute-audio")
    with _switches("http://proxy.test:8080"):
        assert os.environ[name] == f"--mute-audio {own} --proxy-server=http://proxy.test:8080"
    assert os.environ[name] == "--mute-audio"


def test_the_loader_ships_with_the_app():
    assert webview2.load_loader().CreateCoreWebView2EnvironmentWithOptions


def test_a_missing_loader_is_said_plainly(monkeypatch):
    monkeypatch.setattr(webview2, "LOADER", "gfgmd/assets/webview2/missing.dll")
    assert webview2.runtime_version() == ""
    with pytest.raises(WebViewError, match="files are missing"):
        webview2.load_loader()


class FakeLoader:
    """A runtime that answers the start with an error, now or later."""

    handler: _Com

    def __init__(self, code: int = 0) -> None:
        def create(_browser, _profile, _options, handler) -> int:
            self.handler = _Com(handler).add_ref()
            return code
        prototype = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p)
        self.CreateCoreWebView2EnvironmentWithOptions = prototype(create)

    def answer(self, code: int) -> None:
        invoke(self.handler.ptr, code, 0)
        self.handler.release()


def test_a_pc_without_the_runtime_is_told_what_it_needs(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(webview2, "load_loader", lambda: FakeLoader(ctypes.c_long(0x80070002).value))
    with pytest.raises(WebViewError, match="needs Microsoft Edge WebView2"):
        Browser(tmp_path / "profile", False)


def test_a_start_that_fails_later_is_told_once(tmp_path: Path, monkeypatch):
    loader, told = FakeLoader(), []
    monkeypatch.setattr(webview2, "load_loader", lambda: loader)
    browser = Browser(tmp_path / "profile", False, lambda: told.append("ended"))
    browser.open(0, WebViewEvents(failed=told.append))
    loader.answer(0x800700AA)
    assert told == ["Another copy of the app is using the browser. Close it, then try again."]
    browser.close()
    browser.close()
    assert told[1:] == ["ended"]


def test_a_browser_closed_before_it_started_still_says_it_ended(tmp_path: Path, monkeypatch):
    loader, told = FakeLoader(), []
    monkeypatch.setattr(webview2, "load_loader", lambda: loader)
    browser = Browser(tmp_path / "profile", False, lambda: told.append("ended"))
    browser.open(0, WebViewEvents(failed=told.append))
    browser.close()
    assert told == []
    loader.answer(0)
    assert told == ["ended"]
