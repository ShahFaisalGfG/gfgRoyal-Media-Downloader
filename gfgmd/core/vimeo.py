"""A public Vimeo video without an account.

yt-dlp reads vimeo.com only when signed in, but the page of the player Vimeo makes for other sites describes
the video to everyone its owner lets see it there.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

_VIDEO = re.compile(r"^/(?:video/|channels/[\w-]+/|groups/[\w-]+/videos/)?(\d+)(?:/(\w+))?/?$")
_CONFIG = re.compile(r"playerConfig\s*=\s*(?=\{)")


def player_url(url: str) -> str:
    """The player's page for the video a link shows; "" when the link isn't one video."""
    parts = urlsplit(url)
    found = _VIDEO.match(parts.path)
    if found is None:
        return ""
    # An unlisted video's link carries a key: vimeo.com/<video>/<key>, or ?h=<key> on the player's own.
    key = found.group(2) or parse_qs(parts.query).get("h", [""])[0]
    return f"https://player.vimeo.com/video/{found.group(1)}" + (f"?h={key}" if key else "")


def player_config(page: str) -> dict[str, Any] | None:
    """The description of its video a player's page carries; None when it shows none."""
    found = _CONFIG.search(page)
    if found is None:
        return None
    try:
        config, _end = json.JSONDecoder().raw_decode(page, found.end())
    except ValueError:
        return None
    return config if isinstance(config, dict) else None


def is_protected(config: dict[str, Any]) -> bool:
    """True when the video is copy-protected."""
    return bool(_dict(config.get("request")).get("drm"))


def duration(config: dict[str, Any]) -> float:
    """The video's length in seconds (0 when the description doesn't say)."""
    seconds = _dict(config.get("video")).get("duration")
    return float(seconds) if isinstance(seconds, (int, float)) else 0.0


def plain_files(config: dict[str, Any]) -> list[dict[str, Any]]:
    """The video's plain files, with picture and sound together, where Vimeo offers them."""
    files = _dict(_dict(config.get("request")).get("files")).get("progressive")
    return [{"format_id": f"http-{file.get('quality') or file['height']}", "url": file["url"], "protocol": "https",
             "ext": "mp4", "vcodec": "avc1", "acodec": "mp4a", "width": file.get("width"), "height": file["height"],
             "fps": file.get("fps")}
            for file in (files if isinstance(files, list) else [])
            if isinstance(file, dict) and str(file.get("url") or "").startswith("https://")
            and isinstance(file.get("height"), int)]


def choose_formats(files: list[dict[str, Any]], pieces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Which streams to offer: the plain files when they cover every quality the pieces have, as they start
    at once and their size is known; else the pieces alone, since a download would take their separate
    picture before a file of a higher quality."""
    heights = {file["height"] for file in files}
    covered = all(piece.get("height") is None or piece["height"] in heights for piece in pieces)
    return files if files and covered else pieces or files


def streams_url(config: dict[str, Any]) -> str:
    """Where the player's description says the video's HLS list is; "" when it has none."""
    hls = _dict(_dict(_dict(config.get("request")).get("files")).get("hls"))
    servers = _dict(hls.get("cdns"))
    server = _dict(servers.get(str(hls.get("default_cdn"))) or next(iter(servers.values()), None))
    return str(server.get("avc_url") or server.get("url") or "")


def video_details(config: dict[str, Any], formats: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The video's details as yt-dlp's, with `formats`; None when the description names no video."""
    video = _dict(config.get("video"))
    if not video.get("id") or not formats:
        return None
    subtitles: dict[str, list[dict[str, str]]] = {}
    tracks = _dict(config.get("request")).get("text_tracks")
    for track in tracks if isinstance(tracks, list) else []:
        if isinstance(track, dict) and track.get("lang") and str(track.get("url") or "").startswith("https://"):
            subtitles.setdefault(str(track["lang"]), []).append({"url": str(track["url"]), "ext": "vtt"})
    video_id = str(video["id"])
    return {
        "id": video_id, "title": str(video.get("title") or f"Vimeo {video_id}"),
        "uploader": str(_dict(video.get("owner")).get("name") or ""), "extractor": "vimeo", "extractor_key": "Vimeo",
        "webpage_url": str(video.get("share_url") or f"https://vimeo.com/{video_id}"),
        "duration": duration(config), "thumbnail": str(video.get("thumbnail_url") or ""),
        "formats": formats, "subtitles": subtitles,
    }


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
