"""Cut Microsoft's Fluent System Icons down to the icons the gfgRoyal apps draw outlined, and filled
while chosen (a page tab, a Preferences section, a chosen segment, a toggle that is on), with every
other icon of the apps that run on Linux, which has no Segoe icon font, and write the two small fonts
and their MIT license into gfgmd/assets/fonts.

Media Downloader, gfgLock, gfgShield, and CC-Gen-Ultimate ship the same two files, so the lists
here cover all four; copy the written files into the other apps unchanged. Each app's
Theme.qml maps its icon names to the glyphs this script prints (Theme.fluentIcons).

Needs fontTools (pip install fonttools), which the app itself doesn't use. The sources come from a
pinned commit and are checked against their SHA-256; pass a folder that already holds them (with the
names below, without the fonts/ prefix) to skip the download.

Run from any folder:  python scripts/make_icon_fonts.py [FOLDER]
"""

import hashlib
import json
import os
import sys
import tempfile
import urllib.request

from fontTools import subset  # pyright: ignore[reportMissingImports]  # a tool for this script only

# Resolved from this script's location (scripts/), so it runs from any working directory.
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(_REPO_ROOT, "gfgmd", "assets", "fonts")
LICENSE_NAME = "LICENSE-FluentSystemIcons.txt"

COMMIT = "a3de63245b4fa49c30e20d9838593a105affe774"
SOURCE = f"https://raw.githubusercontent.com/microsoft/fluentui-system-icons/{COMMIT}/"
SOURCES = {
    "fonts/FluentSystemIcons-Regular.ttf": "dcbc53cef37733e7b872c9909aec4d09dab7583879ccebc6c8574236280f1efb",
    "fonts/FluentSystemIcons-Filled.ttf": "4bca8bf545d00b7a12c226748d78fd483a77fa314c45dbaed1fedd56cb275eaf",
    "fonts/FluentSystemIcons-Regular.json": "0b2a831d13a0601e68298ee806971299e18837bb78815170f3464ed476be6ec6",
    "fonts/FluentSystemIcons-Filled.json": "8dd85fdb51650da93404583c12e0823cae4633bb252b8b2c7d6ea839840af101",
    "LICENSE": "69bc45dc42b9acb96a69823adbc6ae538374e3c0bde169b855b32c48eaaef52f",
}
STYLES = ("Regular", "Filled")
# The 20 px designs: the size the apps' icons are drawn at, so their strokes match Segoe Fluent Icons.
SIZE = 20

# Each app's icon name (Theme.icons) and the Fluent icon drawn for it.
ICONS = {
    # Media Downloader
    "download": "arrow_download",
    "library": "library",
    "bell": "alert",
    "key": "key",
    "settings": "settings",
    "video": "video",
    "audio": "music_note_2",
    "globe": "globe",
    "repair": "wrench",
    "sync": "arrow_sync",
    "list": "text_bullet_list_ltr",
    "photo": "image",
    "auto": "flash",
    "shuffle": "arrow_shuffle",
    "repeatAll": "arrow_repeat_all",
    "repeatOne": "arrow_repeat_1",
    # gfgLock
    "lock": "lock_closed",
    "unlock": "lock_open",
    "speed": "top_speed",
    "notify": "alert",
    "more": "more_horizontal",
    "view": "eye",
    "hide": "eye_off",
    # gfgShield
    "shield": "shield",
    # CC-Gen-Ultimate
    "mic": "mic",
    "characters": "local_language",
    "speaker": "speaker_2",
    "workflow": "text_bullet_list_ltr",
    "captions": "closed_caption",
}
# The rest of the icons in Media Downloader, gfgLock, and CC-Gen-Ultimate, drawn from these fonts on Linux only.
LINUX_ICONS = {
    "add": "add",
    "remove": "subtract",
    "delete": "delete",
    "clear": "dismiss_circle",
    "cancel": "dismiss",
    "close": "dismiss",
    "minimize": "subtract",
    "maximize": "maximize",
    "restore": "square_multiple",
    "info": "info",
    "completed": "checkmark_circle",
    "check": "checkmark",
    "error": "error_circle",
    "warning": "warning",
    "refresh": "arrow_clockwise",
    "back": "arrow_left",
    "onward": "arrow_right",
    "chevronDown": "chevron_down",
    "chevronUp": "chevron_up",
    "chevronRight": "chevron_right",
    "openExternal": "open",
    "home": "home",
    "menu": "navigation",
    "play": "play",
    "pause": "pause",
    "stop": "stop",
    "folder": "folder",
    "file": "document",
    "grid": "grid",
    "folderOpen": "folder_open",
    "link": "link",
    "paste": "clipboard_paste",
    "copy": "copy",
    "history": "history",
    "account": "person",
    "save": "save",
    "print": "print",
    "newFolder": "folder_add",
    "search": "search",
    "filter": "filter",
    "calendar": "calendar_ltr",
    "clock": "clock",
    "live": "live",
    "subtitles": "subtitles",
    "power": "power",
    "moon": "weather_moon",
    "up": "arrow_up",
    "downArrow": "arrow_down",
    "skip": "next",
    "fullscreen": "full_screen_maximize",
    "exitFullscreen": "full_screen_minimize",
    "volume": "speaker_2",
    "mute": "speaker_mute",
    "previous": "previous",
    "next": "next",
    "rewind": "rewind",
    "forward": "fast_forward",
    "lyrics": "text_quote",
    "pin": "pin",
    "heart": "heart",
    "unpin": "pin_off",
    "rotate": "arrow_rotate_clockwise",
    "zoomIn": "zoom_in",
    "zoomOut": "zoom_out",
    "fitPage": "page_fit",
    "slideshow": "slide_multiple_arrow_right",
    "openFile": "document_arrow_right",
    "fileImage": "image",
    "fileVideo": "video",
    "fileAudio": "music_note_2",
    "fileApp": "app_generic",
    "filePdf": "document_pdf",
    "fileDocument": "document_text",
    "fileArchive": "folder_zip",
    "drive": "hard_drive",
    "rename": "rename",
    "import": "arrow_import",
    "heartFilled": "heart",
    "edit": "edit",
}


def fetch(folder: str) -> None:
    """Download any source missing from the folder, and check every one against its SHA-256."""
    for path, digest in SOURCES.items():
        target = os.path.join(folder, os.path.basename(path))
        if not os.path.exists(target):
            print("Downloading", path)
            with urllib.request.urlopen(SOURCE + path, timeout=60) as response, open(target, "wb") as out:
                out.write(response.read())
        with open(target, "rb") as handle:
            if hashlib.sha256(handle.read()).hexdigest() != digest:
                raise SystemExit(f"{target} isn't the pinned {path}; delete it and run again")


def glyphs(folder: str) -> dict[str, tuple[int, int]]:
    """Each icon name's code point in the regular font and in the filled one."""
    maps = {}
    for style in STYLES:
        with open(os.path.join(folder, f"FluentSystemIcons-{style}.json"), encoding="utf-8") as handle:
            maps[style] = json.load(handle)
    found = {}
    for name, fluent in (ICONS | LINUX_ICONS).items():
        points = tuple(maps[style][f"ic_fluent_{fluent}_{SIZE}_{style.lower()}"] for style in STYLES)
        # QML strings spell a glyph as one \uXXXX escape, so it has to sit in the Basic Multilingual Plane.
        if max(points) > 0xFFFF:
            raise SystemExit(f"{fluent} is outside U+FFFF; pick another icon for {name}")
        found[name] = (points[0], points[1])
    return found


def cut(source: str, target: str, points: set[int]) -> None:
    """Write a copy of the font that holds only these code points."""
    options = subset.Options()
    options.layout_features = []
    options.notdef_outline = True
    font = subset.load_font(source, options)
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=sorted(points))
    subsetter.subset(font)
    subset.save_font(font, target, options)


def write_license(folder: str) -> None:
    with open(os.path.join(folder, "LICENSE"), encoding="utf-8") as handle:
        text = handle.read().replace("\r\n", "\n").strip()
    notice = ("Fluent System Icons, https://github.com/microsoft/fluentui-system-icons\n"
              "Cut down to the icons the app draws (scripts/make_icon_fonts.py in gfgRoyal Media Downloader).\n\n"
              + text + "\n")
    with open(os.path.join(FONT_DIR, LICENSE_NAME), "wb") as out:
        out.write(notice.encode("utf-8"))


def main() -> None:
    os.makedirs(FONT_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        folder = sys.argv[1] if len(sys.argv) > 1 else temp
        fetch(folder)
        found = glyphs(folder)
        for index, style in enumerate(STYLES):
            target = os.path.join(FONT_DIR, f"FluentSystemIcons-{style}.ttf")
            cut(os.path.join(folder, f"FluentSystemIcons-{style}.ttf"), target, {pair[index] for pair in found.values()})
            print(f"Wrote {target} ({os.path.getsize(target) / 1024:.1f} KB)")
        write_license(folder)
    print("\nTheme.fluentIcons, name: [outlined, filled]:")
    for name, (regular, filled) in found.items():
        print(f'        {name}: ["\\u{regular:04X}", "\\u{filled:04X}"],')


if __name__ == "__main__":
    main()
