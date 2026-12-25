# context.py - the services every controller shares: the library database, the sign-in vault,
# and where tools, caches, and downloads live. Built once at startup and passed to controllers.

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from gfgmd.core.auth import SignInVault
from gfgmd.core.command import Auth
from gfgmd.core.details import DetailsStore
from gfgmd.core.sites import Site, resolve_site, site_by_key
from gfgmd.core.store import Store
from gfgmd.core.tools import ToolSet, find_tools, resolve_tools
from gfgmd.services.browser_profiles import BrowserProfiles
from gfgmd.utils.paths import (cache_dir, default_audio_root, default_download_root, default_photo_root, local_dir,
                               local_subdir, tools_dir)
from gfgmd.utils.settings import load_settings

# Sign-in methods whose cookies live in the vault (the others read a browser on each run).
VAULT_METHODS = ("file", "browser", "extension", "app")


class AppContext:
    """Shared services; cheap to query from any thread."""

    def __init__(self, local: Path | None = None) -> None:
        base = local or Path(local_dir())
        self.store = Store(base / "library.db")
        self.vault = SignInVault(local_subdir("signins") if local is None else base / "signins")
        # What links were read with, for their downloads to start from.
        self.details = DetailsStore()
        self.tools_root = tools_dir() if local is None else base / "tools"
        self.cache_dir = cache_dir() if local is None else base / "cache"
        self.run_root = local_subdir("run") if local is None else base / "run"
        self.jobs_root = local_subdir("jobs") if local is None else base / "jobs"
        self.signin_profiles = local_subdir("browser-profiles") if local is None else base / "browser-profiles"
        self.web_profiles = BrowserProfiles(base)
        self.blockers_root = base / "blockers"
        self.site_icons_dir = base / "site-icons"
        self.thumbnails_dir = local_subdir("thumbnails") if local is None else base / "thumbnails"

    def close(self) -> None:
        """Close the database."""
        self.store.close()

    @staticmethod
    def settings() -> dict[str, Any]:
        """The current preferences."""
        return load_settings()

    def download_root(self, kind: str = "video") -> Path:
        """Where downloads of this kind go: the preference, else Videos (Music for audio, Pictures for photos)."""
        prefs = self.settings().get("downloads", {})
        if kind == "audio":
            folder = str(prefs.get("audio_folder", "") or "")
            return Path(folder) if folder else default_audio_root()
        if kind == "photo":
            folder = str(prefs.get("photo_folder", "") or "")
            return Path(folder) if folder else default_photo_root()
        folder = str(prefs.get("folder", "") or "")
        return Path(folder) if folder else default_download_root()

    def tools(self) -> ToolSet:
        """The programs to run, from the chosen source; raises ToolsMissing."""
        source, custom = self._tool_source()
        return resolve_tools(source, self.tools_root, custom)

    def tool_paths(self) -> dict[str, str]:
        """Every program found with the current settings, by name; missing ones are left out."""
        source, custom = self._tool_source()
        return find_tools(source, self.tools_root, custom)

    def _tool_source(self) -> tuple[str, dict[str, str]]:
        prefs = self.settings().get("tools", {})
        custom = {"yt-dlp": prefs.get("ytdlp_path", ""), "ffmpeg": prefs.get("ffmpeg_path", ""),
                  "ffprobe": _beside(prefs.get("ffmpeg_path", ""), "ffprobe"), "deno": prefs.get("deno_path", ""),
                  "gallery-dl": prefs.get("gallery_dl_path", ""), "spotdl": prefs.get("spotdl_path", "")}
        return str(prefs.get("source", "managed")), custom

    def roots_of(self, records: Sequence[dict[str, Any]]) -> list[Path | None]:
        """The download folder each library file was saved under, in order.

        That is the folder the record names, else its download's, else today's video or audio folder
        when the file is in it; None for a file elsewhere.
        """
        today = [self.download_root("video"), self.download_root("audio")]
        roots: list[Path | None] = []
        for record in records:
            path = Path(record["filepath"])
            job = self.store.job(record["job_id"]) if record.get("job_id") else None
            named = [str(record.get("output_root") or ""), str(job["output_root"]) if job is not None else ""]
            candidates = [Path(root) for root in named if root] + today
            roots.append(next((root for root in candidates if path.is_relative_to(root)), None))
        return roots

    def job_dir(self, job_id: int) -> Path:
        """A job's scratch folder (its yt-dlp journal and link list)."""
        return self.jobs_root / str(job_id)

    def account_for(self, site_key: str, account_id: int | None = None) -> dict[str, Any] | None:
        """The sign-in record a job uses: the one it names, else the one for its site."""
        if account_id:
            account = self.store.account(account_id)
            if account is not None:
                return account
        return self.store.account_for_site(site_key)

    @staticmethod
    def site(site_key: str) -> Site:
        """The profile for a site key (generic for unknown sites)."""
        return site_by_key(site_key) or resolve_site(site_key)

    def browser_auth(self, account: dict[str, Any] | None) -> Auth | None:
        """--cookies-from-browser for accounts that read a browser on each run."""
        if account and account.get("method") == "firefox" and account.get("browser"):
            return Auth(browser=str(account["browser"]))
        return None


def _beside(path: str, program: str) -> str:
    """ffprobe sits beside a chosen ffmpeg."""
    if not path:
        return ""
    return os.path.join(os.path.dirname(path), program + os.path.splitext(path)[1])
