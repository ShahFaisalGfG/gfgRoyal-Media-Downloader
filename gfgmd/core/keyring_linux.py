"""The key that seals sign-ins on Linux, kept in the desktop's keyring (GNOME Keyring, KWallet, KeePassXC).

It is reached through libsecret, which desktops ship. Without a keyring there is no key.
"""

from __future__ import annotations

import ctypes
import os
import secrets
import sys
import threading
from typing import Any

assert sys.platform != "win32"  # tells pyright whose code this is

_KEY_BYTES = 32
_LABEL = b"gfgRoyal Media Downloader sign-ins"
_COLLECTION = b"default"
_ATTRIBUTE = (b"purpose", b"sign-ins")


class _Attribute(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("type", ctypes.c_int)]


class _Schema(ctypes.Structure):
    """SecretSchema: what an entry of the keyring is found by."""

    _fields_ = [("name", ctypes.c_char_p), ("flags", ctypes.c_int), ("attributes", _Attribute * 32),
                ("reserved", ctypes.c_int), ("more", ctypes.c_void_p * 7)]


_SCHEMA = _Schema(b"com.gfgroyal.mediadownloader", 0, (_Attribute * 32)(_Attribute(_ATTRIBUTE[0], 0)))
_lock = threading.Lock()
_asked = False
_key: bytes | None = None


def key() -> bytes | None:
    """The key, made the first time; None without a keyring, or when the user kept it locked. Asked for once
    while the program runs, as the desktop may show a password window for it."""
    global _asked, _key
    with _lock:
        if not _asked:
            _key = _read_or_make()
            _asked = True
        return _key


def _read_or_make() -> bytes | None:
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") \
            and not os.path.exists(os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), "bus")):
        return None  # no desktop to ask
    try:
        library = ctypes.CDLL("libsecret-1.so.0")
    except OSError:
        return None
    failed, found = _look_up(library)
    if failed or found is not None:
        return found
    made = secrets.token_bytes(_KEY_BYTES)
    problem = ctypes.c_void_p()
    library.secret_password_store_sync.restype = ctypes.c_int
    stored = library.secret_password_store_sync(ctypes.byref(_SCHEMA), _COLLECTION, _LABEL, made.hex().encode(), None,
                                                ctypes.byref(problem), *_ATTRIBUTE, None)
    # Read back: two programs of this app that start together must end with one key.
    return _look_up(library)[1] if stored and not problem else None


def _look_up(library: Any) -> tuple[bool, bytes | None]:
    """(whether the keyring couldn't be asked, the key it holds)."""
    library.secret_password_lookup_sync.restype = ctypes.c_void_p
    problem = ctypes.c_void_p()
    text = library.secret_password_lookup_sync(ctypes.byref(_SCHEMA), None, ctypes.byref(problem), *_ATTRIBUTE, None)
    if problem:
        return True, None
    if not text:
        return False, None
    try:
        found = bytes.fromhex(ctypes.string_at(text).decode("ascii"))
    except ValueError:
        return True, None
    finally:
        library.secret_password_free(ctypes.c_void_p(text))
    return (False, found) if len(found) == _KEY_BYTES else (True, None)
