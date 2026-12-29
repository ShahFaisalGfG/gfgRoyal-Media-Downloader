"""Each build leaves out the other system's modules, which its analysis would otherwise follow.

PyInstaller reads every import whichever system it is under, so without these lists the Windows build
would carry Qt WebEngine and Qt's Linux parts, and the Linux build stubs that can't load.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Linux's own, though they could be read on Windows too, where pyright checks them and tests run.
LINUX_BROWSER = {"gfgmd.core.block_engine", "gfgmd.core.filter_lists", "gfgmd.services.page_blocker",
                 "gfgmd.services.page_place_linux", "gfgmd.services.webengine"}


def _modules_of(system: str) -> set[str]:
    """The modules that start with the assert naming their system."""
    line = f'assert sys.platform {"==" if system == "windows" else "!="} "win32"'
    return {".".join(path.relative_to(ROOT).with_suffix("").parts) for path in (ROOT / "gfgmd").rglob("*.py")
            if any(text.startswith(line) for text in path.read_text(encoding="utf-8").splitlines())}


def test_the_linux_build_leaves_out_every_windows_module() -> None:
    spec = (ROOT / "scripts" / "linux" / "gfgRoyal-Media-Downloader.spec").read_text(encoding="utf-8")
    listed = set(re.findall(r'"(gfgmd\.[\w.]+)"', spec[spec.index("OTHER_SYSTEM = ["):spec.index("NOT_USED =")]))
    assert listed == _modules_of("windows") != set()


def test_the_windows_build_leaves_out_every_linux_module() -> None:
    script = (ROOT / "scripts" / "bundle.ps1").read_text(encoding="utf-8")
    block = script[script.index("$OtherSystem = @("):]
    listed = set(re.findall(r'"(gfgmd\.[\w.]+)"', block[:block.index(")")]))
    assert listed == _modules_of("linux") | LINUX_BROWSER
    assert script.count("Get-OtherSystemArgs") == 3  # its definition, the app, and the programs without a window
