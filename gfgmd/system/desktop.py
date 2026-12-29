# desktop.py - what the app's window asks of the desktop, with a Windows and a Linux side
#
#   prepare_app()          before the app object is made: what its windows need
#   open_path(path)        open a file, a folder, or a web address with its usual program; OSError when it can't
#   show_in_folder(path)   the file manager, with the file selected; OSError when it can't
#   print_file(path)       print a text file; OSError without a printer
#   system_theme()         "light" or "dark"
#   animations_on()        False when the user turned animations off
#   caps_lock_on()
#   keep_awake(on)         no sleep while downloads run (the screen may still turn off)
#   perform_power(action)  sleep, hibernate, or shut the PC down; OSError when that isn't allowed
#   QuitSignals(quit)      closes the app the usual way when the system asks it to end
# Unlike the rest of the package, these may use Qt: only the window needs them.

from __future__ import annotations

import sys

if sys.platform == "win32":
    from gfgmd.system.desktop_windows import (QuitSignals, animations_on, caps_lock_on, keep_awake, open_path,
                                              perform_power, prepare_app, print_file, show_in_folder, system_theme)
else:
    from gfgmd.system.desktop_linux import (QuitSignals, animations_on, caps_lock_on, keep_awake, open_path,
                                            perform_power, prepare_app, print_file, show_in_folder, system_theme)

__all__ = ["QuitSignals", "animations_on", "caps_lock_on", "keep_awake", "open_path", "perform_power",
           "prepare_app", "print_file", "show_in_folder", "system_theme"]
