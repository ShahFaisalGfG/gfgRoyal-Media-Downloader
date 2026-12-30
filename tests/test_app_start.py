"""Starting the app: one copy on the library, and errors nothing handled."""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from gfgmd import app, cli
from gfgmd.core.locks import FileLock


def test_only_one_copy_works_on_the_library(tmp_path: Path) -> None:
    first, second = (FileLock(tmp_path / "library.db", 0.0) for _ in range(2))
    assert app._hold(first) and not app._hold(second)
    first.release()
    assert app._hold(second)
    second.release()


def test_an_unhandled_error_is_logged_without_what_it_names(monkeypatch) -> None:
    logged: list[str] = []
    monkeypatch.setattr(app, "write_log", lambda text, _level: logged.append(text))
    monkeypatch.setattr(sys, "__excepthook__", lambda *_error: None)
    page = "https://private.example/film"
    try:
        raise ValueError(page)
    except ValueError as error:
        app._log_unexpected(type(error), error, error.__traceback__)
    assert "ValueError" in logged[0] and "test_app_start" in logged[0] and "private.example" not in logged[0]


def test_the_app_closes_the_usual_way_when_the_system_asks(monkeypatch) -> None:
    """A signal at sign-out or shutdown quits the app, so its downloads are kept, instead of ending it at once."""
    monkeypatch.setattr(sys, "argv", ["gfgmd"])
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(os, "environ", dict(os.environ))
    stubs = {name: MagicMock() for name in ("QQuickStyle", "QApplication", "SingleInstance", "FileLock", "_Startup", "QuitSignals",
                                            "prepare_app", "apply_install_choices", "restore_environment")}
    stubs["SingleInstance"]().try_forward.return_value = False
    stubs["QApplication"]().exec.return_value = 0
    for name, stub in stubs.items():
        monkeypatch.setattr(app, name, stub)
    monkeypatch.setattr(app, "hold_app_marks", lambda: [])
    with pytest.raises(SystemExit) as ended:
        app.main()
    assert ended.value.code == 0
    stubs["restore_environment"].assert_called_once_with()
    stubs["QuitSignals"].assert_called_once_with(stubs["QApplication"]().quit)
    stubs["_Startup"]().shutdown.assert_called_once_with()


def test_the_command_line_gives_programs_the_users_own_libraries(monkeypatch, capsys) -> None:
    given = MagicMock()
    monkeypatch.setattr(cli, "restore_environment", given)
    assert cli.main(["skill", "path"]) == 0
    given.assert_called_once_with()
