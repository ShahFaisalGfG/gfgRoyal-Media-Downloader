"""Write the winget manifests for a published release, for its first submission to winget-pkgs.

The first version of a package goes to microsoft/winget-pkgs as a new package; after that, the
"Publish to WinGet" workflow updates it on each release (wingetcreate update). This script writes
the three manifests (version, installer, defaultLocale) for a release that is already on GitHub. The
installers' SHA-256 come from the release's update.json, which the release workflow wrote and
signed, so they are the published files' own.

    python scripts/make_winget_manifests.py            the version in pyproject.toml
    python scripts/make_winget_manifests.py 1.0.1

The manifests go to build/winget/<version>/. Submit them once with wingetcreate (a classic token
with public_repo, the same one as the WINGET_PAT secret):

    wingetcreate submit --prtitle "New package: gfgRoyal.MediaDownloader version 1.0.1" --token TOKEN build/winget/1.0.1
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import urllib.request
from datetime import date

from read_meta import app_meta

_ROOT = pathlib.Path(__file__).parent.parent
_SCHEMA = "1.12.0"
_HEADER = "# yaml-language-server: $schema=https://aka.ms/winget-manifest.{kind}.{schema}.schema.json\n\n"
_TAGS = ["audio-downloader", "media-downloader", "music-downloader", "open-source", "playlist-downloader",
         "spotify", "video-downloader", "youtube-downloader", "yt-dlp"]
_SHORT = "Download videos, music, playlists, channels, and live streams from YouTube and other sites"


def repo_url() -> str:
    """The GitHub repository the releases are on (UpdateInfo.REPO_URL in gfgmd/config/defaults.py)."""
    text = (_ROOT / "gfgmd" / "config" / "defaults.py").read_text(encoding="utf-8")
    found = re.search(r'REPO_URL = "(https://github\.com/[^"]+)"', text)
    if found is None:
        raise SystemExit("gfgmd/config/defaults.py names no REPO_URL")
    return found.group(1)


def installer_hashes(base_url: str, tag: str) -> dict[str, str]:
    """Each released file's SHA-256, from the release's update.json."""
    url = f"{base_url}/releases/download/{tag}/update.json"
    request = urllib.request.Request(url, headers={"User-Agent": "make_winget_manifests"})
    with urllib.request.urlopen(request, timeout=60) as response:
        manifest = json.load(response)
    return {item["name"]: item["sha256"].upper()
            for package in manifest["packages"] for item in package["files"]}


def manifests(version: str, hashes: dict[str, str]) -> dict[str, str]:
    """{file name: YAML text} for the three manifests."""
    meta = app_meta()
    package, base, name = meta["WingetId"], repo_url(), meta["FileName"]
    tag = f"v{version}"
    installers = ""
    for scope, kind in (("user", "user"), ("machine", "system")):
        file = f"{name}_{version}_{kind}_installer.exe"
        if file not in hashes:
            raise SystemExit(f"{file} isn't listed in the release's update.json")
        installers += (f"- Architecture: x64\n  Scope: {scope}\n"
                       f"  InstallerUrl: {base}/releases/download/{tag}/{file}\n  InstallerSha256: {hashes[file]}\n")
    tags = "".join(f"- {tag_name}\n" for tag_name in _TAGS)
    return {
        f"{package}.yaml": _HEADER.format(kind="version", schema=_SCHEMA)
        + f"PackageIdentifier: {package}\nPackageVersion: {version}\nDefaultLocale: en-US\n"
          f"ManifestType: version\nManifestVersion: {_SCHEMA}\n",
        f"{package}.installer.yaml": _HEADER.format(kind="installer", schema=_SCHEMA)
        + f"PackageIdentifier: {package}\nPackageVersion: {version}\nInstallerType: inno\nInstallers:\n{installers}"
          f"ManifestType: installer\nManifestVersion: {_SCHEMA}\nReleaseDate: {date.today().isoformat()}\n",
        f"{package}.locale.en-US.yaml": _HEADER.format(kind="defaultLocale", schema=_SCHEMA)
        + f"PackageIdentifier: {package}\nPackageVersion: {version}\nPackageLocale: en-US\n"
          f"Publisher: {meta['Publisher']}\nPublisherUrl: {base.rsplit('/', 1)[0]}\n"
          f"PublisherSupportUrl: {base}/issues\nPackageName: {meta['AppName']}\nPackageUrl: {base}\n"
          f"License: MIT\nLicenseUrl: {base}/blob/main/LICENSE\nShortDescription: {_SHORT}\n"
          f"Tags:\n{tags}ReleaseNotesUrl: {base}/releases/tag/{tag}\n"
          f"Documentations:\n- DocumentLabel: Readme\n  DocumentUrl: {base}#readme\n"
          f"ManifestType: defaultLocale\nManifestVersion: {_SCHEMA}\n",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", nargs="?", help="the released version (default: pyproject.toml's)")
    args = parser.parse_args()
    meta = app_meta()
    version = args.version or meta["Version"]
    files = manifests(version, installer_hashes(repo_url(), f"v{version}"))
    folder = _ROOT / "build" / "winget" / version
    folder.mkdir(parents=True, exist_ok=True)
    for file_name, text in files.items():
        (folder / file_name).write_bytes(text.encode("utf-8"))
        print(folder / file_name)


if __name__ == "__main__":
    main()
