"""Videos found among the requests of a page on the Browser page (no site is contacted)."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from gfgmd.core.analyze import parse_info
from gfgmd.core.options import DownloadOptions
from gfgmd.core.page_media import (DASH, FILE, HLS, Cookie, Page, PageMedia, PageRequests, PageVideo, Player,
                                   SessionFetcher, current_player, is_protected, linked_video, media_kind, nameless,
                                   read_named, read_page, read_players)

SITE = "https://site.test"
PAGE = f"{SITE}/watch/7"
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
MASTER = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2"
1080/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1280x720,CODECS="avc1.64001F,mp4a.40.2"
720/index.m3u8"""
DASH_LIST = """<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT24S"><Period>
<AdaptationSet contentType="video"><Representation id="v" codecs="avc1.640028" bandwidth="5000000" width="1920" height="1080">
<SegmentTemplate timescale="1000" duration="4000" initialization="i-$RepresentationID$.m4s" media="c-$Number%03d$.m4s"/>
</Representation></AdaptationSet></Period></MPD>"""


def pieces(seconds: int, *, end: bool = True, key: str = "") -> str:
    lines = ["#EXTM3U", *([f"#EXT-X-KEY:{key}"] if key else [])]
    for index in range(seconds // 4):
        lines += ["#EXTINF:4.0,", f"piece{index}.ts"]
    return "\n".join([*lines, *(["#EXT-X-ENDLIST"] if end else [])])


class FakeFetcher:
    """The page's servers, as a table of lists and file sizes."""

    def __init__(self, texts: dict[str, str], sizes: dict[str, int] | None = None) -> None:
        self.texts, self.sizes = texts, sizes or {}
        self.asked: list[tuple[str, str, str]] = []

    def text(self, address: str, referer: str, origin: str) -> tuple[str, str] | None:
        self.asked.append((address, referer, origin))
        return (address, self.texts[address]) if address in self.texts else None

    def size(self, address: str, referer: str, origin: str) -> int:
        return self.sizes.get(address, 0)


def asked(*addresses: str, referer: str = PAGE) -> PageRequests:
    requests = PageRequests()
    for address in addresses:
        requests.add(address, 200, "", referer, SITE)
    return requests


def page(*players: Player, private: bool = False, cookies: tuple[Cookie, ...] = (), address: str = PAGE) -> Page:
    return Page(address, "A film", AGENT, private, "https://site.test/still.jpg", players, cookies)


def playing(seconds: float, source: str = "blob:https://site.test/1") -> Player:
    return Player(source, seconds, 1920, 1080, True)


def stream(folder: str, seconds: int, **more: object) -> dict[str, str]:
    """A main list with two qualities, at /<folder>/master.m3u8."""
    base = f"{SITE}/{folder}"
    return {f"{base}/master.m3u8": MASTER, f"{base}/1080/index.m3u8": pieces(seconds, **more)}  # type: ignore[arg-type]


# ── Which requests are media ─────────────────────────────────────────────────

@pytest.mark.parametrize(("address", "content_type", "kind"), [
    ("https://a.test/m.m3u8?token=1", "", (HLS, "")),
    ("https://a.test/list", "application/vnd.apple.mpegurl; charset=utf-8", (HLS, "")),
    ("https://a.test/m.mpd", "", (DASH, "")),
    ("https://a.test/list", "application/dash+xml", (DASH, "")),
    ("https://a.test/film.mp4", "video/mp4", (FILE, "mp4")),
    ("https://a.test/film.mp4", "application/octet-stream", (FILE, "mp4")),
    ("https://a.test/get?id=1", "video/webm", (FILE, "webm")),
    ("https://a.test/song.mp3", "audio/mpeg", (FILE, "mp3")),
    ("https://a.test/film.mp4", "text/html", ("", "")),
    ("https://a.test/piece1.ts", "video/mp2t", ("", "")),
    ("https://a.test/chunk-1.m4s", "video/mp4", ("", "")),
    ("https://a.test/1080/init.mp4", "video/mp4", ("", "")),
    ("https://a.test/seg-12-v1.mp4", "video/mp4", ("", "")),
    ("https://a.test/photo.jpg", "image/jpeg", ("", "")),
    ("blob:https://a.test/1", "video/mp4", ("", "")),
    ("https://[broken/m.m3u8", "", ("", "")),
])
def test_lists_and_files_are_told_from_pieces_and_pages(address, content_type, kind):
    assert media_kind(address, content_type) == kind


def test_requests_are_kept_once_and_failed_ones_are_not():
    requests = PageRequests()
    assert requests.add(f"{SITE}/m.m3u8", 200, "")
    assert not requests.add(f"{SITE}/m.m3u8", 200, "")
    assert not requests.add(f"{SITE}/other.m3u8", 403, "")
    assert not requests.add(f"{SITE}/page.html", 200, "text/html")
    assert len(requests) == 1
    for index in range(500):
        requests.add(f"{SITE}/{index}.m3u8", 200, "")
    assert len(requests) == 200
    requests.clear()
    assert not list(requests)


# ── The page's own word on its players ───────────────────────────────────────

def test_players_are_read_from_every_frame_and_nonsense_is_left_out():
    top = {"image": "https://a.test/p.jpg", "players": []}
    frame = {"image": "", "players": [{"source": "blob:x", "duration": 24.5, "width": 1920, "height": 1080, "playing": True},
                                      {"source": 5, "duration": "x", "width": -1, "height": True, "playing": "yes"}, "x"]}
    players, image = read_players([json.dumps(top), "not json", "[]", json.dumps(frame)])
    assert players == (Player("blob:x", 24.5, 1920, 1080, True), Player("", 0.0, 0, 0, False))
    assert image == "https://a.test/p.jpg"
    assert read_players([json.dumps({"image": "javascript:1", "players": 4})]) == ((), "")


def test_both_apps_run_the_same_page_script():
    root = Path(__file__).parents[2]
    assert (root / "gfgmd/assets/page.js").read_bytes() == (root / "android/app/src/main/assets/page.js").read_bytes()


def test_the_page_script_keeps_to_what_older_phones_know():
    # One newer operator stops the whole script there, and every download button with it.
    script = (Path(__file__).parents[2] / "gfgmd/assets/page.js").read_text("utf-8")
    code = re.sub(r"^\s*//.*$", "", script, flags=re.MULTILINE)
    assert re.findall(r"\|\|=|&&=|\?\?|\?\.\[|[\w)\]]\?\.[a-zA-Z_(]|new CSSStyleSheet", code) == []


def test_the_player_meant_is_the_one_playing_then_one_stopped_part_way():
    waiting, stopped = Player("a", shown=900), Player("b", playing=True, shown=500)
    small, large = Player("c", playing=True, running=True, shown=10), Player("d", playing=True, running=True, shown=20)
    assert current_player([waiting, stopped, small, large]) == large
    assert current_player([waiting, stopped]) == stopped
    assert current_player([waiting]) is None


def test_a_player_is_matched_by_address_then_length_then_as_the_only_video():
    file = f"{SITE}/film.mp4"
    texts = {**stream("main", 24), **stream("short", 8)}
    several = read_page(page(), asked(f"{SITE}/main/master.m3u8", f"{SITE}/short/master.m3u8", file), FakeFetcher(texts))
    assert several.shown_by(Player(file)).address == file  # type: ignore[union-attr]
    assert several.shown_by(Player("blob:1", 8.2)).duration == 8  # type: ignore[union-attr]
    assert several.shown_by(Player("blob:1", 90)) is None and several.shown_by(Player("blob:1")) is None
    only = read_page(page(), asked(f"{SITE}/main/master.m3u8"), FakeFetcher(texts))
    assert only.shown_by(Player("blob:1")) is only.videos[0] and only.shown_by(Player("blob:1", 90)) is None


def test_while_an_advert_plays_the_video_after_it_is_meant():
    advert, film = f"{SITE}/advert/master.m3u8", f"{SITE}/main/master.m3u8"
    both = read_page(page(), asked(advert, film), FakeFetcher({**stream("advert", 8), **stream("main", 64)}))
    shown = Player("blob:1", 8, playing=True, running=True)
    for player in (replace(shown, advert=True), Player(advert, 0, playing=True, advert=True), shown):
        meant = both.meant_by(player, [player], known=False)
        assert meant is not None and meant.duration == 64, player
    resting = Player("blob:2", 64)  # the film's own player waits under the advert's
    assert both.meant_by(replace(shown, advert=True), [shown, resting], known=False) is not None

    # A short video beside the page's own, in a feed, or on a site whose feeds load ahead is itself.
    for player, others, known in ((shown, [resting], False), (replace(shown, link=f"{SITE}/p/1"), [], False), (shown, [], True)):
        meant = both.meant_by(player, [player, *others], known)
        assert meant is not None and meant.duration == 8
    alone = read_page(page(), asked(advert), FakeFetcher(stream("advert", 8)))
    assert alone.meant_by(replace(shown, advert=True), [shown], known=False) is None

    file = read_page(page(playing(8)), asked(advert, f"{SITE}/film.mp4"), FakeFetcher(stream("advert", 8), {f"{SITE}/film.mp4": 90_000_000}))
    meant = file.meant_by(replace(shown, advert=True), [shown], known=False)
    assert meant is not None and meant.kind == FILE


# ── Reading a page ───────────────────────────────────────────────────────────

def test_the_players_list_beats_the_pages_small_fallback_file():
    fetch = FakeFetcher(stream("main", 24), {f"{SITE}/fallback.mp4": 900_000})
    found = read_page(page(playing(24.03)), asked(f"{SITE}/fallback.mp4", f"{SITE}/main/master.m3u8",
                                                  f"{SITE}/main/1080/index.m3u8"), fetch)
    assert found.clear is found.videos[0]
    video = found.videos[0]
    assert (video.kind, video.height, video.duration, video.playing) == (HLS, 1080, 24, True)
    assert [other.kind for other in found.videos] == [HLS, FILE]  # the list's own streams are no videos beside it
    details = parse_info(video.info, DownloadOptions())
    assert details.heights == [1080, 720]
    assert details.title == "A film" and details.duration == 24
    assert fetch.asked[0] == (f"{SITE}/main/master.m3u8", PAGE, SITE)


def test_an_advert_playing_first_leaves_the_choice_to_the_user():
    fetch = FakeFetcher({**stream("advert", 8), **stream("main", 24)})
    found = read_page(page(playing(8)), asked(f"{SITE}/advert/master.m3u8", f"{SITE}/main/master.m3u8"), fetch)
    assert found.clear is None
    assert [video.duration for video in found.videos] == [8, 24]


def test_an_advert_before_a_file_of_unknown_length_leaves_the_choice_too():
    fetch = FakeFetcher(stream("advert", 8), {f"{SITE}/film.mp4": 90_000_000})
    found = read_page(page(playing(8)), asked(f"{SITE}/advert/master.m3u8", f"{SITE}/film.mp4"), fetch)
    assert found.clear is None and len(found.videos) == 2


def test_two_lists_are_two_videos_longest_first():
    fetch = FakeFetcher({**stream("trailer", 16), **stream("main", 24)})
    found = read_page(page(), asked(f"{SITE}/trailer/master.m3u8", f"{SITE}/main/master.m3u8"), fetch)
    assert found.clear is None
    assert [video.duration for video in found.videos] == [24, 16]
    assert len({video.info["id"] for video in found.videos}) == 2


def test_a_list_asked_for_again_with_a_new_token_counts_once():
    texts = stream("main", 24)
    texts |= {f"{SITE}/main/master.m3u8?t={token}": MASTER for token in (1, 2)}
    found = read_page(page(), asked(f"{SITE}/main/master.m3u8?t=1", f"{SITE}/main/master.m3u8?t=2"), FakeFetcher(texts))
    assert [video.address for video in found.videos] == [f"{SITE}/main/master.m3u8?t=2"]


def test_a_file_as_long_as_the_list_is_another_quality_of_it():
    file = f"{SITE}/film.mp4"
    player = Player(file, 24.0, 1280, 720, True)
    found = read_page(page(player), asked(file, f"{SITE}/main/master.m3u8"), FakeFetcher(stream("main", 24), {file: 5}))
    assert len(found.videos) == 1
    assert [fmt["height"] for fmt in found.videos[0].info["formats"]] == [720, 1080, 720]


def test_a_direct_file_takes_its_size_from_the_player():
    file = f"{SITE}/film.mp4"
    found = read_page(page(Player(file, 90.0, 1280, 720, False)), asked(file), FakeFetcher({}, {file: 1234}))
    assert found.clear is not None
    fmt = found.clear.info["formats"][0]
    assert (fmt["height"], fmt["filesize"], fmt["protocol"], fmt["ext"]) == (720, 1234, "https", "mp4")
    assert parse_info(found.clear.info, DownloadOptions()).heights == [720]


def test_a_list_with_one_stream_takes_its_size_from_the_player():
    found = read_page(page(playing(24)), asked(f"{SITE}/one.m3u8"), FakeFetcher({f"{SITE}/one.m3u8": pieces(24)}))
    assert found.clear is not None and found.clear.height == 1080
    assert found.clear.info["formats"][0]["protocol"] == "m3u8_native"


def test_an_upright_video_is_named_by_its_shorter_side():
    upright = MASTER.replace("1920x1080", "1080x1920").replace("1280x720", "720x1280")
    texts = {**stream("main", 24), f"{SITE}/main/master.m3u8": upright}
    assert read_page(page(), asked(f"{SITE}/main/master.m3u8"), FakeFetcher(texts)).videos[0].height == 1080


def test_a_dash_list_gives_its_pieces():
    address = f"{SITE}/d/list.mpd"
    found = read_page(page(playing(24)), asked(address), FakeFetcher({address: DASH_LIST}))
    assert found.clear is not None and found.clear.kind == DASH
    links = [piece["url"] for piece in found.clear.info["formats"][0]["fragments"]]
    assert links[0] == f"{SITE}/d/i-v.m4s" and links[1:] == [f"{SITE}/d/c-{number:03d}.m4s" for number in range(1, 7)]


def test_live_and_locked_videos_are_left_out():
    assert not read_page(page(), asked(f"{SITE}/main/master.m3u8"), FakeFetcher(stream("main", 24, end=False))).videos
    locked = stream("main", 24, key='METHOD=SAMPLE-AES,URI="skd://x",KEYFORMAT="com.apple.streamingkeydelivery"')
    assert read_page(page(), asked(f"{SITE}/main/master.m3u8"), FakeFetcher(locked)).protected
    address = f"{SITE}/list.mpd"
    drm = DASH_LIST.replace("<Representation", '<ContentProtection schemeIdUri="urn:x"/><Representation', 1)
    assert read_page(page(), asked(address), FakeFetcher({address: drm})).protected
    dynamic = DASH_LIST.replace('type="static"', 'type="dynamic"')
    assert not read_page(page(), asked(address), FakeFetcher({address: dynamic})).videos


@pytest.mark.parametrize(("key", "locked"), [
    ("METHOD=NONE", False), ('METHOD=AES-128,URI="k.bin"', False), ('METHOD=AES-128,URI="k",KEYFORMAT="identity"', False),
    ('METHOD=SAMPLE-AES,URI="k"', True), ('METHOD=AES-128,URI="k",KEYFORMAT="com.widevine"', True)])
def test_a_plain_key_is_no_copy_protection(key, locked):
    assert is_protected(f"#EXTM3U\n#EXT-X-KEY:{key}\n") is locked


def test_a_list_that_cant_be_read_is_left_out():
    found = read_page(page(), asked(f"{SITE}/gone.m3u8", f"{SITE}/web.m3u8"), FakeFetcher({f"{SITE}/web.m3u8": "<html>"}))
    assert not found.videos and not found.protected


# ── The session that goes with a video ───────────────────────────────────────

def test_a_download_gets_the_pages_headers_and_only_its_servers_cookies():
    cookies = (Cookie("session", "ok", "site.test", "/", True), Cookie("wide", 'a "b"; c', ".test"),
               Cookie("bank", "secret", "bank.example"), Cookie("old", "x", "site.test", expires=1.0))
    found = read_page(page(cookies=cookies), asked(f"{SITE}/main/master.m3u8"), FakeFetcher(stream("main", 24)))
    for fmt in found.videos[0].info["formats"]:
        assert fmt["http_headers"] == {"User-Agent": AGENT, "Referer": PAGE, "Origin": SITE}
        assert fmt["cookies"].startswith("session=ok; Domain=site.test; Path=/; Secure; wide=")
        assert "bank" not in fmt["cookies"] and "old" not in fmt["cookies"]


def test_a_private_pages_video_names_no_page_and_has_a_made_up_id():
    requests, fetch = asked(f"{SITE}/main/master.m3u8"), FakeFetcher(stream("main", 24))
    normal = [read_page(page(), requests, fetch).videos[0].info for _ in range(2)]
    private = [read_page(page(private=True), requests, fetch).videos[0].info for _ in range(2)]
    assert normal[0]["id"] == normal[1]["id"] and normal[0]["webpage_url"] == PAGE
    assert private[0]["id"] != private[1]["id"] and "webpage_url" not in private[0]


def test_the_session_reaches_the_server_it_belongs_to(monkeypatch):
    from gfgmd.core import page_media

    seen = {}

    def open_url(request, timeout, https_only=True, redirects=None, cookies=None):
        cookies.add_cookie_header(request)
        seen[request.full_url] = (request.get_header("Cookie"), request.get_header("User-agent"), https_only)
        raise OSError

    monkeypatch.setattr(page_media.web, "open_url", open_url)
    cookies = (Cookie("session", "ok", "localhost"), Cookie("wide", "1", ".site.test"))
    local = SessionFetcher(page(cookies=cookies, address="http://localhost:8931/watch"))
    assert local.text("http://localhost:8931/m.m3u8", "", "") is None
    assert SessionFetcher(page(cookies=cookies)).size("https://cdn.site.test/a.mp4", "", "") == 0
    assert seen == {"http://localhost:8931/m.m3u8": ("session=ok", AGENT, False),
                    "https://cdn.site.test/a.mp4": ("wide=1", AGENT, True)}


@pytest.mark.parametrize(("address", "title"), [
    (f"{SITE}/files/Harbour%20at%20dawn.mp4", "Harbour at dawn"),
    (f"{SITE}/watch/7", "site.test"),
    (f"{SITE}/", "site.test"),
])
def test_a_page_without_a_title_is_named_by_its_file_or_site(address, title):
    file = f"{SITE}/film.mp4"
    untitled = Page(address, "", AGENT, False, "", (Player(file, 24.0, 1280, 720, True),), ())
    assert read_page(untitled, asked(file), FakeFetcher({}, {file: 5})).videos[0].info["title"] == title


def test_another_page_forgets_the_last_ones_requests_but_a_file_opened_by_itself():
    requests = asked(f"{SITE}/old.m3u8", f"{SITE}/film.mp4")
    requests.clear(keep=f"{SITE}/film.mp4")
    assert [request.address for request in requests] == [f"{SITE}/film.mp4"]
    requests.clear()
    assert len(requests) == 0


def test_a_link_read_in_incognito_keeps_no_page():
    info = nameless({"id": "watch-7", "title": "A film", "webpage_url": PAGE, "original_url": PAGE, "display_id": "7",
                     "description": PAGE, "uploader_url": PAGE, "formats": [{"url": f"{SITE}/film.mp4"}]})
    assert PAGE not in json.dumps(info) and info["id"] != "watch-7"
    assert info["title"] == "A film" and info["formats"] == [{"url": f"{SITE}/film.mp4"}]


def test_the_lists_a_page_names_are_read_as_its_player_would():
    """Another server's list is asked for with the page's site as its origin; anything else a page says is dropped."""
    told = json.dumps({"seconds": 54, "named": ["https://site.test/a.m3u8", "https://cdn.test/b.mpd", "https://cdn.test/c.mp4", 5]})
    lists, seconds = read_named(["nonsense", "[]", told], "https://site.test/watch/8")
    assert seconds == 54 and [(item.address, item.kind, item.referer, item.origin) for item in lists] == [
        ("https://site.test/a.m3u8", "hls", "https://site.test/", ""),
        ("https://cdn.test/b.mpd", "dash", "https://site.test/", "https://site.test")]


@pytest.mark.parametrize(("lengths", "seconds", "player", "asked", "chosen"), [
    ((30, 600), 600, 0, (), 600),  # the page says how long its video is
    ((30, 600), 0, 600, (), 600),  # or its player does
    ((30, 600), 300, 0, (), None),  # none is that long
    ((30, 600), 0, 0, (30,), 600),  # an advert's list is asked for first
    ((400, 600), 0, 0, (600,), 600), ((400, 600), 0, 0, (), None),  # two could be it
    ((30,), 0, 0, (30,), None),  # an advert's, or a trailer's
])
def test_the_video_of_a_page_opened_only_to_read_it(lengths, seconds, player, asked, chosen):
    videos = [PageVideo({}, "hls", length, 1080, address=str(length)) for length in lengths]
    videos.append(PageVideo({}, "file", 600, 480, address="file"))
    video = linked_video(PageMedia(videos), [Player(duration=player)], seconds, frozenset(map(str, asked)))
    assert (video.duration if video else None) == chosen
