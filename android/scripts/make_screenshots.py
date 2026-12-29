"""Take the screenshots android/README.md shows, in the light and the dark theme.

Usage (from the repository root, with one Android emulator running):
  .venv\\Scripts\\python.exe android\\scripts\\make_screenshots.py [--serial 127.0.0.1:16384]
With --listing, only F-Droid's PNG copies in fastlane/ are written again.

A copy of the app with its own ID (".demo") is built, installed, filled with made-up downloads and drawn
pictures, photographed, and removed again, so nothing on the emulator is read or changed. Only the link
sheet goes online: it reads Big Buck Bunny, the Blender Foundation's free film, from Blender's own site.
FFmpeg (on PATH) makes the video the player shows, from the first file's picture.
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANDROID = ROOT / "android"
sys.path.insert(0, str(ROOT / "scripts"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from render_screenshots import ART, _draw_art  # noqa: E402  # the desktop screenshots' drawn pictures

APKS = ANDROID / "app" / "build" / "outputs" / "apk" / "debug"
ID_SUFFIX = ".demo"
PACKAGE = "com.gfgroyal.mediadownloader" + ID_SUFFIX
UI = "com.gfgroyal.mediadownloader.ui"
DATABASE = "gfgmd.db"
VIDEO = "video.mp4"
DEVICE_TMP = "/data/local/tmp"
PICTURES = f"/data/data/{PACKAGE}/files"
LINK = "https://video.blender.org/videos/watch/6402b77c-b61f-4a06-96ca-c8420a2becf4"
WIDTH = 540
QUALITY = 88
TABS = ("downloads", "browser", "library", "settings")
# F-Droid's listing: its folder and its screenshots, in their order there.
LISTING = ROOT / "fastlane" / "metadata" / "android" / "en-US" / "images" / "phoneScreenshots"
LISTED = ("downloads", "sheet", "browser", "library", "player")
MB = 1024 * 1024
DATABASE_SECONDS = 40  # the longest the first start may take to make the database
SETTLE_SECONDS = 4
LINK_SECONDS = 90  # the longest a read of LINK may take

# The made-up files, newest first: title, kind, picture, seconds, size, and a file saved beside it.
FILES = (
    ("Crossing the Blue Lake", "video", "lake", 612, 148 * MB, ".srt"),
    ("Night Drive", "audio", "night", 221, 8 * MB, ".lrc"),
    ("Autumn in the old forest", "video", "forest", 431, 96 * MB, ""),
    ("Tidal", "audio", "reef", 187, 7 * MB, ".lrc"),
    ("Desert road at sunrise", "video", "dunes", 958, 233 * MB, ".srt"),
    ("First snow", "image", "snow", 0, 3 * MB, ""),
    ("Harbour lights", "audio", "coast", 254, 10 * MB, ""),
    ("Street food at night", "video", "ember", 745, 187 * MB, ""),
)
EXTENSIONS = {"video": ("mp4", "video/mp4", "Video"), "audio": ("mp3", "audio/mpeg", "Audio"), "image": ("jpg", "image/jpeg", "Image")}


class Device:
    """The emulator, through adb."""

    def __init__(self, serial: str) -> None:
        self.adb = ["adb", "-s", serial] if serial else ["adb"]

    def run(self, *args: str, check: bool = True) -> bytes:
        done = subprocess.run([*self.adb, *args], capture_output=True, timeout=300)
        if check and done.returncode:
            raise SystemExit(f"adb {' '.join(args[:3])} failed: {(done.stderr or done.stdout).decode(errors='replace').strip()}")
        return done.stdout

    def shell(self, command: str, check: bool = True) -> str:
        return self.run("shell", command, check=check).decode(errors="replace").strip()

    def put(self, source: Path, target: str) -> None:
        """Copy a file into the demo app's own folder ([target] is inside it)."""
        staged = f"{DEVICE_TMP}/gfgmd-demo-{source.name}"
        self.run("push", str(source), staged)
        self.shell(f"run-as {PACKAGE} mkdir -p {Path(target).parent.as_posix()}; run-as {PACKAGE} cp {staged} {target}; rm {staged}")

    def start(self, activity: str, extras: str = "") -> None:
        """Open one of the app's screens, and wait until it is drawn and its entrance is over."""
        self.shell(f"am start -W -n {PACKAGE}/{UI}.{activity} {extras}")
        time.sleep(SETTLE_SECONDS)

    def number(self, command: str) -> list[int]:
        """The numbers in a wm command's last line ("Override size: 900x1600")."""
        return [int(part) for part in self.shell(command).splitlines()[-1].split(":")[1].replace("x", " ").split()]

    def bottom(self, height: int) -> int:
        """Where the screen's room for apps ends: its height, or the top of the navigation buttons."""
        frame = re.search(r"type=navigationBars frame=\[0,(\d+)\]", self.shell("dumpsys window", check=False))
        return int(frame[1]) if frame else height


def build() -> None:
    """Build the demo app into APKS."""
    gradle = str(ANDROID / ("gradlew.bat" if os.name == "nt" else "gradlew"))
    subprocess.run([gradle, ":app:assembleDebug", f"-Pgfgmd.idSuffix={ID_SUFFIX}", "--console=plain", "-q"], cwd=ANDROID, check=True)


def insert(db: sqlite3.Connection, table: str, **values: object) -> None:
    """Add a row, with an empty value in every column not named."""
    columns = {name: "" if kind == "TEXT" else 0 for _, name, kind, *_ in db.execute(f"PRAGMA table_info({table})") if name != "id"}
    columns |= values
    db.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", list(columns.values()))


def fill(path: Path) -> None:
    """Add the made-up downloads to the app's empty database."""
    db = sqlite3.connect(path)
    now = int(time.time() * 1000)
    for number, (title, kind, art, seconds, size, beside) in reversed(list(enumerate(FILES, 1))):
        extension, mime, folder = EXTENSIONS[kind]
        picture = f"file://{PICTURES}/{art}.jpg"
        address = picture if kind == "image" else f"file://{PICTURES}/{VIDEO}" if number == 1 else f"content://demo/{number}"
        insert(db, "library", job_id=number, title=title, uri=address,
               display_name=f"{title}.{extension}", folder=f"gfgRoyal/{folder}", mime=mime, size=size, duration_ms=seconds * 1000, kind=kind,
               thumbnail=picture, sidecars=f"content://demo/{number}s\t{title}{beside}" if beside else "", created_at=now)
    for number in (3, 2, 1):
        title, kind, art, *_ = FILES[number - 1]
        insert(db, "jobs", id=number, url=LINK, title=title, thumbnail=f"file://{PICTURES}/{art}.jpg", kind=kind, options_json="{}",
               source_kind="video", state="done", saved=1, created_at=now, finished_at=now)
    # Paused, as a running download would start when the app opens.
    insert(db, "jobs", id=10, url=LINK, title="Mountain railways of the north", thumbnail=f"file://{PICTURES}/snow.jpg", kind="video",
           options_json="{}", source_kind="video", state="paused", stage="Paused", progress=0.62, created_at=now)
    db.commit()
    db.close()


def make_video(folder: Path) -> Path:
    """The first of FILES as a video: its picture, as long as the Library says."""
    _, _, art, seconds, *_ = FILES[0]
    subprocess.run(["ffmpeg", "-v", "error", "-loop", "1", "-r", "1", "-i", str(folder / f"{art}.jpg"), "-t", str(seconds),
                    "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720", "-pix_fmt", "yuv420p", str(folder / VIDEO)], check=True)
    return folder / VIDEO


def seed(device: Device, folder: Path) -> None:
    """Fill the freshly installed app, which is opened once so that it makes its database."""
    device.shell(f"dumpsys deviceidle whitelist +{PACKAGE}", check=False)
    device.start("MainActivity")
    deadline = time.monotonic() + DATABASE_SECONDS
    while not device.shell(f"run-as {PACKAGE} ls databases/{DATABASE} 2>/dev/null", check=False):
        if time.monotonic() > deadline:
            raise SystemExit("the app made no database")
        time.sleep(1)
    device.shell(f"am force-stop {PACKAGE}")
    for name in ART:
        picture = folder / f"{name}.jpg"
        _draw_art(name, picture)
        device.put(picture, f"files/{picture.name}")
    device.put(make_video(folder), f"files/{VIDEO}")
    for part in ("", "-wal", "-shm"):
        (folder / (DATABASE + part)).write_bytes(device.run("exec-out", f"run-as {PACKAGE} cat databases/{DATABASE}{part} 2>/dev/null", check=False))
    fill(folder / DATABASE)
    device.shell(f"run-as {PACKAGE} rm -f databases/{DATABASE}-wal databases/{DATABASE}-shm")
    device.put(folder / DATABASE, f"databases/{DATABASE}")


def set_theme(device: Device, folder: Path, theme: str) -> None:
    now = int(time.time() * 1000)
    settings = folder / "settings.xml"
    settings.write_text(f'<map><string name="theme">{theme}</string><long name="app_checked_at" value="{now}" />'
                        f'<long name="tools_checked_at" value="{now}" /></map>', encoding="utf-8")
    device.put(settings, "shared_prefs/settings.xml")


def wait_for_link(device: Device) -> None:
    """Wait until the link sheet has read LINK (debug builds log it), so a failed read is never pictured."""
    deadline = time.monotonic() + LINK_SECONDS
    while time.monotonic() < deadline:
        log = device.shell("logcat -d -s Analyzer:D", check=False)
        if "ERROR:" in log:
            raise SystemExit(f"the link couldn't be read: {log[log.index('ERROR:'):].splitlines()[0]}")
        if f"read {LINK} in" in log:
            return time.sleep(SETTLE_SECONDS)
        time.sleep(1)
    raise SystemExit("the link took too long to read")


def shoot(device: Device, target: Path) -> None:
    """Save what the screen shows as a WebP picture [WIDTH] wide."""
    focus = device.shell("dumpsys activity activities | grep -m1 topResumedActivity", check=False)
    if PACKAGE not in focus:
        raise SystemExit(f"another app came to the front: {focus}")
    image = QImage.fromData(device.run("exec-out", "screencap", "-p"))
    if not image.scaledToWidth(WIDTH, Qt.TransformationMode.SmoothTransformation).save(str(target), "WEBP", QUALITY):  # type: ignore[call-overload]
        raise SystemExit(f"{target} couldn't be written")
    print(target)


def photograph(device: Device, out: Path, theme: str) -> None:
    """Every screen in one theme; a name ending in _dark is the dark one."""
    suffix = "_dark" if theme == "dark" else ""
    width, height = device.number("wm size")
    # The middle of the floating bar, which stands above the navigation buttons where there are some.
    bar = device.bottom(height) - 37 * device.number("wm density")[0] // 160

    def open_tab(index: int) -> None:
        device.shell(f"input tap {width * (2 * index + 1) // (2 * len(TABS))} {bar}")
        time.sleep(SETTLE_SECONDS)

    device.shell(f"am force-stop {PACKAGE}")
    device.start("MainActivity")
    # Downloads, the first tab, comes last: the app may still be opening, and it shows behind the link sheet.
    for index, name in reversed(list(enumerate(TABS))):
        open_tab(index)
        shoot(device, out / f"{name}{suffix}.webp")
        if name == "library":  # its first tile is the video; Back closes the player
            device.shell(f"input tap {width // 4} {height // 4}")
            time.sleep(2 * SETTLE_SECONDS)
            shoot(device, out / f"player{suffix}.webp")
            device.shell("input keyevent BACK")
            time.sleep(1)
    device.shell("logcat -c")
    device.start("ShareActivity", f"-a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT {LINK}")
    wait_for_link(device)
    shoot(device, out / f"sheet{suffix}.webp")


def store_pictures(screenshots: Path) -> None:
    """The listing's pictures for F-Droid, which reads PNG at the top of the repository: the light screenshots."""
    LISTING.mkdir(parents=True, exist_ok=True)
    for number, name in enumerate(LISTED, 1):
        target = LISTING / f"{number}_{name}.png"
        if not QImage(str(screenshots / f"{name}.webp")).save(str(target)):
            raise SystemExit(f"{target} couldn't be written")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serial", default="", help="the emulator's adb name, when more than one is connected")
    parser.add_argument("--out", type=Path, default=ANDROID / "screenshots", help="folder for the pictures")
    parser.add_argument("--no-build", action="store_true", help="use the demo app the last run built")
    parser.add_argument("--listing", action="store_true", help="only write the listing's pictures from the screenshots in --out")
    args = parser.parse_args()
    if args.listing:
        return store_pictures(args.out)
    device = Device(args.serial)
    if not args.no_build:
        build()
    apk = APKS / f"app-{device.shell('getprop ro.product.cpu.abi')}-debug.apk"
    args.out.mkdir(parents=True, exist_ok=True)
    # A copy left by a run that was cut short would keep its old downloads.
    device.run("uninstall", PACKAGE, check=False)
    device.run("install", "-g", str(apk))
    try:
        with tempfile.TemporaryDirectory() as folder:
            seed(device, Path(folder))
            for theme in ("light", "dark"):
                set_theme(device, Path(folder), theme)
                photograph(device, args.out, theme)
    finally:
        device.run("uninstall", PACKAGE, check=False)
    store_pictures(args.out)


if __name__ == "__main__":
    main()
