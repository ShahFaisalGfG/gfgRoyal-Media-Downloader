# system - everything the app asks of the operating system, with a Windows and a Linux side
#
# The rest of the code calls these names and doesn't look at the platform itself:
#   folders:   settings_folder, local_folder, known_folder, private_folder, skip_indexing
#   files:     to_trash
#   programs:  app_program, start_program, restore_environment, program_environment, wait_for_exit,
#              hold_app_marks, release_app_marks
# windows.py and linux.py define the same names; both use the standard library only, as the command line
# and the extension's connector do. What needs Qt is in desktop.py, and the channel between two launches
# in channel.py. How programs are run in groups is the engine's own (core/platform).

from __future__ import annotations

import sys

if sys.platform == "win32":
    from gfgmd.system.windows import (app_program, hold_app_marks, known_folder, local_folder, private_folder,
                                      program_environment, release_app_marks, restore_environment,
                                      settings_folder, skip_indexing, start_program, to_trash, wait_for_exit)
else:
    from gfgmd.system.linux import (app_program, hold_app_marks, known_folder, local_folder, private_folder,
                                    program_environment, release_app_marks, restore_environment,
                                    settings_folder, skip_indexing, start_program, to_trash, wait_for_exit)

ON_WINDOWS = sys.platform == "win32"
# How messages name the system's own parts.
SYSTEM_NAME = "Windows" if ON_WINDOWS else "Linux"
FILE_MANAGER = "File Explorer" if ON_WINDOWS else "the file manager"
TRASH = "Recycle Bin" if ON_WINDOWS else "trash"
# What the name of a program ends in.
PROGRAM_ENDING = ".exe" if ON_WINDOWS else ""

__all__ = ["FILE_MANAGER", "ON_WINDOWS", "PROGRAM_ENDING", "SYSTEM_NAME", "TRASH", "app_program", "hold_app_marks",
           "known_folder", "local_folder", "private_folder", "program_environment", "release_app_marks",
           "restore_environment", "settings_folder", "skip_indexing", "start_program", "to_trash", "wait_for_exit"]
