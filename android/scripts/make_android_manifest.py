"""Write update-android.json, the release description the Android app's updater reads.

Usage (from the repository root, after the APKs are built and renamed):
  python android/scripts/make_android_manifest.py --version 1.0.0 --repo OWNER/REPO \\
      --out build/android/update-android.json build/android/*.apk

Each APK becomes one package of kind "apk" whose edition is its processor type, read from the name
the release workflow gives it ("gfgRoyal-Media-Downloader-Android_1.0.0_arm64-v8a.apk"), or
"universal". Sizes and SHA-256 hashes are computed from the files. The file is then signed with
scripts/sign_update.py, as the desktop's update.json is; the app (engine/AppUpdates.kt) trusts it only
with that signature, and only for the tag "android-v<version>".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys

SCHEMA = 1
APP = "gfgRoyal Media Downloader for Android"
TAG_PREFIX = "android-v"
EDITIONS = ("arm64-v8a", "armeabi-v7a", "x86_64", "x86", "universal")
_VERSION = re.compile(r"(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})\.(0|[1-9]\d{0,4})")
_FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")
_CHUNK = 1024 * 1024


def file_entry(path: str) -> dict:
    """{name, size, sha256} of one APK."""
    name = os.path.basename(path)
    if not _FILE_NAME.fullmatch(name) or ".." in name:
        raise ValueError(f"{name!r} is not a safe release file name")
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(_CHUNK):
            digest.update(block)
    return {"name": name, "size": os.path.getsize(path), "sha256": digest.hexdigest()}


def edition_of(name: str) -> str:
    """The processor type an APK's name ends in ("_arm64-v8a.apk"), or "universal"."""
    stem = name[:-len(".apk")] if name.endswith(".apk") else name
    for edition in EDITIONS:
        if stem.endswith(f"_{edition}"):
            return edition
    raise ValueError(f"{name!r} doesn't end in a processor type ({', '.join(EDITIONS)})")


def manifest(version: str, repo: str, apks: list[str]) -> dict:
    """The update description for these APKs, one package per processor type."""
    if not _VERSION.fullmatch(version):
        raise ValueError(f"{version!r} is not a version such as 1.2.3")
    packages = [{"kind": "apk", "edition": edition_of(os.path.basename(path)), "files": [file_entry(path)]} for path in apks]
    editions = [package["edition"] for package in packages]
    if len(set(editions)) != len(editions):
        raise ValueError("two APKs are for the same processor type")
    if "universal" not in editions:
        raise ValueError("the universal APK is missing: phones of other processor types need it")
    tag = f"{TAG_PREFIX}{version}"
    return {"schema": SCHEMA, "app": APP, "version": version, "tag": tag,
            "notes_url": f"https://github.com/{repo}/releases/tag/{tag}", "packages": packages}


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--version", required=True)
    parser.add_argument("--repo", required=True, help="OWNER/REPO")
    parser.add_argument("--out", required=True)
    parser.add_argument("apks", nargs="+")
    args = parser.parse_args(argv)
    try:
        data = manifest(args.version, args.repo, args.apks)
    except (OSError, ValueError) as error:
        print(f"make_android_manifest: {error}", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    # LF line endings on every system; the signature covers these exact bytes.
    with open(args.out, "wb") as fh:
        fh.write((json.dumps(data, indent=2) + "\n").encode("utf-8"))
    print(f"wrote {args.out}: {len(data['packages'])} APKs for {data['tag']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
