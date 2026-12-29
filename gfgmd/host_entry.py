# host_entry.py - entry point of gfgRoyal-Media-Downloader-host, the companion's native host

import sys

from gfgmd.services.companion import run
from gfgmd.system import restore_environment


def main() -> int:
    """Serve the browser extension over stdin and stdout."""
    restore_environment()
    return run(sys.argv, sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    sys.exit(main())
