"""Download, verify, and install the managed copies of yt-dlp, FFmpeg, Deno, gallery-dl, and spotDL.

Each package comes from its project's official releases (GitHub, or Codeberg for gallery-dl) and must
match the SHA-256 the project publishes: a checksum list beside the release's files, or the hash
GitHub records for each file. Downloads use HTTPS only and may be redirected only to those hosts;
they resume after an interruption and stop at a size limit. A package is unpacked (or, for a single
program file, copied) into a staging folder, checked for paths that would escape it, smoke-tested,
and only then made current by rewriting the manifest atomically. The previous version stays on disk
for one rollback.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import http.client
import json
import lzma
import os
import platform
import re
import shutil
import stat
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO, Any
from urllib.parse import urlsplit

from gfgmd.core import web
from gfgmd.core.locks import FileLock
from gfgmd.core.tools import EXTRA_TOOLS, MANIFEST, read_manifest, version_check

ALLOWED_HOSTS = ("github.com", "api.github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com", "github-releases.githubusercontent.com",
                 "codeload.github.com", "codeberg.org")
MAX_PACKAGE_BYTES = 400 * 1024 * 1024
MAX_UNPACKED_BYTES = 1024 * 1024 * 1024
MAX_CHECKSUM_BYTES = 256 * 1024
# A release's description of itself (its files, their links and hashes) from the forge's API.
MAX_RELEASE_BYTES = 2 * 1024 * 1024
TIMEOUT_S = 30
# A program written a moment ago can be held by the antivirus while it scans it, and a self-unpacking
# one (gallery-dl, spotDL) can take a minute to start the first time on a slower PC, with each file
# it unpacks scanned; so its first start gets a long wait and a few tries before the install gives up.
FIRST_START_TIMEOUT_S = 120
FIRST_START_TRIES = 3
FIRST_START_PAUSE_S = 5
# A file or folder being moved into place can be held for a moment too, by the antivirus or a program reading it.
MOVE_TRIES = 20
MOVE_PAUSE_S = 0.5
# The C library spotDL's Linux build asks for: Ubuntu 24.04, Debian 13, and Fedora 39 have it.
SPOTDL_GLIBC = (2, 38)
_CHUNK = 256 * 1024
_LOCK_CHECK_S = 0.5

# What a failed install means, as the window and the command line say it; the details go to the log.
INSTALL_OFFLINE = "Couldn't download the tools. Check your internet connection and try again."
INSTALL_UNSAFE = "The tools download didn't pass the safety checks, so nothing was installed. Try again later."
INSTALL_SAVE = "The tools couldn't be saved on this PC. Check that the drive has free space, then try again."
INSTALL_FAILED = "The download tools couldn't be installed. Try again."
_KEEP_DOWNLOADS_S = 7 * 24 * 3600  # an unfinished download can go on for this long
_HEX64 = re.compile(r"\b([0-9a-fA-F]{64})\b")
_TAG = re.compile(r"/releases/download/([^/]+)/")
# Write failures that mean the drive is full or the folder is locked, not that the connection dropped.
_DISK_ERRNOS = (errno.ENOSPC, errno.EACCES)

Progress = Callable[[str, int, int], None]  # (stage text, bytes done, bytes total)


class ToolInstallError(Exception):
    """A package could not be fetched, verified, or installed; the message suits the log, not the screen."""


class ToolDownloadError(ToolInstallError):
    """A package or its checksums couldn't be downloaded: no connection, or a server error."""


class ToolMissingError(ToolInstallError):
    """One of the app's tools that is needed for this isn't installed yet."""


class ToolVerifyError(ToolInstallError):
    """A package failed a safety check: its host, size, checksum, contents, or paths."""


class ToolStartError(ToolInstallError):
    """A program from a package didn't run on this PC (often an antivirus blocking it)."""

    def __init__(self, message: str, label: str) -> None:
        super().__init__(message)
        self.label = label


class ToolInstallCancelled(ToolInstallError):
    """The user stopped the install before anything changed."""


@dataclass(frozen=True)
class Package:
    """One downloadable package and the programs it provides."""

    tool: str  # yt-dlp, ffmpeg, deno, gallery-dl, spotdl
    label: str
    base_url: str  # .../releases/latest/download/; "" when `release_api` names the release instead
    # The release's checksum list, from which the asset is picked by the `assets` patterns (best first);
    # when "", the single asset `asset_name` has its own "<asset>.sha256sum" file, or, with
    # `release_api`, the hash GitHub records for the asset is used.
    checksums: str
    assets: tuple[str, ...]
    programs: dict[str, str]  # program name -> file name inside the package
    approx_mb: int
    asset_name: str = ""
    # The forge's "latest release" API (GitHub's or Codeberg's), which lists the release's files with
    # their download links (and, on GitHub, their SHA-256), for projects without a latest-download link.
    release_api: str = ""
    # The asset is the program itself (one file), copied in place of unpacking an archive.
    bare_exe: bool = False


def _arch() -> str:
    return "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"


def runs_here(tool: str) -> bool:
    """False for a program whose builds can't run on this PC: spotDL's needs a newer Linux than some still have."""
    if tool != "spotdl" or os.name == "nt":
        return True
    library, version = platform.libc_ver()
    numbers = tuple(int(part) for part in version.split(".") if part.isdigit())
    return library != "glibc" or numbers >= SPOTDL_GLIBC


def packages(channel: str = "stable") -> list[Package]:
    """The packages for this PC: yt-dlp (stable or nightly), FFmpeg, and Deno, which every download
    needs, then gallery-dl and spotDL, which some links use."""
    windows, arm = os.name == "nt", _arch() == "arm64"
    ending = ".exe" if windows else ""
    if windows:
        ytdlp = r"yt-dlp_win_arm64\.zip" if arm else r"yt-dlp_win\.zip"
        ytdlp_program = "yt-dlp.exe"
        ffmpeg = r"ffmpeg-master-latest-winarm64-gpl\.zip" if arm else r"ffmpeg-master-latest-win64-gpl\.zip"
        deno = "deno-aarch64-pc-windows-msvc.zip" if arm else "deno-x86_64-pc-windows-msvc.zip"
        gallery_dl, spotdl = r"gallery-dl\.exe", r"spotdl-[0-9.]+-win32\.exe"
    else:
        ytdlp = r"yt-dlp_linux_aarch64\.zip" if arm else r"yt-dlp_linux\.zip"
        ytdlp_program = "yt-dlp_linux_aarch64" if arm else "yt-dlp_linux"
        ffmpeg = r"ffmpeg-master-latest-linuxarm64-gpl\.tar\.xz" if arm else r"ffmpeg-master-latest-linux64-gpl\.tar\.xz"
        deno = "deno-aarch64-unknown-linux-gnu.zip" if arm else "deno-x86_64-unknown-linux-gnu.zip"
        gallery_dl, spotdl = r"gallery-dl\.bin", r"spotdl-[0-9.]+-linux"
    ytdlp_repo = "yt-dlp/yt-dlp-nightly-builds" if channel == "nightly" else "yt-dlp/yt-dlp"
    every = [
        Package("yt-dlp", "yt-dlp", f"https://github.com/{ytdlp_repo}/releases/latest/download/", "SHA2-256SUMS",
                (ytdlp,), {"yt-dlp": ytdlp_program}, 35),
        # yt-dlp's patched static builds (yt-dlp recommends them); the "-shared" variants need DLLs.
        Package("ffmpeg", "FFmpeg", "https://github.com/yt-dlp/FFmpeg-Builds/releases/latest/download/",
                "checksums.sha256", (ffmpeg,), {"ffmpeg": f"ffmpeg{ending}", "ffprobe": f"ffprobe{ending}"},
                200 if windows else 130),
        Package("deno", "Deno", "https://github.com/denoland/deno/releases/latest/download/", "", (),
                {"deno": f"deno{ending}"}, 45, asset_name=deno),
        # gallery-dl publishes its builds and their checksums on Codeberg (its GitHub releases
        # carry no files). The x64 build runs on ARM64 Windows through emulation.
        Package("gallery-dl", "gallery-dl", "", "SHA256SUMS", (gallery_dl,),
                {"gallery-dl": f"gallery-dl{ending}"}, 22 if windows else 29,
                release_api="https://codeberg.org/api/v1/repos/mikf/gallery-dl/releases/latest", bare_exe=True),
        # spotDL's release lists no checksum file; GitHub records each file's SHA-256 instead.
        Package("spotdl", "spotDL", "", "", (spotdl,), {"spotdl": f"spotdl{ending}"}, 47 if windows else 77,
                release_api="https://api.github.com/repos/spotDL/spotify-downloader/releases/latest",
                bare_exe=True),
    ]
    return [package for package in every if runs_here(package.tool)]


class _AllowedHostsOnly(urllib.request.HTTPRedirectHandler):
    """Follows redirects only to the release hosts, remembering each one (the release tag is in the first)."""

    def __init__(self, hosts: tuple[str, ...]) -> None:
        super().__init__()
        self.hosts = hosts
        self.chain: list[str] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102 - urllib's hook
        check_url(newurl, self.hosts)
        self.chain.append(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check_url(url: str, hosts: tuple[str, ...] = ALLOWED_HOSTS) -> None:
    """Allow only HTTPS URLs on the release hosts (GitHub's, and Codeberg for gallery-dl)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or host not in hosts:
        raise ToolVerifyError(f"Refused to download from {host or url}: only GitHub and Codeberg over HTTPS "
                              "are allowed")


def open_url(url: str, headers: dict[str, str] | None = None, hosts: tuple[str, ...] = ALLOWED_HOSTS) -> Any:
    """Open a release URL, following redirects only to the release hosts."""
    check_url(url, hosts)
    request = urllib.request.Request(url, headers={"User-Agent": web.USER_AGENT, **(headers or {})})
    redirects = _AllowedHostsOnly(hosts)
    response = web.open_url(request, TIMEOUT_S, redirects=redirects)  # through the app's proxy
    response.redirect_chain = redirects.chain
    return response


Opener = Callable[[str, dict[str, str] | None], Any]


def read_text(url: str, opener: Opener = open_url, limit: int = MAX_CHECKSUM_BYTES) -> tuple[str, str]:
    """A small text file, and the redirect that named its release (GitHub's latest-download link
    redirects to /releases/download/<tag>/ before its download servers)."""
    try:
        with opener(url, None) as response:
            data = response.read(limit + 1)
            chain = [*getattr(response, "redirect_chain", []), response.geturl()]
            final = next((link for link in chain if _TAG.search(link)), chain[-1])
    except urllib.error.HTTPError as error:
        raise ToolDownloadError(f"{url} answered HTTP {error.code}") from error
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as error:
        host = urlsplit(url).hostname or url
        raise ToolDownloadError(f"Couldn't reach {host}: {getattr(error, 'reason', error)}") from error
    if len(data) > limit:
        raise ToolVerifyError(f"{url} is unexpectedly large")
    return data.decode("utf-8", errors="replace"), final


def parse_checksums(text: str) -> dict[str, str]:
    """`<sha256>  <name>` lines (sha256sum format, optional "*" binary marker) as {name: hash}."""
    sums: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and _HEX64.fullmatch(parts[0]):
            sums[parts[-1].lstrip("*")] = parts[0].lower()
    return sums


def release_tag(final_url: str) -> str:
    """The release tag in a resolved download URL, or ""."""
    match = _TAG.search(final_url)
    return match.group(1) if match else ""


@dataclass(frozen=True)
class Resolved:
    """A package's chosen asset, its expected hash, and the release it belongs to."""

    package: Package
    asset: str
    sha256: str
    tag: str
    url: str = ""  # the asset's own download link; "" means the package's base URL plus the asset

    @property
    def download_url(self) -> str:
        """Where the asset downloads from."""
        return self.url or self.package.base_url + self.asset


def resolve(package: Package, opener: Opener = open_url) -> Resolved:
    """Find the asset to download and the hash it must have."""
    if package.release_api:
        return _resolve_release(package, opener)
    if package.checksums:
        text, final = read_text(package.base_url + package.checksums, opener)
        sums = parse_checksums(text)
        asset = _pick(package, sums)
        return Resolved(package, asset, sums[asset], release_tag(final))
    asset = package.asset_name
    text, final = read_text(package.base_url + asset + ".sha256sum", opener)
    match = _HEX64.search(text)
    if match is None:
        raise ToolVerifyError(f"{package.label}'s checksum file has no SHA-256")
    return Resolved(package, asset, match.group(1).lower(), release_tag(final))


def _resolve_release(package: Package, opener: Opener) -> Resolved:
    """Find the asset from the forge's release API: its link, its tag, and the hash from the release's
    checksum list, or from the SHA-256 GitHub records for the asset."""
    text, _ = read_text(package.release_api, opener, MAX_RELEASE_BYTES)
    try:
        release = json.loads(text)
    except ValueError as error:
        raise ToolVerifyError(f"{package.label}'s release information can't be read") from error
    listed = release.get("assets") if isinstance(release, dict) else None
    files = {item["name"]: item for item in listed or []
             if isinstance(item, dict) and isinstance(item.get("name"), str)}
    asset = _pick(package, files)
    url = files[asset].get("browser_download_url")
    if not isinstance(url, str):
        raise ToolVerifyError(f"{package.label}'s release gives no link for {asset}")
    check_url(url)
    if package.checksums:
        listing = files.get(package.checksums, {}).get("browser_download_url")
        if not isinstance(listing, str):
            raise ToolVerifyError(f"{package.label}'s release has no {package.checksums}")
        check_url(listing)
        sha256 = parse_checksums(read_text(listing, opener)[0]).get(asset, "")
    else:
        digest = str(files[asset].get("digest") or "")
        sha256 = digest.removeprefix("sha256:") if digest.startswith("sha256:") else ""
    if not _HEX64.fullmatch(sha256):
        raise ToolVerifyError(f"{package.label}'s release publishes no SHA-256 for {asset}")
    return Resolved(package, asset, sha256.lower(), str(release.get("tag_name") or ""), url)


def _pick(package: Package, files: dict[str, Any]) -> str:
    """The first file name (from a checksum list or a release) that matches the package's patterns,
    best pattern first."""
    for pattern in package.assets:
        regex = re.compile(pattern)
        for name in sorted(files):
            if regex.fullmatch(name):
                return name
    raise ToolVerifyError(f"{package.label}'s release has no build for this PC that the app recognizes")


def _move(source: Path, target: Path) -> None:
    """Move a file or folder into place, waiting for a program that holds either one."""
    for tries_left in reversed(range(MOVE_TRIES)):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if not tries_left:
                raise
            time.sleep(MOVE_PAUSE_S)


def _hash_file(path: Path) -> hashlib._Hash:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest


def download(url: str, target: Path, sha256: str, progress: Progress | None = None,
             cancel: threading.Event | None = None, opener: Opener = open_url,
             limit: int = MAX_PACKAGE_BYTES) -> Path:
    """Download to target, resuming a ".part" file, and verify the SHA-256; returns target. A finished
    download that an earlier try left there (its install failed later on) is used again."""
    if target.is_file() and _hash_file(target).hexdigest() == sha256.lower():
        return target
    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    start = part.stat().st_size if part.exists() else 0
    digest = _hash_file(part) if start else hashlib.sha256()
    headers = {"Range": f"bytes={start}-"} if start else None
    try:
        with opener(url, headers) as response:
            status = getattr(response, "status", 200)
            if start and status != 206:  # the server ignored the range: start over
                start, digest = 0, hashlib.sha256()
            length = response.headers.get("Content-Length")
            total = start + int(length) if length and length.isdigit() else 0
            if total > limit:
                raise ToolVerifyError("The package is larger than expected")
            done = start
            with part.open("ab" if start else "wb") as handle:
                while True:
                    if cancel is not None and cancel.is_set():
                        raise ToolInstallCancelled("Download cancelled")
                    chunk = response.read(_CHUNK)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > limit:
                        raise ToolVerifyError("The package is larger than expected")
                    handle.write(chunk)
                    digest.update(chunk)
                    if progress is not None:
                        progress("Downloading", done, total)
    except urllib.error.HTTPError as error:
        if error.code == 416:  # the part file is complete or longer than the asset: start over
            part.unlink(missing_ok=True)
        raise ToolDownloadError(f"The download failed: HTTP {error.code}") from error
    except (urllib.error.URLError, http.client.HTTPException, OSError) as error:
        if isinstance(error, OSError) and error.errno in _DISK_ERRNOS:
            raise  # the drive refused the file, not the connection: the caller reports it as such
        raise ToolDownloadError(f"The download failed: {getattr(error, 'reason', error)}") from error
    if digest.hexdigest() != sha256.lower():
        part.unlink(missing_ok=True)
        raise ToolVerifyError("The download doesn't match its published checksum, so it was deleted")
    _move(part, target)
    return target


def safe_extract(archive: Path, folder: Path, wanted: set[str] | None = None) -> list[Path]:
    """Unpack a zip or tar.xz into folder, refusing paths that would escape it; returns the files written.

    With `wanted`, only members whose file names are in it are written (FFmpeg's package carries more).
    """
    folder.mkdir(parents=True, exist_ok=True)
    root = folder.resolve()
    written: list[Path] = []
    total = 0
    try:
        with contextlib.closing(_members(archive)) as members:
            for name, size, open_member in members:
                pure = PurePosixPath(name)
                if pure.is_absolute() or ".." in pure.parts or ":" in name or not pure.parts:
                    raise ToolVerifyError(f"The package contains an unsafe path: {name}")
                if wanted is not None and pure.name not in wanted:
                    continue
                total += size
                if total > MAX_UNPACKED_BYTES:
                    raise ToolVerifyError("The package unpacks to more than expected")
                relative = Path(pure.name) if wanted is not None else Path(*pure.parts)
                destination = (root / relative).resolve()
                if not str(destination).startswith(str(root) + os.sep):
                    raise ToolVerifyError(f"The package contains an unsafe path: {name}")
                destination.parent.mkdir(parents=True, exist_ok=True)
                with open_member() as source, destination.open("wb") as sink:
                    shutil.copyfileobj(source, sink, _CHUNK)
                written.append(destination)
    except (zipfile.BadZipFile, tarfile.TarError, lzma.LZMAError, EOFError) as error:
        raise ToolVerifyError("The package is damaged") from error
    return written


def _members(archive: Path) -> Generator[tuple[str, int, Callable[[], IO[bytes]]]]:
    """An archive's files, each as its name, its size, and what opens it. Links and folders are left out."""
    if archive.name.endswith(".tar.xz"):
        with tarfile.open(archive, "r:xz") as bundle:
            for member in bundle:
                if member.isreg():
                    yield member.name, member.size, lambda member=member: bundle.extractfile(member)  # type: ignore[misc]
        return
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            if not info.is_dir() and not stat.S_ISLNK(info.external_attr >> 16):
                yield info.filename.replace("\\", "/"), info.file_size, lambda info=info: bundle.open(info)


def install(package: Package, tools_root: Path, progress: Progress | None = None,
            cancel: threading.Event | None = None, opener: Opener = open_url,
            channel: str = "stable") -> dict[str, Any]:
    """Download, verify, unpack, smoke-test, and switch one package; returns its manifest entries.

    Raises ToolInstallError (a subclass says what went wrong) or OSError when the drive refuses a file.
    """
    progress = progress or (lambda stage, done, total: None)
    progress("Looking for the newest version", 0, 0)
    resolved = resolve(package, opener)
    downloads = tools_root / ".downloads"
    archive = download(resolved.download_url, downloads / resolved.asset, resolved.sha256, progress,
                       cancel, opener)
    progress("Unpacking", 0, 0)
    folder_name = version_folder(resolved)
    staging = tools_root / ".staging" / f"{package.tool}-{folder_name}"
    shutil.rmtree(staging, ignore_errors=True)
    if package.bare_exe:
        # The download is the program: it takes the name the app runs it by.
        staging.mkdir(parents=True)
        shutil.copyfile(archive, staging / next(iter(package.programs.values())))
    else:
        wanted = set(package.programs.values()) if package.tool == "ffmpeg" else None
        safe_extract(archive, staging, wanted)
    programs: dict[str, Path] = {}
    for name, file_name in package.programs.items():
        found = sorted(staging.rglob(file_name), key=lambda path: len(path.parts))
        if not found:
            shutil.rmtree(staging, ignore_errors=True)
            raise ToolVerifyError(f"{package.label}'s package has no {file_name}")
        programs[name] = found[0]
        found[0].chmod(0o755)  # neither a download nor unpacking makes it a program on Linux
    progress("Checking that it works", 0, 0)
    # The version each program reports here goes into the manifest, so Preferences shows it without
    # starting the program again (gallery-dl and spotDL unpack themselves on every start).
    reported: dict[str, str] = {}
    for name, path in programs.items():
        reported[name], why = first_start(name, str(path), cancel)
        if not reported[name]:
            shutil.rmtree(staging, ignore_errors=True)
            if cancel is not None and cancel.is_set():
                raise ToolInstallCancelled("The install was stopped")
            raise ToolStartError(f"{path.name} from {package.label} didn't run on this PC: {why}", package.label)
    final = tools_root / package.tool / folder_name
    shutil.rmtree(final, ignore_errors=True)
    final.parent.mkdir(parents=True, exist_ok=True)
    _move(staging, final)
    entries = {}
    for name, path in programs.items():
        relative = (final / path.relative_to(staging)).relative_to(tools_root).as_posix()
        entries[name] = {"path": relative, "version": reported[name],
                         "sha256": resolved.sha256, "asset": resolved.asset, "tag": resolved.tag,
                         "channel": channel if package.tool == "yt-dlp" else ""}
    update_manifest(tools_root, entries)
    archive.unlink(missing_ok=True)
    progress("Done", 1, 1)
    return entries


def install_all(chosen: list[Package], tools_root: Path, progress: Progress, cancel: threading.Event,
                channel: str = "stable") -> tuple[list[str], list[tuple[Package, Exception]]]:
    """Install packages one after the other; returns the tools installed, and the extras that failed with why.

    An extra (gallery-dl, spotDL) that fails doesn't stop the others; a program every download needs raises
    its ToolInstallError, or OSError when the drive refuses a file. The app and the command line take turns.
    """
    installed: list[str] = []
    failed: list[tuple[Package, Exception]] = []
    lock = FileLock(tools_root / "install", _LOCK_CHECK_S)
    while not lock.acquire():
        progress("Waiting for another install to finish", 0, 0)
        if cancel.is_set():
            raise ToolInstallCancelled("The install was stopped")
    try:
        for index, package in enumerate(chosen, start=1):
            prefix = f"{package.label} ({index} of {len(chosen)})" if len(chosen) > 1 else package.label
            try:
                install(package, tools_root, lambda stage, done, total, p=prefix: progress(f"{p}: {stage}", done, total),
                        cancel, channel=channel)
            except ToolInstallCancelled:
                raise
            except (ToolInstallError, OSError) as error:
                if package.tool not in EXTRA_TOOLS:
                    raise
                failed.append((package, error))
                continue
            installed.append(package.tool)
        remove_unused(tools_root)
    finally:
        lock.release()
    return installed, failed


def failure_text(error: Exception) -> str:
    """What a failed install means, in plain words."""
    if isinstance(error, ToolDownloadError):
        return INSTALL_OFFLINE
    if isinstance(error, ToolVerifyError):
        return INSTALL_UNSAFE
    if isinstance(error, ToolStartError):
        return f"{error.label} didn't start on this PC. Your antivirus may have blocked it."
    return INSTALL_SAVE if isinstance(error, OSError) else INSTALL_FAILED


def first_start(name: str, path: str, cancel: threading.Event | None = None) -> tuple[str, str]:
    """A just-installed program's version, giving its first start time and a few tries (see
    FIRST_START_TIMEOUT_S); else ("", why the last try failed). A Cancel stops between tries."""
    why = ""
    for attempt in range(FIRST_START_TRIES):
        if attempt and (cancel.wait(FIRST_START_PAUSE_S) if cancel is not None else time.sleep(FIRST_START_PAUSE_S)):
            break
        version, why = version_check(name, path, FIRST_START_TIMEOUT_S)
        if version:
            return version, ""
    return "", why


def version_folder(resolved: Resolved) -> str:
    """The folder one version of a package is kept in."""
    version = re.sub(r"[^A-Za-z0-9._-]", "_", resolved.tag or resolved.sha256[:12])[:40]
    return f"{version}-{resolved.sha256[:8]}"


def update_manifest(tools_root: Path, entries: dict[str, Any]) -> None:
    """Make entries current, remembering each tool's previous entry for one rollback."""
    manifest = read_manifest(tools_root)
    for name, entry in entries.items():
        old = manifest.get(name)
        if isinstance(old, dict) and old.get("path") != entry.get("path"):
            entry = {**entry, "previous": {key: value for key, value in old.items() if key != "previous"}}
        manifest[name] = entry
    write_manifest(tools_root, manifest)


def write_manifest(tools_root: Path, manifest: dict[str, Any]) -> None:
    """Replace manifest.json in one step."""
    tools_root.mkdir(parents=True, exist_ok=True)
    temp = tools_root / (MANIFEST + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    _move(temp, tools_root / MANIFEST)


def rollback(tools_root: Path, tool_names: tuple[str, ...]) -> bool:
    """Go back to each program's previous version; True when anything changed."""
    manifest = read_manifest(tools_root)
    changed = False
    for name in tool_names:
        entry = manifest.get(name)
        previous = entry.get("previous") if isinstance(entry, dict) else None
        if isinstance(previous, dict) and (tools_root / str(previous.get("path", ""))).is_file():
            manifest[name] = previous
            changed = True
    if changed:
        write_manifest(tools_root, manifest)
    return changed


def remove_unused(tools_root: Path) -> None:
    """Delete versions the manifest no longer points to (current or previous) and stale staging."""
    manifest = read_manifest(tools_root)
    keep: set[Path] = set()
    for entry in manifest.values():
        for item in (entry, entry.get("previous") if isinstance(entry, dict) else None):
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                parts = Path(item["path"]).parts
                if len(parts) >= 2:
                    keep.add((tools_root / parts[0] / parts[1]).resolve())
    for folder in tools_root.iterdir() if tools_root.is_dir() else ():
        if not folder.is_dir() or folder.name.startswith("."):
            continue  # .downloads and .staging are handled on their own
        for version_dir in folder.iterdir():
            if version_dir.is_dir() and version_dir.resolve() not in keep:
                shutil.rmtree(version_dir, ignore_errors=True)
    shutil.rmtree(tools_root / ".staging", ignore_errors=True)
    downloads = tools_root / ".downloads"
    for left in downloads.iterdir() if downloads.is_dir() else ():
        try:  # one given up long ago; a newer release has another name and never goes on from it
            if time.time() - left.stat().st_mtime > _KEEP_DOWNLOADS_S:
                left.unlink()
        except OSError:
            continue


def latest_tag(package: Package, opener: Opener = open_url) -> tuple[str, str]:
    """The newest release's tag and asset hash, read from the small checksum file (or release API) only."""
    resolved = resolve(package, opener)
    return resolved.tag, resolved.sha256


def update_available(package: Package, tools_root: Path, opener: Opener = open_url) -> bool:
    """True when the newest release's asset differs from the installed one."""
    _, sha256 = latest_tag(package, opener)
    entry = read_manifest(tools_root).get(next(iter(package.programs)))
    return not (isinstance(entry, dict) and entry.get("sha256") == sha256)
