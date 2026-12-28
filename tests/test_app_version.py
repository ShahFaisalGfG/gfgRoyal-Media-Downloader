# test_app_version.py - the version the app shows and the updater compares

import os
import tomllib
from pathlib import Path

from gfgmd.config.defaults import AppInfo

_PYPROJECT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pyproject.toml")
QML = Path(__file__).resolve().parents[1] / "gfgmd" / "qml"


def test_app_version_matches_pyproject():
    """Releases are named from pyproject; a different AppInfo version would offer the installed release forever."""
    with open(_PYPROJECT, "rb") as fh:
        assert AppInfo.APP_VERSION == tomllib.load(fh)["project"]["version"]


def test_only_about_shows_the_version():
    """Titles, headers, and the tray name the app alone; the version is in the About dialog."""
    lines = [(path.name, line.strip()) for path in QML.rglob("*.qml")
             for line in path.read_text(encoding="utf-8").splitlines() if "appVersion" in line]
    assert lines == [("main.qml", 'text: appController.appName + " " + appController.appVersion')]
