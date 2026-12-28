# power.py - keep the PC awake while downloading, and sleep or shut down when the queue is done

from __future__ import annotations

from gfgmd.system import desktop
from gfgmd.utils.logging import write_log

keep_awake = desktop.keep_awake


def perform(action: str) -> bool:
    """Sleep, hibernate, or shut down the PC; True when the system accepted the request."""
    try:
        desktop.perform_power(action)
        return True
    except OSError as error:
        write_log(f"Could not {action}: {error}", "critical")
        return False
