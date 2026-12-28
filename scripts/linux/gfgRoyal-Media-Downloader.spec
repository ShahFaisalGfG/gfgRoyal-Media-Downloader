# gfgRoyal-Media-Downloader.spec - the Linux build: the window, the command line (gfgmd), and what browsers start
# for the extension, in one folder.
#
# The programs share _internal, so the command line starts without unpacking anything. Run it
# through scripts/linux/build.sh.

import re
from pathlib import Path

ROOT = Path(SPECPATH).parent.parent  # noqa: F821 - PyInstaller's own name

# What a distribution must supply itself. The graphics driver, the fonts' settings, and the sound
# system are the PC's own, and a driver newer than this build needs the PC's newer C++ library
# (AppImage's excludelist says the same).
SYSTEM_LIBRARIES = re.compile(
    r"lib(stdc\+\+|gcc_s|GL|EGL|GLX|OpenGL|GLdispatch|GLESv2|glapi|drm|gbm|va|va-drm|va-x11|vdpau|X11|X11-xcb|xcb"
    r"|wayland-client|asound|pulse|pulsecommon.*|jack|pipewire-.*|fontconfig|freetype|harfbuzz|expat|z|com_err"
    r"|nss3|nssutil3|smime3|ssl3|softokn3|freebl3|freeblpriv3|nspr4|plc4|plds4|glib-2\.0|gthread-2\.0|gio-2\.0|gobject-2\.0|gmodule-2\.0|dbus-1|systemd|udev|selinux|mount|blkid|uuid)(-[\d.]+)?\.so(\.\d+)*")
# What only the sound system's own library uses, and Qt's parts for a PC without a desktop, for an
# on-screen keyboard, and for PDF pictures. Of Chromium, its developer tools and its other languages: the app is in English.
UNUSED = re.compile(
    r".*/plugins/(egldeviceintegrations/.*|generic/.*|platforms/libq(eglfs|linuxfb|minimal|minimalegl|vkkhrdisplay|vnc)\.so"
    r"|imageformats/libqpdf\.so|platforminputcontexts/libqtvirtualkeyboardplugin\.so)"
    r"|.*/qtwebengine_devtools_resources\.pak|.*/qtwebengine_locales/(?!en-US\.pak).*"
    r"|(.*/)?lib(Qt6(Pdf|VirtualKeyboard\w*|EglFS\w*|EglFsKms\w*)|sndfile|vorbis|vorbisenc|ogg|FLAC|opus|mp3lame|mpg123|asyncns|gcrypt"
    r"|gpg-error|apparmor|cap)\.so(\.\d+)*")
# Windows' side of the modules that have one per system (tests/test_build_lists.py keeps this complete).
OTHER_SYSTEM = [
    "gfgmd.services.autostart_windows", "gfgmd.services.browsers_windows", "gfgmd.services.gfglock_windows",
    "gfgmd.services.page_place", "gfgmd.services.update_windows", "gfgmd.system.channel_windows",
    "gfgmd.system.desktop_windows", "gfgmd.system.windows",
]
# Python's parts for typing in a terminal (readline's library is under the GPL) and for building packages.
NOT_USED = ["readline", "curses", "_curses", "setuptools", "pkg_resources"]
QT = ["PySide6", "shiboken6"]


def analysis(script, **options):
    """What one program needs, without the libraries every distribution has."""
    found = Analysis([str(ROOT / "gfgmd" / script)], pathex=[str(ROOT)],  # noqa: F821
                     hookspath=[str(ROOT / "hooks")],
                     runtime_hooks=[str(ROOT / "hooks" / "pyi_rth_certificates.py")], **options)
    # The links to the libraries are among the data.
    found.binaries, found.datas = (
        [entry for entry in entries if not SYSTEM_LIBRARIES.fullmatch(Path(entry[0]).name) and not UNUSED.fullmatch(entry[0])]
        for entries in (found.binaries, found.datas))
    return found


NAME = "gfgRoyal-Media-Downloader"
window = analysis("__main__.py", excludes=[*OTHER_SYSTEM, *NOT_USED], hiddenimports=["gfgmd.services.webengine"],
                  binaries=[("/opt/libblocker.so", "gfgmd/assets/blocker")],
                  datas=[(str(ROOT / "gfgmd" / "qml"), "gfgmd/qml"), (str(ROOT / "gfgmd" / "assets"), "gfgmd/assets"),
                         ("/opt/extension", "extension")])
command = analysis("cli.py", excludes=[*OTHER_SYSTEM, *NOT_USED, *QT],
                   datas=[(str(ROOT / "skills" / "gfgmd"), "skills/gfgmd")])
host = analysis("host_entry.py", excludes=[*OTHER_SYSTEM, *NOT_USED, *QT])
programs = [EXE(PYZ(found.pure), found.scripts, [], exclude_binaries=True, name=name, strip=False, upx=False)  # noqa: F821
            for name, found in ((NAME, window), ("gfgmd", command), (f"{NAME}-host", host))]
COLLECT(*programs, *(part for found in (window, command, host) for part in (found.binaries, found.datas)),  # noqa: F821
        name=NAME, strip=False, upx=False)
