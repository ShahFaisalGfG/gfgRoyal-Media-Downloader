"""Find the video a web page plays, from what its player asked for on the Browser page.

A page's HTML often offers yt-dlp only a small fallback file, while the page's script asks for a list with
better streams. The Browser page sees those requests; this module picks out the lists and files among them,
reads the lists with the page's own session, and gives each video as yt-dlp's details, so the quality
choices, the queue, and the retries work on it as on any link.

What a page says about its players (assets/page.js) only tells which video is meant: a page can claim anything.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import re
import secrets
import time
import urllib.error
import urllib.request
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.cookiejar import Cookie as JarCookie
from http.cookiejar import CookieJar
from http.cookies import SimpleCookie
from typing import Any, Protocol
from urllib.parse import unquote, urljoin, urlsplit

from gfgmd.core import web
from gfgmd.core.sites import resolve_site
from gfgmd.core.sources import Source
from gfgmd.core.stream_lists import hls_formats, mpd_formats, mpd_seconds

HLS, DASH, FILE = "hls", "dash", "file"
# What a download of a page's video is filed under when the page was opened in Incognito.
PRIVATE_SITE = "incognito"

_TIMEOUT = 15.0
_MAX_BYTES = 8 * 1024 * 1024
# A page's requests kept (the newest), the lists and files read for one press of Download, and how many at once.
_MAX_REQUESTS = 200
_MAX_READ = 16
_AT_ONCE = 6
# Two lengths this close are one video's: a list counts whole pieces, a player what it decoded.
_SAME_SECONDS = 1.5
_SAME_SHARE = 0.01
# How long an advert that doesn't say it is one lasts at most, and how many times that the video after it at least.
_SHORT_CLIP = 90.0
_MUCH_LONGER = 5

_LIST_TYPES = {"application/vnd.apple.mpegurl": HLS, "application/x-mpegurl": HLS, "audio/mpegurl": HLS,
               "audio/x-mpegurl": HLS, "application/dash+xml": DASH}
_LIST_NAMES = {".m3u8": HLS, ".mpd": DASH}
_FILE_NAMES = {".mp4": "mp4", ".m4v": "mp4", ".webm": "webm", ".mov": "mov", ".mkv": "mkv", ".mp3": "mp3",
               ".m4a": "m4a", ".aac": "aac", ".ogg": "ogg", ".opus": "opus", ".flac": "flac", ".wav": "wav"}
_FILE_TYPES = {"video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov", "video/x-matroska": "mkv",
               "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/aac": "aac", "audio/ogg": "ogg", "audio/flac": "flac",
               "audio/wav": "wav", "audio/webm": "webm"}
_SOUND = frozenset({"mp3", "m4a", "aac", "ogg", "opus", "flac", "wav"})
# What a stream whose codecs nobody names is taken to hold: a picture and sound, in the web's usual codecs.
_BOTH = {"vcodec": "avc1", "acodec": "mp4a"}
# Pieces of a stream, which are no video of their own: by type, by ending, and by the names packagers give them.
_PIECE_TYPES = ("video/mp2t", "video/iso.segment", "audio/iso.segment")
_PIECE_NAME = re.compile(r"\.(?:ts|m4s|cmf[va])$|(?:^|[/_-])(?:init|seg|segment|chunk|frag|fragment)[-_.\d]*[^/]*\.mp4$",
                         re.IGNORECASE)
_KEY = re.compile(r"(?m)^#EXT-X-(?:SESSION-)?KEY:(.*)$")
_PIECE_SECONDS = re.compile(r"(?m)^#EXTINF:([\d.]+)")


@dataclass(frozen=True)
class Cookie:
    """One cookie of the page's session."""

    name: str
    value: str
    domain: str
    path: str = "/"
    secure: bool = False
    expires: float = -1  # seconds since 1970; -1 for one that ends with the session


@dataclass(frozen=True)
class Request:
    """A list or a media file the page asked for, with the headers its server may insist on."""

    address: str
    kind: str
    extension: str = ""
    referer: str = ""
    origin: str = ""


@dataclass(frozen=True)
class Player:
    """A player on the page, as the page describes it."""

    source: str = ""
    duration: float = 0.0
    width: int = 0
    height: int = 0
    playing: bool = False  # it was started
    running: bool = False  # it plays now
    shown: int = 0  # how much of the screen it takes
    link: str = ""  # the page of the post it is in or, for a preview, the one it leads to
    preview: bool = False
    advert: bool = False  # it plays in front of the page's video


def current_player(players: Iterable[Player]) -> Player | None:
    """The player Download takes: the one playing or, with none, one stopped part-way; the largest of several."""
    return max((player for player in players if player.playing), default=None,
               key=lambda player: (player.running, player.shown))


@dataclass(frozen=True)
class Page:
    """The page shown when Download was pressed. A `private` one is named in no lasting record."""

    address: str
    title: str
    user_agent: str
    private: bool = False
    image: str = ""
    players: tuple[Player, ...] = ()
    cookies: tuple[Cookie, ...] = ()


@dataclass
class PageVideo:
    """One video found on a page: yt-dlp's details for it, and what the choice between several shows."""

    info: dict[str, Any]
    kind: str
    duration: float = 0.0
    height: int = 0
    size: int = 0
    # Its length or address is that of a player on the page.
    playing: bool = False
    address: str = ""
    # Addresses its list names, which are no videos of their own.
    parts: frozenset[str] = field(default_factory=frozenset)


@dataclass
class PageMedia:
    """What a page held: its videos, best match first, and whether others were left out as copy-protected."""

    videos: list[PageVideo] = field(default_factory=list)
    protected: bool = False

    @property
    def clear(self) -> PageVideo | None:
        """The video meant without asking: the only one, or the one playing when no other plays and none is
        longer, as the video behind an advert is. A file of unknown length is judged by its size."""
        if len(self.videos) < 2:
            return self.videos[0] if self.videos else None
        first, *others = self.videos
        longer = any(other.playing or other.duration > first.duration if other.duration else other.size >= first.size
                     for other in others)
        return first if first.playing and not longer else None

    def meant_by(self, player: Player, players: Iterable[Player], known: bool) -> PageVideo | None:
        """The video to offer for a player, one of the page's `players`: the one it shows or, while an advert plays,
        the longest other one (or the only one of unknown length), None when that isn't there yet.

        On a site the app doesn't know, a short clip whose page has asked for one much longer video that no player
        shows is taken for an advert too (`known` sites load the next video of a feed that way).
        """
        others = [video for video in self.videos if video.duration and video.address != player.source
                  and not _same_length(video.duration, player.duration)]
        if player.advert:
            untold = [video for video in self.videos if not video.duration and video.address != player.source]
            return max((video for video in others if video.duration > player.duration),
                       default=untold[0] if len(untold) == 1 else None, key=lambda video: video.duration)
        if not (known or player.link) and 0 < player.duration <= _SHORT_CLIP:
            waiting = [video for video in others if video.duration > _MUCH_LONGER * player.duration
                       and not any(_same_length(other.duration, video.duration) for other in players)]
            if len(waiting) == 1:
                return waiting[0]
        return self.shown_by(player)

    def shown_by(self, player: Player) -> PageVideo | None:
        """The video a player shows: the one at its address or of its length, or the only one when no length is told."""
        for video in self.videos:
            if player.source and video.address == player.source:
                return video
        same = [video for video in self.videos if _same_length(video.duration, player.duration)]
        if same:
            return min(same, key=lambda video: abs(video.duration - player.duration))
        only = self.videos[0] if len(self.videos) == 1 else None
        return only if only is not None and not (player.duration and only.duration) else None


class PageRequests:
    """The lists and media files a page asked for, newest last; emptied when another page opens."""

    def __init__(self) -> None:
        self._found: dict[str, Request] = {}

    def __len__(self) -> int:
        return len(self._found)

    def __iter__(self):
        return iter(list(self._found.values()))

    def clear(self, keep: str = "") -> None:
        """Forget the last page's requests; `keep` is the new page's address, which can be a file itself."""
        self._found = {address: request for address, request in self._found.items() if address == keep}

    def add(self, address: str, status: int, content_type: str, referer: str = "", origin: str = "") -> bool:
        """Note an answered request; True when it is a list or a media file not seen before."""
        kind, extension = media_kind(address, content_type)
        if not kind or status not in (0, 200, 206):
            return False
        new = address not in self._found
        self._found.pop(address, None)
        self._found[address] = Request(address, kind, extension, referer, origin)
        while len(self._found) > _MAX_REQUESTS:
            del self._found[next(iter(self._found))]
        return new


def nameless(info: dict[str, Any]) -> dict[str, Any]:
    """The details a link was read with, without the page they came from, for a download from Incognito:
    yt-dlp would write that page into the file."""
    named = {"webpage_url", "original_url", "webpage_url_basename", "webpage_url_domain", "display_id", "channel_url",
             "uploader_url", "description", "comments"}
    return {**{key: value for key, value in info.items() if key not in named}, "id": secrets.token_hex(5)}


def page_source(video_id: str, page: str, private: bool) -> Source:
    """What a page's video is queued and archived as: one video of the page's site, which a private one
    doesn't name."""
    return Source("video", video_id, PRIVATE_SITE if private else resolve_site(urlsplit(page).hostname or "").key)


def media_kind(address: str, content_type: str = "") -> tuple[str, str]:
    """Whether an address is a list of streams or a media file, and the file's extension; ("", "") for
    anything else, a stream's pieces included."""
    try:
        parts = urlsplit(address)
    except ValueError:
        return "", ""
    if parts.scheme not in ("https", "http"):
        return "", ""
    kind, path = content_type.partition(";")[0].strip().lower(), parts.path.lower()
    ending = path[path.rfind("."):] if "." in path.rpartition("/")[2] else ""
    if listed := _LIST_TYPES.get(kind) or _LIST_NAMES.get(ending):
        return listed, ""
    if kind.startswith(_PIECE_TYPES) or _PIECE_NAME.search(path):
        return "", ""
    # A server that names no useful type leaves the address to say; a web page or a picture is neither.
    vague = kind in ("", "application/octet-stream", "binary/octet-stream")
    extension = _FILE_TYPES.get(kind) or (_FILE_NAMES.get(ending, "") if vague or kind.startswith(("video/", "audio/")) else "")
    return (FILE, extension) if extension else ("", "")


def read_players(answers: Iterable[str]) -> tuple[tuple[Player, ...], str]:
    """The players that page.js found in the page and its frames, and the page's picture. The
    answers come from the page, so anything unexpected in them is left out."""
    players: list[Player] = []
    image = ""
    for answer in answers:
        try:
            told = json.loads(answer)
        except ValueError:
            continue
        if not isinstance(told, dict):
            continue
        image = image or _text(told.get("image"))
        listed = told.get("players")
        for item in listed[:8] if isinstance(listed, list) else ():
            if not isinstance(item, dict):
                continue
            players.append(_read_player(item))
            image = image or _text(item.get("poster"))
    return tuple(players), image if image.startswith("https://") else ""


def _read_player(told: dict[str, Any]) -> Player:
    link = _text(told.get("link"))
    return Player(_text(told.get("source")), _count(told.get("duration")), int(_count(told.get("width"))),
                  int(_count(told.get("height"))), told.get("playing") is True, told.get("running") is True,
                  int(_count(told.get("shown"))), link if link.startswith(("https://", "http://")) else "",
                  told.get("preview") is True, told.get("advert") is True)


def read_press(text: str) -> Player | None:
    """The video whose own button was pressed on the page, from what page.js says by itself; None for its other words."""
    try:
        told = json.loads(text)
    except ValueError:
        return None
    pressed = told.get("press") if isinstance(told, dict) else None
    return _read_player(pressed) if isinstance(pressed, dict) else None


def read_named(answers: Iterable[str], page: str) -> tuple[list[Request], float]:
    """The lists that page.js found named in a page opened only to read it, and how long the page says its video is."""
    requests: dict[str, Request] = {}
    seconds = 0.0
    parts = urlsplit(page)
    site = f"{parts.scheme}://{parts.netloc}"
    for answer in answers:
        try:
            told = json.loads(answer)
        except ValueError:
            continue
        if not isinstance(told, dict):
            continue
        seconds = seconds or _count(told.get("seconds"))
        listed = told.get("named")
        for address in map(_text, listed[:_MAX_READ] if isinstance(listed, list) else ()):
            kind, extension = media_kind(address)
            if kind and kind != FILE:
                other = urlsplit(address).netloc != parts.netloc
                requests[address] = Request(address, kind, extension, f"{site}/", site if other else "")
    return list(requests.values()), seconds


def linked_video(media: PageMedia, players: Iterable[Player], seconds: float, asked: frozenset[str]) -> PageVideo | None:
    """The page's own video on a page opened only to read it, where nothing plays: the list of the length the page
    (`seconds`) or its player tells. When neither does, the only one it `asked` for, or names, that is too long for an
    advert or a trailer. None leaves the page to yt-dlp."""
    lists = [video for video in media.videos if video.kind != FILE and video.duration]
    length = seconds or max((player.duration for player in players), default=0.0)
    if length:
        return max((video for video in lists if _same_length(video.duration, length)), default=None,
                   key=lambda video: (video.address in asked, video.height))
    long = [video for video in lists if video.duration > _SHORT_CLIP]
    meant = [video for video in long if video.address in asked] or long
    return meant[0] if len(meant) == 1 else None


# ── Reading with the page's session ──────────────────────────────────────────

class Fetcher(Protocol):
    """The requests a read makes; tests pass a stand-in."""

    def text(self, address: str, referer: str, origin: str) -> tuple[str, str] | None:
        """Where a list was read from in the end, and its text; None when it can't be read."""
        ...

    def size(self, address: str, referer: str, origin: str) -> int:
        """A file's size in bytes; 0 when its server doesn't say."""
        ...


class SessionFetcher:
    """Reads a page's lists as its browser did: the same User-Agent, and each site its own cookies."""

    def __init__(self, page: Page) -> None:
        self._agent = page.user_agent
        self._https_only = page.address.startswith("https://")
        self._cookies = CookieJar()
        for cookie in page.cookies:
            self._cookies.set_cookie(_jar_cookie(cookie))

    def text(self, address: str, referer: str, origin: str) -> tuple[str, str] | None:
        try:
            with self._open(address, referer, origin, "GET") as response:
                body = response.read(_MAX_BYTES + 1)
                final = response.geturl()
        except (OSError, http.client.HTTPException, ValueError):
            return None
        return (final, body.decode("utf-8", "replace")) if len(body) <= _MAX_BYTES else None

    def size(self, address: str, referer: str, origin: str) -> int:
        try:
            with self._open(address, referer, origin, "HEAD") as response:
                return int(response.headers.get("Content-Length") or 0)
        except (OSError, http.client.HTTPException, ValueError):
            return 0

    def _open(self, address: str, referer: str, origin: str, method: str) -> Any:
        request = urllib.request.Request(address, headers=_headers(self._agent, referer, origin), method=method)
        return web.open_url(request, _TIMEOUT, https_only=self._https_only, cookies=self._cookies)


def read_page(page: Page, requests: Iterable[Request], fetcher: Fetcher | None = None) -> PageMedia:
    """On a worker thread: the videos among a page's requests, the one playing first, then the longest."""
    fetch = fetcher or SessionFetcher(page)
    asked = list(requests)[-_MAX_READ * 4:]
    lists = [request for request in asked if request.kind != FILE][-_MAX_READ:]
    files = [request for request in asked if request.kind == FILE][-_MAX_READ:]
    found = PageMedia()
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        read = list(pool.map(lambda request: _read_list(request, page, fetch), lists))
        sizes = list(pool.map(lambda request: fetch.size(request.address, request.referer, request.origin), files))
    for media in read:
        found.videos += media.videos
        found.protected |= media.protected
    found.videos += [_file_video(request, size, page) for request, size in zip(files, sizes)]
    parts = frozenset().union(*(video.parts for video in found.videos))
    videos = [video for video in found.videos if video.address not in parts]
    found.videos = _joined(_without_repeats(videos))
    found.videos.sort(key=lambda video: (not video.playing, -video.duration, -video.height, -video.size))
    return found


def _read_list(request: Request, page: Page, fetch: Fetcher) -> PageMedia:
    """The video of one list; none when it can't be read, or is live or copy-protected."""
    answer = fetch.text(request.address, request.referer, request.origin)
    if answer is None:
        return PageMedia()
    address, text = answer
    return _read_mpd(text, address, request, page) if request.kind == DASH else _read_hls(text, address, request, page, fetch)


def _read_mpd(text: str, address: str, request: Request, page: Page) -> PageMedia:
    if "<ContentProtection" in text:
        return PageMedia(protected=True)
    if re.search(r"<MPD\b[^>]*\btype=[\"']dynamic", text):
        return PageMedia()
    formats = mpd_formats(text, address)
    if not formats:
        return PageMedia()
    pieces = (piece["url"] for fmt in formats for piece in fmt.get("fragments", [{"url": fmt["url"]}]))
    return PageMedia([_video(request, page, formats, mpd_seconds(text), frozenset(pieces))])


def _read_hls(text: str, address: str, request: Request, page: Page, fetch: Fetcher) -> PageMedia:
    if not text.lstrip().startswith("#EXTM3U"):
        return PageMedia()
    if is_protected(text):
        return PageMedia(protected=True)
    named: list[str] = []
    formats: list[dict[str, Any]] = []
    pieces, pieces_at = text, address
    if "#EXT-X-STREAM-INF" in text:
        formats = hls_formats(text, address, 0, unsized=True)
        named = [fmt["url"] for fmt in formats]
        # The list of lists gives no length: one of its streams does, and says whether it is live.
        best = max((fmt for fmt in formats if fmt["vcodec"] != "none"), default=None,
                   key=lambda fmt: (fmt["height"] or 0, fmt.get("tbr") or 0))
        answer = fetch.text(best["url"], request.referer, request.origin) if best else None
        if answer is None:
            return PageMedia()
        pieces_at, pieces = answer
        if is_protected(pieces):
            return PageMedia(protected=True)
    if "#EXT-X-ENDLIST" not in pieces and "#EXT-X-PLAYLIST-TYPE:VOD" not in pieces:
        return PageMedia()  # live
    seconds = sum(float(length) for length in _PIECE_SECONDS.findall(pieces) if length.count(".") < 2)
    if named:
        formats = hls_formats(text, address, seconds, unsized=True)
    else:
        formats = [{"format_id": "hls", "url": address, "protocol": "m3u8_native", "ext": "mp4", **_BOTH}]
    lines = (line.strip() for line in pieces.splitlines())
    named += [urljoin(pieces_at, line) for line in lines if line and not line.startswith("#")]
    return PageMedia([_video(request, page, formats, seconds, frozenset(named))])


def is_protected(playlist: str) -> bool:
    """True for a list whose pieces are locked by a copy protection system. AES-128 with a plain key isn't
    one: every player the site lets in is given that key, yt-dlp included."""
    for attributes in _KEY.findall(playlist):
        method = re.search(r"METHOD=([\w-]+)", attributes)
        system = re.search(r'KEYFORMAT="([^"]*)"', attributes)
        if (method is not None and method[1] not in ("NONE", "AES-128")) or (system is not None and system[1] != "identity"):
            return True
    return "#EXT-X-FAXS-CM" in playlist


def _file_video(request: Request, size: int, page: Page) -> PageVideo:
    fmt: dict[str, Any] = {"format_id": "file", "url": request.address, "protocol": urlsplit(request.address).scheme,
                           "ext": request.extension}
    fmt |= {"vcodec": "none", "acodec": request.extension} if request.extension in _SOUND else _BOTH
    if size:
        fmt["filesize"] = size
    player = next((player for player in page.players if player.source == request.address), None)
    if player is not None and player.height:
        fmt |= {"width": player.width or None, "height": player.height}
    video = _video(request, page, [fmt], player.duration if player is not None else 0.0, frozenset())
    video.playing, video.size = player is not None, size
    return video


def _video(request: Request, page: Page, formats: list[dict[str, Any]], seconds: float, parts: frozenset[str]) -> PageVideo:
    """A video as yt-dlp's details, with the headers and cookies its servers expect."""
    playing = any(_same_length(player.duration, seconds) for player in page.players)
    if playing and len(formats) == 1 and not formats[0].get("height"):
        # A list with one stream doesn't give its size; the player showing it does.
        player = next(player for player in page.players if _same_length(player.duration, seconds))
        if player.height:
            formats[0] |= {"width": player.width or None, "height": player.height}
    headers = _headers(page.user_agent, request.referer, request.origin)
    servers = {urlsplit(address).hostname or "" for address in (request.address, *parts, *(fmt["url"] for fmt in formats))}
    cookies = _cookie_field(cookie for cookie in page.cookies if any(_goes_to(cookie, server) for server in servers))
    for fmt in formats:
        fmt["http_headers"] = headers
        if cookies:
            fmt["cookies"] = cookies
    info: dict[str, Any] = {
        "id": _video_id(page, seconds), "title": page.title.strip() or _page_name(page.address),
        "extractor": "generic", "extractor_key": "Generic", "formats": formats,
    }
    if seconds:
        info["duration"] = round(seconds, 3)
    if page.image:
        info["thumbnail"] = page.image
    if not page.private:
        info["webpage_url"] = page.address
    height = max((min(fmt["height"], fmt.get("width") or fmt["height"]) for fmt in formats if fmt.get("height")), default=0)
    size = int(max((fmt.get("filesize_approx") or 0 for fmt in formats), default=0))
    return PageVideo(info, request.kind, seconds, height, size, playing, request.address, parts)


def _page_name(address: str) -> str:
    """What a page without a title is called: a file opened by itself by its name, any other by its site."""
    parts = urlsplit(address)
    name = unquote(parts.path.rpartition("/")[2]).rpartition(".")[0] if media_kind(address, "")[0] else ""
    return name or parts.hostname or "Video"


def _video_id(page: Page, seconds: float) -> str:
    """The same for a page's video each time, so it isn't downloaded twice; a private page's is made up,
    as one worked out from the address would tell which page it was."""
    if page.private:
        return secrets.token_hex(5)
    return hashlib.sha256(f"{page.address.partition('#')[0]} {round(seconds)}".encode()).hexdigest()[:10]


def _without_repeats(videos: list[PageVideo]) -> list[PageVideo]:
    """Each video once: a player asks for its list again with a new token in the address."""
    kept: dict[tuple[Any, ...], PageVideo] = {}
    for video in videos:
        parts = urlsplit(video.address)
        # A file of unknown length is told apart by its size.
        kept[parts.hostname, parts.path, round(video.duration), video.size if video.kind == FILE else 0] = video
    return list(kept.values())


def _joined(videos: list[PageVideo]) -> list[PageVideo]:
    """A file of the same length as the one list of that length is the same video in another quality."""
    lists = [video for video in videos if video.kind != FILE]
    joined = []
    for video in videos:
        same = [other for other in lists if _same_length(video.duration, other.duration)]
        if video.kind != FILE or len(same) != 1 or video.info["formats"][0].get("vcodec") == "none":
            joined.append(video)
            continue
        same[0].info["formats"] = [*video.info["formats"], *same[0].info["formats"]]
        same[0].playing = same[0].playing or video.playing
    return joined


def _same_length(one: float, other: float) -> bool:
    return one > 0 and other > 0 and abs(one - other) <= max(_SAME_SECONDS, _SAME_SHARE * max(one, other))


# ── Headers and cookies ──────────────────────────────────────────────────────

def _headers(agent: str, referer: str, origin: str) -> dict[str, str]:
    return {name: value for name, value in (("User-Agent", agent), ("Referer", referer), ("Origin", origin)) if value}


def _goes_to(cookie: Cookie, server: str) -> bool:
    """Whether the browser would send a cookie to a server: its own, or for a dotted domain one below it."""
    domain = cookie.domain.lower()
    return server == domain.lstrip(".") or (domain.startswith(".") and server.endswith(domain))


def _jar_domain(cookie: Cookie) -> str:
    """Python's cookie jar, which yt-dlp uses too, knows a server without dots ("localhost") as "localhost.local"."""
    return cookie.domain if "." in cookie.domain else f"{cookie.domain}.local"


def _jar_cookie(cookie: Cookie) -> JarCookie:
    domain, expires = _jar_domain(cookie), int(cookie.expires) if cookie.expires >= 0 else None
    return JarCookie(0, cookie.name, cookie.value, None, False, domain, True, domain.startswith("."), cookie.path or "/",
                     True, cookie.secure, expires, expires is None, None, None, {})


def _cookie_field(cookies: Iterable[Cookie]) -> str:
    """Cookies as yt-dlp's `cookies` field, each with the servers and addresses it belongs to."""
    quoted: SimpleCookie = SimpleCookie()
    written = []
    for cookie in cookies:
        if 0 <= cookie.expires < time.time():
            continue
        _decoded, value = quoted.value_encode(cookie.value)
        parts = [f"{cookie.name}={value}", f"Domain={_jar_domain(cookie)}", f"Path={cookie.path or '/'}"]
        if cookie.secure:
            parts.append("Secure")
        if cookie.expires >= 0:
            parts.append(f"Expires={int(cookie.expires)}")
        written.append("; ".join(parts))
    return "; ".join(written)


def _text(value: Any) -> str:
    return value if isinstance(value, str) and len(value) < 4096 else ""


def _count(value: Any) -> float:
    fits = isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1e7
    return float(value) if fits else 0.0
