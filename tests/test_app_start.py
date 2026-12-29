"""Starting the app: one copy on the library, and errors nothing handled."""

import sys
from pathlib import Path

from gfgmd import app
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
