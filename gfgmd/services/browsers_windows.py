# browsers_windows.py - the Windows side of browsers.py: the registry and the usual folders

from __future__ import annotations

import os
import sys
import winreg

assert sys.platform == "win32"  # tells pyright whose code this is

# (key, label, exe, folders under Program Files or LocalAppData, engine, Windows ProgId prefixes)
_BROWSERS = (
    ("chrome", "Google Chrome", "chrome.exe", (r"Google\Chrome\Application",), "chromium", ("ChromeHTML",)),
    ("edge", "Microsoft Edge", "msedge.exe", (r"Microsoft\Edge\Application",), "chromium", ("MSEdgeHTM",)),
    ("brave", "Brave", "brave.exe", (r"BraveSoftware\Brave-Browser\Application",), "chromium", ("BraveHTML",)),
    ("vivaldi", "Vivaldi", "vivaldi.exe", (r"Vivaldi\Application",), "chromium", ("VivaldiHTM",)),
    ("opera", "Opera", "opera.exe", (r"Programs\Opera", "Opera"), "chromium", ("OperaStable",)),
    ("operagx", "Opera GX", "opera.exe", (r"Programs\Opera GX", "Opera GX"), "chromium", ("Opera GXStable",)),
    ("firefox", "Mozilla Firefox", "firefox.exe", (r"Mozilla Firefox",), "firefox", ("FirefoxURL", "FirefoxHTML")),
)
# Where each browser looks for the programs an extension may talk to, under HKEY_CURRENT_USER.
_HOSTS = {
    "chrome": r"Software\Google\Chrome", "edge": r"Software\Microsoft\Edge",
    "brave": r"Software\BraveSoftware\Brave-Browser", "vivaldi": r"Software\Vivaldi",
    "opera": r"Software\Opera Software", "operagx": r"Software\Opera Software",
}


def default_key() -> str:
    """The key of the user's default web browser, or "" when it isn't a known one."""
    path = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            prog_id, _ = winreg.QueryValueEx(key, "ProgId")
    except OSError:
        return ""
    for browser_key, *_rest, prog_ids in _BROWSERS:
        if isinstance(prog_id, str) and prog_id.startswith(prog_ids):
            return browser_key
    return ""


def installed() -> list[tuple[str, str, str, str]]:
    """(key, label, program, engine) of every known browser on this PC, in the table's order."""
    found = []
    for key, label, exe, folders, engine, _prog_ids in _BROWSERS:
        # Both Operas register the same program name, so theirs are told apart by folder.
        path = ("" if exe == "opera.exe" else _app_path(exe)) or _known_path(folders, exe)
        if path:
            found.append((key, label, path, engine))
    return found


def _app_path(exe: str) -> str:
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as key:
                value, _ = winreg.QueryValueEx(key, "")
            if isinstance(value, str) and os.path.isfile(value.strip('"')):
                return value.strip('"')
        except OSError:
            continue
    return ""


def _known_path(folders: tuple[str, ...], exe: str) -> str:
    bases = [os.environ.get(name, "") for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    for base in filter(None, bases):
        for folder in folders:
            candidate = os.path.join(base, folder, exe)
            if os.path.isfile(candidate):
                return candidate
    return ""


def host_key(browser: str, host: str) -> str:
    """Where the browser looks for a native host, under HKEY_CURRENT_USER."""
    return rf"{_HOSTS[browser]}\NativeMessagingHosts\{host}"


def add_host(browser: str, host: str, manifest: str) -> None:
    """Let an extension in this browser reach the program its manifest file names."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, host_key(browser, host)) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, manifest)
