# autostart.py - starting the app in the tray when the user signs in

from __future__ import annotations

import sys

from gfgmd.config.defaults import AppInfo
from gfgmd.system import SYSTEM_NAME, app_program
from gfgmd.utils.logging import write_log

if sys.platform == "win32":
    from gfgmd.services.autostart_windows import is_on, turn_off, turn_on
else:
    from gfgmd.services.autostart_linux import is_on, turn_off, turn_on

NAME = AppInfo.APP_NAME
BACKGROUND_FLAG = "--background"
_LABEL = f"Start with {SYSTEM_NAME}"


def available() -> bool:
    """True for a built app (a source checkout has no program that stays to start)."""
    return bool(getattr(sys, "frozen", False))


def _command() -> tuple[str, ...]:
    return app_program(), BACKGROUND_FLAG


def is_enabled() -> bool:
    """True when the system starts this copy of the app at sign-in."""
    return is_on(NAME, _command())


def enable() -> tuple[bool, str]:
    """Turn it on; returns (ok, message for the user)."""
    if not available():
        return False, f"{_LABEL} needs the installed version of the app."
    try:
        turn_on(NAME, _command())
        return True, ""
    except OSError as error:
        write_log(f"Turning on {_LABEL} failed: {error}", "critical")
        return False, f"Couldn't turn on {_LABEL}. {SYSTEM_NAME} didn't allow the change."


def disable() -> tuple[bool, str]:
    """Turn it off; returns (ok, message for the user)."""
    try:
        turn_off(NAME)
        return True, ""
    except OSError as error:
        write_log(f"Turning off {_LABEL} failed: {error}", "critical")
        return False, f"Couldn't turn off {_LABEL}. {SYSTEM_NAME} didn't allow the change."
