"""Read a video yt-dlp can't read without an account from what its site serves to everyone: a Vimeo video
from the player Vimeo makes for other sites, and a video on Reddit's own server (v.redd.it) from its list
of streams.

The app says who it is and sends no cookies. A Reddit post, which Reddit shows only to browsers and to
accounts, is left to yt-dlp and the site's sign-in, and so is anything else a site refuses.
"""

from __future__ import annotations

import http.client
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Protocol
from urllib.parse import urlsplit

from gfgmd.core import vimeo, web
from gfgmd.core.analyze import AnalyzeError
from gfgmd.core.errors import CATEGORIES, Failure
from gfgmd.core.sources import Source
from gfgmd.core.stream_lists import hls_formats, mpd_formats, mpd_seconds

_TIMEOUT = 10.0
_MAX_BYTES = 8 * 1024 * 1024
_REDDIT_VIDEO = re.compile(r"^/(\w+)/?$")


class Pages(Protocol):
    """The requests a read makes; tests pass a stand-in."""

    def text(self, url: str) -> str | None:
        """A page's text; None when the site has none, or refuses it. Raises OSError when it can't be reached."""
        ...

    def size(self, url: str) -> int:
        """A file's size in bytes; 0 when its server doesn't say."""
        ...


class WebPages:
    """Pages over HTTPS, through the app's proxy."""

    def text(self, url: str) -> str | None:
        try:
            with web.open_url(self._request(url), _TIMEOUT) as response:
                body = response.read(_MAX_BYTES + 1)
        except urllib.error.HTTPError:
            return None
        except http.client.HTTPException as error:
            raise OSError(f"{url} was cut short: {error}") from error
        return body.decode("utf-8", "replace") if len(body) <= _MAX_BYTES else None

    def size(self, url: str) -> int:
        try:
            with web.open_url(self._request(url, "HEAD"), _TIMEOUT) as response:
                return int(response.headers.get("Content-Length") or 0)
        except (OSError, ValueError, http.client.HTTPException):
            return 0  # the video downloads without it

    @staticmethod
    def _request(url: str, method: str = "GET") -> urllib.request.Request:
        return urllib.request.Request(url, headers={"User-Agent": web.USER_AGENT, "Accept-Language": "en"}, method=method)


def read_public(source: Source, url: str, pages: Pages) -> dict[str, Any] | None:
    """The video's details as yt-dlp's; None when yt-dlp has to read the link. Raises AnalyzeError when
    nothing can download it (a copy-protected video)."""
    try:
        if source.site == "vimeo":
            return _read_vimeo(url, pages)
        return _read_reddit_video(url, pages) if source.site == "reddit" else None
    except OSError:
        return None


def _read_reddit_video(url: str, pages: Pages) -> dict[str, Any] | None:
    parts = urlsplit(url)
    found = _REDDIT_VIDEO.match(parts.path) if (parts.hostname or "").lower() == "v.redd.it" else None
    if found is None:
        return None
    video = found.group(1)
    address = f"https://v.redd.it/{video}/DASHPlaylist.mpd"
    listed = pages.text(address)
    formats = _sized(mpd_formats(listed, address), pages) if listed else []
    if not formats:
        return None
    return {"id": video, "title": f"Reddit {video}", "extractor": "reddit", "extractor_key": "Reddit",
            "webpage_url": f"https://v.redd.it/{video}", "duration": mpd_seconds(listed or ""), "formats": formats}


def _read_vimeo(url: str, pages: Pages) -> dict[str, Any] | None:
    address = vimeo.player_url(url)
    page = pages.text(address) if address else None
    config = vimeo.player_config(page) if page else None
    if config is None:
        return None
    if vimeo.is_protected(config):
        raise AnalyzeError(Failure(CATEGORIES["drm"], f"{address} is copy-protected"))
    streams = vimeo.streams_url(config)
    listed = pages.text(streams) if urlsplit(streams).scheme == "https" else None
    pieces = hls_formats(listed, streams, vimeo.duration(config)) if listed else []
    return vimeo.video_details(config, vimeo.choose_formats(_sized(vimeo.plain_files(config), pages), pieces))


def _sized(formats: list[dict[str, Any]], pages: Pages) -> list[dict[str, Any]]:
    """The plain files with their exact sizes, which their server knows."""
    if not formats:
        return []
    with ThreadPoolExecutor(min(8, len(formats))) as pool:
        sizes = list(pool.map(lambda fmt: pages.size(fmt["url"]), formats))
    return [{**fmt, "filesize": size} if size else fmt for fmt, size in zip(formats, sizes)]
