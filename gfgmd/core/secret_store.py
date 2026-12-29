"""Encrypt sign-in data at rest: Windows DPAPI for the current user, the desktop keyring's key on Linux.

DPAPI ties the encryption to the signed-in Windows account, so a copied file (or a portable copy
moved to another PC) can't be read; the app then asks for a new sign-in. On Linux the key is in the
keyring (keyring_linux.py), which the user's own sign-in opens. Without a keyring (a server, say) the
data is stored in a file only its owner can read.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

if sys.platform != "win32":
    from gfgmd.core import keyring_linux

T = TypeVar("T")

# How often a file that is being read or replaced is tried again, and how long after.
_TRIES = 10
_PAUSE_S = 0.02

_MAGIC_DPAPI = b"GFGD1"
_MAGIC_KEYRING = b"GFGK1"
_MAGIC_PLAIN = b"GFGP1"
_NONCE_BYTES = 32
_CHECK_BYTES = 32


class SecretError(Exception):
    """Stored sign-in data can't be written or read (another Windows account or PC, or a damaged file).

    The message suits the log; the app shows its own text.
    """


def _keys(key: bytes, entropy: bytes) -> tuple[bytes, bytes]:
    """One key to encrypt and one to check with, for this use of the keyring's key only."""
    return hmac.digest(key, b"encrypt" + entropy, "sha256"), hmac.digest(key, b"check" + entropy, "sha256")


def _mask(data: bytes, key: bytes, nonce: bytes) -> bytes:
    """Encrypt or decrypt with SHAKE-256's output for a key and a nonce used once: the standard library has
    no cipher."""
    stream = hashlib.shake_256(key + nonce).digest(len(data))
    return (int.from_bytes(data, "little") ^ int.from_bytes(stream, "little")).to_bytes(len(data), "little")


def seal(data: bytes, key: bytes, entropy: bytes) -> bytes:
    """Encrypt data, with a check value over the result: the nonce, the check value, and the encrypted data."""
    encrypting, checking = _keys(key, entropy)
    nonce = secrets.token_bytes(_NONCE_BYTES)
    hidden = _mask(data, encrypting, nonce)
    return nonce + hmac.digest(checking, nonce + hidden, "sha256") + hidden


def unseal(sealed: bytes, key: bytes, entropy: bytes) -> bytes:
    """Decrypt what seal() made; SecretError when anything in it, the key, or its use is different."""
    encrypting, checking = _keys(key, entropy)
    nonce, rest = sealed[:_NONCE_BYTES], sealed[_NONCE_BYTES:]
    check, hidden = rest[:_CHECK_BYTES], rest[_CHECK_BYTES:]
    if len(check) != _CHECK_BYTES or not hmac.compare_digest(check, hmac.digest(checking, nonce + hidden, "sha256")):
        raise SecretError("The saved sign-in is damaged or belongs to another account; sign in again")
    return _mask(hidden, encrypting, nonce)


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _CryptProtectData = _crypt32.CryptProtectData
    _CryptProtectData.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob), wintypes.LPVOID,
                                  wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _CryptProtectData.restype = wintypes.BOOL
    _CryptUnprotectData = _crypt32.CryptUnprotectData
    _CryptUnprotectData.argtypes = [ctypes.POINTER(_Blob), wintypes.LPVOID, ctypes.POINTER(_Blob), wintypes.LPVOID,
                                    wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_Blob)]
    _CryptUnprotectData.restype = wintypes.BOOL
    _LocalFree = _kernel32.LocalFree
    _LocalFree.argtypes = [wintypes.HLOCAL]
    _LocalFree.restype = wintypes.HLOCAL
    _UI_FORBIDDEN = 0x1

    def _blob(data: bytes) -> tuple[_Blob, ctypes.Array[ctypes.c_char]]:
        buffer = ctypes.create_string_buffer(data, len(data))
        return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer

    def _take(blob: _Blob) -> bytes:
        try:
            return ctypes.string_at(blob.pbData, blob.cbData)
        finally:
            _LocalFree(ctypes.cast(blob.pbData, wintypes.HLOCAL))

    def protect(data: bytes, entropy: bytes) -> bytes:
        """Encrypt for the current Windows user."""
        source, _keep1 = _blob(data)
        extra, _keep2 = _blob(entropy)
        result = _Blob()
        if not _CryptProtectData(ctypes.byref(source), "gfgRoyal Media Downloader sign-in", ctypes.byref(extra),
                                 None, None, _UI_FORBIDDEN, ctypes.byref(result)):
            raise SecretError(f"Windows couldn't protect the sign-in on this PC (error {ctypes.get_last_error()})")
        return _MAGIC_DPAPI + _take(result)

    def unprotect(data: bytes, entropy: bytes) -> bytes:
        """Decrypt data protect() wrote for this Windows user."""
        if not data.startswith(_MAGIC_DPAPI):
            raise SecretError("The saved sign-in is damaged; sign in again")
        source, _keep1 = _blob(data[len(_MAGIC_DPAPI):])
        extra, _keep2 = _blob(entropy)
        result = _Blob()
        if not _CryptUnprotectData(ctypes.byref(source), None, ctypes.byref(extra), None, None, _UI_FORBIDDEN,
                                   ctypes.byref(result)):
            raise SecretError("The saved sign-in belongs to another Windows account or PC; sign in again")
        return _take(result)
else:
    def protect(data: bytes, entropy: bytes) -> bytes:
        """Encrypt with the keyring's key; without a keyring the data is stored as is in an owner-only file
        (see write_secret)."""
        key = keyring_linux.key()
        return _MAGIC_PLAIN + data if key is None else _MAGIC_KEYRING + seal(data, key, entropy)

    def unprotect(data: bytes, entropy: bytes) -> bytes:
        """Read data protect() wrote."""
        if data.startswith(_MAGIC_PLAIN):
            return data[len(_MAGIC_PLAIN):]
        if not data.startswith(_MAGIC_KEYRING):
            raise SecretError("The saved sign-in is damaged; sign in again")
        key = keyring_linux.key()
        if key is None:
            raise SecretError("The desktop's keyring, which holds the sign-ins' key, can't be opened")
        return unseal(data[len(_MAGIC_KEYRING):], key, entropy)


def _when_free(action: Callable[[], T]) -> T:
    """Run a file action, again after a moment while another thread or program has the file: Windows neither
    replaces a file that is being read nor opens one that is being replaced."""
    for _ in range(_TRIES - 1):
        try:
            return action()
        except PermissionError:
            time.sleep(_PAUSE_S)
    return action()


def write_secret(path: Path, data: bytes, entropy: bytes) -> None:
    """Encrypt and write atomically, readable only by the current user where the OS supports it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = protect(data, entropy)
    temp = path.with_name(path.name + ".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(blob)
        handle.flush()
        os.fsync(handle.fileno())
    _when_free(lambda: os.replace(temp, path))


def read_secret(path: Path, entropy: bytes) -> bytes:
    """Read and decrypt; raises SecretError when it can't be decrypted, FileNotFoundError when absent."""
    return unprotect(_when_free(path.read_bytes), entropy)


def wipe(path: Path) -> None:
    """Overwrite a plain-text file with zeros, then delete it (best effort on SSDs)."""
    try:
        size = path.stat().st_size
        with path.open("r+b") as handle:
            handle.write(b"\0" * size)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        pass
    path.unlink(missing_ok=True)
