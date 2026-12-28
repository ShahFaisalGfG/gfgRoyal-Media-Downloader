# extension_setup.py - setting up the companion extension: its files, and a browser's connection to the app
#
# Browsers let nobody but the user add an extension that isn't in their store. This does the rest: it
# puts the extension in a folder that stays, registers the native host for the chosen browser, and
# opens the browser at its extensions page.

from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from pathlib import Path

from gfgmd.config.defaults import AppInfo
from gfgmd.services.browsers import Browser, add_host, default_browser_key, installed_browsers
from gfgmd.services.companion import ALLOWED_ORIGINS, APP_RECORD, HOST_NAME
from gfgmd.system import ON_WINDOWS, PROGRAM_ENDING, app_program, start_program
from gfgmd.utils.helpers import replace_text, resource_path
from gfgmd.utils.paths import local_dir

_HOST_EXE = f"{AppInfo.FILE_NAME}-host{PROGRAM_ENDING}"
# The address of each browser's extensions page; the others take no extension of this kind.
_PAGES = {
    "chrome": "chrome://extensions", "chromium": "chrome://extensions", "edge": "edge://extensions",
    "brave": "brave://extensions", "vivaldi": "vivaldi://extensions", "opera": "opera://extensions",
    "operagx": "opera://extensions",
}


class ExtensionError(Exception):
    """The extension couldn't be set up; the message is shown to the user."""


def supported_browsers() -> list[Browser]:
    """The browsers on this PC that take the extension, the default one first."""
    default = default_browser_key()
    return sorted((browser for browser in installed_browsers() if browser.key in _PAGES),
                  key=lambda browser: browser.key != default)


def extensions_page(browser: Browser) -> str:
    """The address of the browser's extensions page."""
    return _PAGES[browser.key]


def extension_dir() -> Path:
    """The folder the user loads in the browser. It must stay, so it isn't inside the app's own folder."""
    return Path(local_dir()) / "extension"


def _host_dir() -> Path:
    return Path(local_dir()) / "extension-host"


def built_extension() -> Path:
    """The extension this copy of the app carries, or the one built in companion/ from source."""
    bundled = Path(resource_path("extension"))
    source = bundled if bundled.is_dir() else Path(resource_path("companion/.output/chrome-mv3"))
    if not (source / "manifest.json").is_file():
        raise ExtensionError("The extension's files are missing. Install the app again.")
    return source


def _script(command: list[str], path_variable: str = "") -> Path:
    """A small program that runs a command, for a host that isn't a program of its own at a lasting place."""
    if ON_WINDOWS:
        script = _host_dir() / "host.cmd"
        script.write_text(f'@set "PYTHONPATH={path_variable}"\n@{" ".join(command)} %*\n', encoding="utf-8", newline="\r\n")
        return script
    script = _host_dir() / "host.sh"
    settings = f"PYTHONPATH={shlex.quote(path_variable)} " if path_variable else ""
    replace_text(script, f'#!/bin/sh\n{settings}exec {shlex.join(command)} "$@"\n')
    script.chmod(0o755)
    return script


def _host_program() -> Path:
    """The program the browser starts: beside the app, else a copy that stays."""
    if not getattr(sys, "frozen", False):
        python = f'"{Path(sys.executable).with_name("python.exe")}"' if ON_WINDOWS else sys.executable
        return _script([python, "-m", "gfgmd.host_entry"], resource_path("."))
    if app_program() != os.path.abspath(sys.executable):
        return _script([app_program(), "host"])  # the AppImage's own files are gone once it ends
    beside = Path(sys.executable).with_name(_HOST_EXE)
    if beside.is_file():
        return beside
    bundled = Path(resource_path(_HOST_EXE))
    if not bundled.is_file():
        raise ExtensionError("The extension's connector is missing. Install the app again.")
    copy = _host_dir() / _HOST_EXE
    _copy_changed(bundled, copy)
    replace_text(_host_dir() / APP_RECORD, sys.executable)
    return copy


def _copy_changed(source: Path, target: Path) -> None:
    """Copy a file unless the same one is there: a browser may be running it."""
    if not target.is_file() or target.read_bytes() != source.read_bytes():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)


def prepare_files() -> Path:
    """Put the current extension and the host's manifest in place; returns the manifest's path."""
    source, target = built_extension(), extension_dir()
    wanted = {path.relative_to(source) for path in source.rglob("*") if path.is_file()}
    for name in wanted:
        _copy_changed(source / name, target / name)
    for path in list(target.rglob("*")):
        if path.is_file() and path.relative_to(target) not in wanted:
            path.unlink()
    _host_dir().mkdir(parents=True, exist_ok=True)
    manifest = _host_dir() / f"{HOST_NAME}.json"
    replace_text(manifest, json.dumps({
        "name": HOST_NAME, "description": f"{AppInfo.APP_NAME} browser extension connector",
        "path": str(_host_program()), "type": "stdio", "allowed_origins": list(ALLOWED_ORIGINS),
    }, indent=2))
    return manifest


def refresh_files() -> None:
    """After an app update, bring an extension that was set up before to the same version."""
    if extension_dir().is_dir():
        prepare_files()


def connect(browser: Browser) -> None:
    """Let the extension in this browser reach the app, and put its files in place."""
    try:
        manifest = prepare_files()
        add_host(browser.key, HOST_NAME, str(manifest))
    except OSError as error:
        raise ExtensionError(f"The extension couldn't be set up: {error.strerror or 'unknown error'}.") from error


def open_extensions_page(browser: Browser) -> None:
    """Start the browser at its extensions page; some versions open an ordinary page instead."""
    try:
        start_program([browser.exe, extensions_page(browser)])
    except OSError as error:
        raise ExtensionError(f"{browser.label} didn't start.") from error
