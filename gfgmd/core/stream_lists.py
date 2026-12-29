"""The lists of streams a video site serves beside its videos, read as yt-dlp's formats.

Sites whose posts yt-dlp can't read without an account (Reddit, Vimeo) still serve these to everyone, and
the players of other sites ask for them on the Browser page (see page_media).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import urljoin
from xml.etree import ElementTree

_LENGTH = re.compile(r'mediaPresentationDuration="PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?"')
# $Number$, $Number%05d$, $Time$, $RepresentationID$, $Bandwidth$, and $$ in a DASH address.
_PLACEHOLDER = re.compile(r"\$(?:(RepresentationID|Number|Time|Bandwidth)(?:%0(\d+)d)?)?\$")
# A list that asks for more pieces than this (a day in two-second pieces) is refused rather than built.
_MAX_PIECES = 50_000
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
    """The streams of a DASH list read from `address`: video without sound, and sound. Each is a file of
    its own, or comes in pieces that the list names or numbers."""
    if "<!DOCTYPE" in mpd:
        return []  # no player's list has one, and its entities could grow without end
    try:
        root = ElementTree.fromstring(mpd)
    except ElementTree.ParseError:
        return []
    seconds = mpd_seconds(mpd)
    formats: dict[str, dict[str, Any]] = {}
    for period in _named(root, "Period"):
        for group in _named(period, "AdaptationSet"):
            for stream in _named(group, "Representation"):
                fmt = _mpd_stream([root, period, group, stream], address, seconds)
                if fmt is None:
                    continue
                known = formats.setdefault(fmt["format_id"], fmt)
                if known is not fmt and "fragments" in known and "fragments" in fmt:
                    known["fragments"] += fmt["fragments"]  # the same stream goes on in the next period
    return list(formats.values())


def _mpd_stream(path: list[ElementTree.Element], address: str, seconds: float) -> dict[str, Any] | None:
    """One stream of a DASH list, given with the elements around it; None when it holds no video or sound,
    or can't be downloaded."""
    group, stream = path[-2:]
    has = {**group.attrib, **stream.attrib}
    if has.get("contentType", has.get("mimeType", "")).startswith(("text", "image", "application")):
        return None
    base = address
    for element in path:
        if (named := next(_named(element, "BaseURL"), None)) is not None:
            base = _link(base, (named.text or "").strip())
    height, codec, rate = int(_number(has.get("height"))), has.get("codecs", ""), _number(has.get("bandwidth"))
    fmt: dict[str, Any] = {"format_id": has.get("id") or base.rsplit("/", 1)[-1]}
    if pieces := _mpd_pieces(path, address, base, seconds, {"RepresentationID": has.get("id", ""),
                                                            "Bandwidth": has.get("bandwidth", "")}):
        fmt |= {"url": address, "protocol": "http_dash_segments", "fragments": pieces}
    elif next(_named(stream, "BaseURL"), None) is not None and (url := _join(address, base)):
        fmt |= {"url": url, "protocol": "https"}
    else:
        return None
    if height:
        fmt |= {"ext": "mp4", "vcodec": codec or "avc1", "acodec": "none", "height": height,
                "width": int(_number(has.get("width"))) or None, "fps": _number(has.get("frameRate")) or None}
    else:
        fmt |= {"ext": "m4a", "vcodec": "none", "acodec": codec or "mp4a"}
        if has.get("lang"):
            fmt["language"] = has["lang"]
    return fmt | _rate(rate, seconds)


def _mpd_pieces(path: list[ElementTree.Element], address: str, base: str, seconds: float,
                values: dict[str, str]) -> list[dict[str, str]]:
    """The addresses of a stream's pieces in order, its opening one first; [] when it doesn't come in pieces."""
    for name in ("SegmentTemplate", "SegmentList"):
        # The attributes of the outer elements apply until an inner one changes them.
        found = [segments for element in path for segments in _named(element, name)]
        if found:
            break
    else:
        return []
    has = {key: value for segments in found for key, value in segments.attrib.items()}
    if name == "SegmentList":
        opening = next((item.get("sourceURL", "") for segments in reversed(found)
                        for item in _named(segments, "Initialization")), "")
        links = [opening, *(item.get("media", "") for item in _named(found[-1], "SegmentURL"))]
    else:
        media = has.get("media", "")
        links = [_filled(has.get("initialization", ""), values)]
        for number, moment in _mpd_numbers(found, has, seconds) if media else ():
            links.append(_filled(media, {**values, "Number": str(number), "Time": str(moment)}))
            if len(links) > _MAX_PIECES:
                return []
    urls = [_join(address, _link(base, link)) for link in links if link]
    return [{"url": url} for url in urls] if len(urls) > 1 and all(urls) else []


def _mpd_numbers(found: list[ElementTree.Element], has: dict[str, str], seconds: float) -> Iterator[tuple[int, int]]:
    """Each numbered piece's number and start time, from the list's timeline or its pieces' one length."""
    scale, first = int(_number(has.get("timescale"))) or 1, int(_number(has.get("startNumber", "1")))
    end = math.ceil(seconds * scale)
    timeline = next((line for segments in reversed(found) for line in _named(segments, "SegmentTimeline")), None)
    if timeline is None:
        length = int(_number(has.get("duration")))
        for index in range(math.ceil(end / length) if length > 0 else 0):
            yield first + index, index * length
        return
    number, moment = first, 0
    for run in _named(timeline, "S"):
        length, repeats = int(_number(run.get("d"))), int(_number(run.get("r")))
        moment = int(_number(run.get("t"))) if run.get("t") else moment
        if length <= 0:
            return
        if repeats < 0:  # this length repeats to the end
            repeats = max(math.ceil((end - moment) / length) - 1, 0)
        for _ in range(repeats + 1):
            yield number, moment
            number, moment = number + 1, moment + length


def _filled(address: str, values: dict[str, str]) -> str:
    """A DASH address with its placeholders filled in."""
    return _PLACEHOLDER.sub(lambda found: values.get(found[1], "").zfill(int(found[2] or 0)) if found[1] else "$",
                            address)


def _named(element: ElementTree.Element, name: str) -> Iterator[ElementTree.Element]:
    """An element's direct children of one name, whatever namespace the list declares."""
    return (child for child in element if child.tag.rpartition("}")[2] == name)


def hls_formats(master: str, address: str, seconds: float, unsized: bool = False) -> list[dict[str, Any]]:
    """The streams of an HLS master list read from `address`; `seconds` is the video's length, for their sizes.
    `unsized` also takes streams whose resolution the list doesn't give."""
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
        sized = width.isdigit() and height.isdigit()
        if not url or not (sized or unsized):
            continue
        rate = _number(has.get("AVERAGE-BANDWIDTH") or has.get("BANDWIDTH"))
        codecs = [codec.strip() for codec in has.get("CODECS", "").split(",") if codec.strip()]
        picture = next((codec for codec in codecs if not codec.startswith(("mp4a", "opus"))), "avc1")
        mixed = next((codec for codec in codecs if codec.startswith("mp4a")), "mp4a")
        formats.append({"format_id": f"hls-{height}p-{int(rate / 1000)}" if sized else f"hls-{int(rate / 1000)}",
                        "url": url, "protocol": "m3u8_native",
                        "ext": "mp4", "vcodec": picture,
                        # Sound listed on its own is left out of the picture's stream.
                        "acodec": "none" if has.get("AUDIO") in apart else mixed,
                        "width": int(width) if sized else None, "height": int(height) if sized else None,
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
    """`link` as a page at `address` means it; "" when that isn't an HTTPS address (or HTTP, in a list
    that came over HTTP itself)."""
    url = _link(address, link)
    return url if url.startswith("https://" if address.startswith("https://") else ("https://", "http://")) else ""


def _link(address: str, link: str) -> str:
    """`link` as a page at `address` means it, "" when it is no address at all."""
    try:
        return urljoin(address, link)
    except ValueError:
        return ""


def _number(value: str | None) -> float:
    """The number in an attribute, which a frame rate can give as "30000/1001"; 0 when there is none."""
    whole, _, part = (value or "0").partition("/")
    try:
        return float(whole) / float(part or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0
