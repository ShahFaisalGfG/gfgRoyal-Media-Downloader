"""A YouTube video's qualities and a playlist's videos straight from YouTube, in a second or two.

yt-dlp solves YouTube's JavaScript challenge to get links it can download, and reads a playlist through
several requests, which takes many seconds. Download options only lists the qualities and the videos:
a video's own page names its qualities and sizes, and the service a playlist's page reads its videos
from lists a hundred to a request. Anything unfamiliar or refused (a live stream, a private video, a
sign-in check) is left to yt-dlp, which downloads everything either way.

A ticked video of a playlist downloads by its place in the list, so the places must be yt-dlp's:
unavailable videos are asked for too, as yt-dlp does, and a list that can't be read whole is left to it.
"""

from __future__ import annotations

import gzip
import http.client
import json
import re
import threading
import urllib.request
import zlib
from typing import Any, Callable

from gfgmd.core import web
from gfgmd.core.analyze import Analysis, parse_info
from gfgmd.core.options import DownloadOptions
from gfgmd.core.sources import Source

LIST_URL = "https://www.youtube.com/youtubei/v1/browse?prettyPrint=false"
# The most requests one list takes (5,000 videos, YouTube's own limit); a longer one is left to yt-dlp.
LIST_MAX_PAGES = 50
_TIMEOUT = 8.0
# A video's page is about 1.5 MB.
_MAX_BYTES = 8 * 1024 * 1024
# A plain browser name: YouTube refuses some requests from Python's own.
_USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) gfgRoyal-Media-Downloader"
# The web page's client, whose number goes in a header beside its name in the request.
_CLIENT_VERSION = "2.20260114.08.00"
_CLIENT_HEADERS = {"X-YouTube-Client-Name": "1", "X-YouTube-Client-Version": _CLIENT_VERSION}
_PAGE_ANSWER = "ytInitialPlayerResponse = "
# A playlist page's "Show unavailable videos".
_WITH_UNAVAILABLE = "wgYCCAA="
# Public playlists, a channel's uploads, and albums; mixes and an account's own lists need yt-dlp.
_OPEN_LIST = re.compile(r"(?:PL|UU|OLAK5uy_)[A-Za-z0-9_-]+")
_CODEC = re.compile(r'codecs="([^",]+)')

# Gets a page, or posts a request body to one, and returns the text.
Fetch = Callable[[str, "dict[str, Any] | None"], str]


def fetch(url: str, body: dict[str, Any] | None = None) -> str:
    """GET a YouTube page, or POST a JSON body, through the app's proxy. Raises OSError or ValueError."""
    headers = {"User-Agent": _USER_AGENT, "Accept-Language": "en", "Accept-Encoding": "gzip"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers |= {"Content-Type": "application/json", **_CLIENT_HEADERS}
    with web.open_url(urllib.request.Request(url, data=data, headers=headers), _TIMEOUT) as response:
        packed = response.headers.get("Content-Encoding") == "gzip"
        reader = gzip.GzipFile(fileobj=response) if packed else response
        try:
            text = reader.read(_MAX_BYTES + 1)
        except (EOFError, zlib.error) as error:
            raise ValueError(f"YouTube's answer was cut short: {error}") from error
    if len(text) > _MAX_BYTES:
        raise ValueError("YouTube's answer is too large")
    return text.decode("utf-8", "replace")


# ── One video ─────────────────────────────────────────────────────────────

def page_video_id(source: Source) -> str:
    """The video a link is for when its page can list its qualities, else ""."""
    return source.source_id if source.site == "youtube" and source.kind in ("video", "short") else ""


def read_video(source: Source, options: DownloadOptions, get: Fetch = fetch) -> Analysis | None:
    """A YouTube video's title, length, qualities, and sizes; None when yt-dlp has to read the link instead."""
    video_id = page_video_id(source)
    if not video_id:
        return None
    try:
        info = video_info(get(f"https://www.youtube.com/watch?v={video_id}&hl=en", None), video_id)
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return parse_info(info, options) if info is not None else None


def video_info(page: str, video_id: str) -> dict[str, Any] | None:
    """The details in a video's page as yt-dlp's, for parse_info; None unless they plainly describe the video.

    Raises ValueError when what the page holds can't be read.
    """
    start = page.find(_PAGE_ANSWER + "{")
    if start < 0:
        return None
    data, _end = json.JSONDecoder().raw_decode(page, start + len(_PAGE_ANSWER))
    if _at(data, "playabilityStatus", "status") != "OK":
        return None
    video = _dict(data.get("videoDetails"))
    if video.get("videoId") != video_id or not video.get("title"):
        return None
    if any(video.get(key) for key in ("isLive", "isUpcoming", "isPostLiveDvr")):
        return None
    formats = [fmt for fmt in map(_format, _list(_at(data, "streamingData", "adaptiveFormats"))) if fmt is not None]
    if not any(isinstance(fmt.get("height"), int) for fmt in formats):
        return None
    return {
        "id": video_id, "title": str(video["title"]), "uploader": str(video.get("author") or ""),
        "extractor_key": "Youtube", "webpage_url": f"https://www.youtube.com/watch?v={video_id}",
        "duration": _number(video.get("lengthSeconds")),
        "thumbnails": _list(_at(video, "thumbnail", "thumbnails")), "formats": formats,
    }


def _format(data: Any) -> dict[str, Any] | None:
    """One of the page's formats as yt-dlp names its parts; None when it is neither video nor audio."""
    kind = str(_dict(data).get("mimeType") or "")
    codec = _CODEC.search(kind)
    video = kind.startswith("video/")
    if codec is None or not (video or kind.startswith("audio/")):
        return None
    seconds = _number(data.get("approxDurationMs")) / 1000
    return {
        "vcodec": codec.group(1) if video else "none", "acodec": "none" if video else codec.group(1),
        "width": data.get("width"), "height": data.get("height"),
        "filesize": int(_number(data.get("contentLength"))) or None,
        "filesize_approx": _number(data.get("bitrate")) * seconds / 8,
    }


# ── A playlist ────────────────────────────────────────────────────────────

def open_list_id(source: Source) -> str:
    """The playlist a link is for when its videos can be read outright, else ""."""
    is_open = source.site == "youtube" and source.kind == "playlist" and _OPEN_LIST.fullmatch(source.source_id)
    return source.source_id if is_open else ""


def read_list(source: Source, options: DownloadOptions, post: Fetch = fetch,
              stop: threading.Event | None = None) -> Analysis | None:
    """A YouTube playlist's videos, page by page; None when yt-dlp has to read the link instead (any page
    that can't be read hands it the whole list, so no video is missing or misplaced)."""
    list_id = open_list_id(source)
    if not list_id:
        return None
    try:
        first = _ask(post, {"browseId": f"VL{list_id}", "params": _WITH_UNAVAILABLE})
        page = first_page(first)
        entries: list[dict[str, Any]] = []
        for _ in range(LIST_MAX_PAGES):
            if page is None or (stop is not None and stop.is_set()):
                return None
            entries += page[0]
            if not page[1]:
                return parse_info(list_info(first, list_id, entries), options) if entries else None
            page = next_page(_ask(post, {"continuation": page[1]}))
    except (OSError, ValueError, http.client.HTTPException):
        pass
    return None


def _ask(post: Fetch, request: dict[str, Any]) -> Any:
    client = {"clientName": "WEB", "clientVersion": _CLIENT_VERSION, "hl": "en"}
    return json.loads(post(LIST_URL, {"context": {"client": client}, **request}))


# One page of a list: its videos as yt-dlp's entries, and what asks for the next page ("" for the last).
Page = tuple[list[dict[str, Any]], str]


def first_page(data: Any) -> Page | None:
    """The first page's videos; None when the answer isn't a playlist this can read."""
    tab = _first(_at(data, "contents", "twoColumnBrowseResultsRenderer", "tabs"))
    # The section after the list's own recommends other videos.
    for section in _list(_at(tab, "tabRenderer", "content", "sectionListRenderer", "contents")):
        items = _at(section, "itemSectionRenderer", "contents")
        if isinstance(items, list):
            return _page(items)
    return None


def next_page(data: Any) -> Page | None:
    """A later page's videos; None when it isn't one."""
    action = _first(_dict(data).get("onResponseReceivedActions"))
    items = _at(action, "appendContinuationItemsAction", "continuationItems")
    return _page(items) if isinstance(items, list) else None


def list_info(first: Any, list_id: str, entries: list[dict[str, Any]]) -> dict[str, Any]:
    """The whole list as yt-dlp's details, for parse_info; `first` is the first page's answer."""
    rows = _at(first, "header", "pageHeaderRenderer", "content", "pageHeaderViewModel", "metadata",
               "contentMetadataViewModel", "metadataRows")
    owner = _at(_first(_dict(_first(rows)).get("metadataParts")), "avatarStack", "avatarStackViewModel", "text", "content")
    return {
        "_type": "playlist", "id": list_id,
        "title": _at(first, "metadata", "playlistMetadataRenderer", "title"),
        "uploader": str(owner or "").removeprefix("by "), "extractor_key": "YoutubeTab",
        "webpage_url": f"https://www.youtube.com/playlist?list={list_id}",
        "thumbnails": _list(_at(first, "microformat", "microformatDataRenderer", "thumbnail", "thumbnails")),
        "entries": entries,
    }


def _page(items: list[Any]) -> Page | None:
    entries, following = [], ""
    for item in items:
        token = _at(item, "continuationItemViewModel", "continuationCommand", "innertubeCommand",
                    "continuationCommand", "token")
        if token:
            following = str(token)
            continue
        entry = _entry(_dict(_dict(item).get("lockupViewModel")))
        if entry is None:
            return None  # another kind of item: its place might be one yt-dlp doesn't count
        entries.append(entry)
    return entries, following


def _entry(lockup: dict[str, Any]) -> dict[str, Any] | None:
    """One listed video as yt-dlp's entry; None when it isn't a video."""
    video_id = lockup.get("contentId")
    if not video_id or lockup.get("contentType") != "LOCKUP_CONTENT_TYPE_VIDEO":
        return None
    overlays = _list(_at(lockup, "contentImage", "thumbnailViewModel", "overlays"))
    badges = [badge for overlay in overlays for badge in _list(_at(overlay, "thumbnailBottomOverlayViewModel", "badges"))]
    lengths = (_seconds(_at(badge, "thumbnailBadgeViewModel", "text")) for badge in badges)
    return {
        "id": str(video_id), "title": _at(lockup, "metadata", "lockupMetadataViewModel", "title", "content"),
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "duration": next((length for length in lengths if length is not None), None),
        "thumbnails": [{"url": f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg", "width": 320, "height": 180}],
    }


def _seconds(text: Any) -> int | None:
    """"1:27:41" in seconds; None for anything else ("LIVE")."""
    parts = str(text or "").split(":")
    if len(parts) not in (2, 3) or not all(part.isdecimal() for part in parts):
        return None
    total = 0
    for part in parts:
        total = total * 60 + int(part)
    return total


# ── Reading YouTube's nested answers ──────────────────────────────────────

def _at(value: Any, *path: str) -> Any:
    for key in path:
        value = _dict(value).get(key)
    return value


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
