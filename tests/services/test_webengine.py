"""The Browser's engine on Linux, with real pages from this PC."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

if sys.platform == "win32":
    pytest.skip("Windows uses WebView2", allow_module_level=True)
pytest.importorskip("PySide6.QtWebEngineQuick")

from gfgmd.services import webengine  # noqa: E402
from gfgmd.services.web_page import WebViewError  # noqa: E402


def test_the_engine_does_what_the_browser_page_asks(tmp_path):
    # Every name leads to the test's own server. Containers and CI machines have no sandbox to offer.
    switches = '--no-sandbox --host-resolver-rules="MAP *.test 127.0.0.1, MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"'
    done = subprocess.run([sys.executable, "-X", "faulthandler", str(ROOT / "tests/services/drive_webengine.py")], cwd=ROOT,
                          capture_output=True, text=True, timeout=240, check=False,
                          env={**os.environ, "PYTHONPATH": str(ROOT), "QTWEBENGINE_CHROMIUM_FLAGS": switches,
                               "HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(tmp_path), "LIBGL_ALWAYS_SOFTWARE": "1",
                               "QT_QPA_PLATFORM": os.environ.get("QT_QPA_PLATFORM", "offscreen")})
    told = [line for line in done.stdout.splitlines() if line.startswith(("FAILED", "PASSED"))]
    assert told == ["PASSED"], f"{told}\nexit {done.returncode}\n{done.stderr[-3000:]}"


def test_without_a_sandbox_no_browser_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(webengine, "has_sandbox", lambda: False)
    for root, told in ((False, "sandbox"), (True, "root")):
        monkeypatch.setattr(webengine, "_is_root", lambda root=root: root)
        with pytest.raises(WebViewError, match=told):
            webengine.Browser(tmp_path / "profile", False)
    assert not (tmp_path / "profile").exists()


@pytest.mark.filterwarnings("ignore:.*fork:DeprecationWarning")  # the child only asks the system and ends
def test_the_sandbox_is_left_out_only_when_someone_says_so(monkeypatch):
    monkeypatch.delenv("QTWEBENGINE_CHROMIUM_FLAGS", raising=False)
    monkeypatch.delenv("QTWEBENGINE_DISABLE_SANDBOX", raising=False)
    for root, status in ((True, 0), (False, 1)):
        monkeypatch.setattr(webengine, "_is_root", lambda root=root: root)
        monkeypatch.setattr(webengine.os, "waitstatus_to_exitcode", lambda _status, status=status: status)
        assert not webengine.has_sandbox()
    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")
    assert webengine.has_sandbox()
