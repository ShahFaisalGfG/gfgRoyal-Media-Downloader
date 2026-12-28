# browsers_linux.py - the Linux side of browsers.py
#
# A browser from a Snap or Flatpak is left out: it sees neither the app's folders, where a sign-in window
# keeps its profile, nor the program its extension would talk to.

from __future__ import annotations

import os
import shutil
import subprocess
import sys

assert sys.platform != "win32"  # tells pyright whose code this is

from gfgmd.system.linux import program_environment, xdg_folder

# (key, label, programs, folder in ~/.config, engine); the names of their menu entries start like the programs
_BROWSERS = (
    ("chrome", "Google Chrome", ("google-chrome-stable", "google-chrome"), "google-chrome", "chromium"),
    ("chromium", "Chromium", ("chromium", "chromium-browser"), "chromium", "chromium"),
    ("edge", "Microsoft Edge", ("microsoft-edge-stable", "microsoft-edge"), "microsoft-edge", "chromium"),
    ("brave", "Brave", ("brave-browser-stable", "brave-browser", "brave"), "BraveSoftware/Brave-Browser", "chromium"),
    ("vivaldi", "Vivaldi", ("vivaldi-stable", "vivaldi"), "vivaldi", "chromium"),
    ("opera", "Opera", ("opera-stable", "opera"), "opera", "chromium"),
    ("firefox", "Mozilla Firefox", ("firefox", "firefox-esr"), "", "firefox"),
)
_CONFINED = ("/snap/", "/var/lib/snapd/", "/var/lib/flatpak/")
_ANSWER_S = 5
_SCRIPT_BYTES = 4096


def default_key() -> str:
    """The key of the user's default web browser, or "" when it isn't a known one."""
    try:
        answer = subprocess.run(["xdg-settings", "get", "default-web-browser"], env=program_environment(),
                                capture_output=True, text=True, timeout=_ANSWER_S)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    entry = answer.stdout.strip().removesuffix(".desktop")
    return next((key for key, _label, programs, *_rest in _BROWSERS if entry in programs), "")


def installed() -> list[tuple[str, str, str, str]]:
    """(key, label, program, engine) of every known browser on this PC, in the table's order."""
    found = []
    for key, label, programs, _folder, engine in _BROWSERS:
        path = next((path for name in programs if (path := shutil.which(name)) and not _confined(path)), "")
        if path:
            found.append((key, label, path, engine))
    return found


def _confined(path: str) -> bool:
    """True for a Snap's or Flatpak's program, or a script that only starts one (Ubuntu's Firefox)."""
    where = os.path.realpath(path)
    if where.startswith(_CONFINED) or "/flatpak/" in where or os.path.basename(where) == "snap":
        return True
    try:
        with open(where, "rb") as program:
            start = program.read(_SCRIPT_BYTES)
    except OSError:
        return True
    return start.startswith(b"#!") and b"/snap/bin/" in start


def host_file(browser: str, host: str) -> str:
    """Where the browser looks for a native host's manifest."""
    folder = next(entry[3] for entry in _BROWSERS if entry[0] == browser)
    return os.path.join(xdg_folder("XDG_CONFIG_HOME", ".config"), folder, "NativeMessagingHosts", f"{host}.json")


def add_host(browser: str, host: str, manifest: str) -> None:
    """Let an extension in this browser reach the program its manifest file names."""
    target = host_file(browser, host)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(manifest, target)
