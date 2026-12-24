"""The lists of streams a video site serves beside its videos, read as yt-dlp's formats.

Sites whose posts yt-dlp can't read without an account (Reddit, Vimeo) still serve these to everyone.
"""

from __future__ import annotations

import re
from html import unescape
from typing import Any
from urllib.parse import urljoin

_REPRESENTATION = re.compile(r"<Representation\b([^>]*)>(.*?)</Representation>", re.DOTALL)
_ATTRIBUTE = re.compile(r'([\w:]+)="([^"]*)"')
_BASE_URL = re.compile(r"<BaseURL[^>]*>([^<]+)</BaseURL>")
_LENGTH = re.compile(r'mediaPresentationDuration="PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?"')
# NAME="value, with commas" or NAME=value
_TAG_VALUE = re.compile(r'([A-Z0-9-]+)=(?:"([^"]*)"|([^,]*))')


def mpd_seconds(mpd: str) -> float:
    """The length a DASH list gives its video, in seconds; 0 when it doesn't say."""
    found = _LENGTH.search(mpd)
    if found is None:
        return 0.0
    hours, minutes, seconds = (_number(part) for part in found.groups())
    return hours * 3600 + minutes * 60 + seconds


def mpd_formats(mpd: str, address: str) -> list[dict[str, Any]]:
    """The streams of a DASH list read from `address`, each a file of its own: video without sound, and sound."""
    seconds = mpd_seconds(mpd)
    formats = []
    for attributes, body in _REPRESENTATION.findall(mpd):
        has = dict(_ATTRIBUTE.findall(attributes))
        file = _BASE_URL.search(body)
        url = _join(address, unescape(file.group(1).strip())) if file else ""
        if not url:
            continue
        height, codec = int(_number(has.get("height"))), has.get("codecs", "")
        fmt: dict[str, Any] = {"format_id": has.get("id") or url.rsplit("/", 1)[-1], "url": url, "protocol": "https"}
        if height:
            fmt |= {"ext": "mp4", "vcodec": codec or "avc1", "acodec": "none", "height": height,
                    "width": int(_number(has.get("width"))) or None, "fps": _number(has.get("frameRate")) or None}
        else:
            fmt |= {"ext": "m4a", "vcodec": "none", "acodec": codec or "mp4a"}
        formats.append(fmt | _rate(_number(has.get("bandwidth")), seconds))
    return formats


def hls_formats(master: str, address: str, seconds: float) -> list[dict[str, Any]]:
    """The streams of an HLS master list read from `address`; `seconds` is the video's length, for their sizes."""
    lines = [line.strip() for line in master.splitlines() if line.strip()]
    sound = [has for has in (_tag_values(line) for line in lines if line.startswith("#EXT-X-MEDIA:"))
             if has.get("TYPE") == "AUDIO" and has.get("URI")]
    formats: list[dict[str, Any]] = []
    for track in sound:
        if url := _join(address, track["URI"]):
            formats.append({"format_id": f"hls-{track.get('GROUP-ID', '')}", "url": url, "protocol": "m3u8_native",
                            "ext": "mp4", "vcodec": "none", "acodec": "mp4a", "language": track.get("LANGUAGE")})
    apart = {track.get("GROUP-ID") for track in sound}
    for line, following in zip(lines, lines[1:]):
        if not line.startswith("#EXT-X-STREAM-INF:") or following.startswith("#"):
            continue
        has = _tag_values(line)
        width, _, height = has.get("RESOLUTION", "").partition("x")
        url = _join(address, following)
        if not (width.isdigit() and height.isdigit() and url):
            continue
        rate = _number(has.get("AVERAGE-BANDWIDTH") or has.get("BANDWIDTH"))
        codecs = [codec.strip() for codec in has.get("CODECS", "").split(",") if codec.strip()]
        picture = next((codec for codec in codecs if not codec.startswith(("mp4a", "opus"))), "avc1")
        mixed = next((codec for codec in codecs if codec.startswith("mp4a")), "mp4a")
        formats.append({"format_id": f"hls-{height}p-{int(rate / 1000)}", "url": url, "protocol": "m3u8_native",
                        "ext": "mp4", "vcodec": picture,
                        # Sound listed on its own is left out of the picture's stream.
                        "acodec": "none" if has.get("AUDIO") in apart else mixed,
                        "width": int(width), "height": int(height),
                        "fps": _number(has.get("FRAME-RATE")) or None, **_rate(rate, seconds)})
    return formats


def _rate(bits: float, seconds: float) -> dict[str, float]:
    """A stream's bitrate, and the size it makes of the video's length."""
    if bits <= 0:
        return {}
    return {"tbr": bits / 1000, **({"filesize_approx": bits * seconds / 8} if seconds > 0 else {})}


def _tag_values(line: str) -> dict[str, str]:
    return {name: quoted or plain for name, quoted, plain in _TAG_VALUE.findall(line.partition(":")[2])}


def _join(address: str, link: str) -> str:
    """`link` as a page at `address` means it; "" when that isn't an HTTPS address."""
    try:
        url = urljoin(address, link)
    except ValueError:
        return ""
    return url if url.startswith("https://") else ""


def _number(value: str | None) -> float:
    try:
        return float(value or 0)
    except ValueError:
        return 0.0
