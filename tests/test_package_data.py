"""A pip-installed copy carries every QML file and asset the app loads, as the installers and portable builds do."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "gfgmd"


def test_package_data_covers_every_qml_file_and_asset():
    """A QML file, qmldir, icon, or font left out of the package data breaks a pip-installed app's window."""
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = config["tool"]["setuptools"]["package-data"]["gfgmd"]
    covered = {path for pattern in patterns for path in PACKAGE.glob(pattern)}
    shipped = {path for folder in ("qml", "assets") for path in (PACKAGE / folder).rglob("*")
               if path.is_file() and "__pycache__" not in path.parts}
    missing = sorted(str(path.relative_to(PACKAGE)) for path in shipped - covered)
    assert not missing, f"not in [tool.setuptools.package-data]: {missing}"
