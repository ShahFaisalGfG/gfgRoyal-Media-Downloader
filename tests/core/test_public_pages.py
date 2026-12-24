"""Videos read from what their sites serve to everyone, through a stand-in for the web (no site is contacted)."""

import json

import pytest

from gfgmd.core import vimeo
from gfgmd.core.analyze import AnalyzeError, parse_info
from gfgmd.core.public_pages import read_public
from gfgmd.core.sources import canonical_url, source_from_url
from gfgmd.core.stream_lists import hls_formats, mpd_formats, mpd_seconds

MPD = """<MPD mediaPresentationDuration="PT1M20.5S"><Period>
<AdaptationSet><Representation id="v2" bandwidth="800000" codecs="avc1.4d401f" width="1280" height="720" frameRate="30">
<BaseURL>DASH_720.mp4?a=1&amp;b=2</BaseURL></Representation>
<Representation id="v1" bandwidth="400000" width="640" height="360"><BaseURL>DASH_360.mp4</BaseURL></Representation></AdaptationSet>
<AdaptationSet><Representation id="a1" bandwidth="128000" codecs="mp4a.40.2"><BaseURL>DASH_AUDIO_128.mp4</BaseURL></Representation>
<Representation id="bad" bandwidth="1"><BaseURL>http://plain.test/x.mp4</BaseURL></Representation></AdaptationSet>
</Period></MPD>"""

MASTER = """#EXTM3U
#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="subs",NAME="English",LANGUAGE="en",URI="../sub.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio-high",NAME="English",LANGUAGE="en",URI="../a.m3u8?st=audio"

#EXT-X-STREAM-INF:BANDWIDTH=3063040,AVERAGE-BANDWIDTH=2400000,RESOLUTION=1280x720,CODECS="avc1.64001F,mp4a.40.2",AUDIO="audio-high"
../v720.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,CODECS="avc1.64001F,mp4a.40.2",AUDIO="audio-high"
../v360.m3u8"""

CONFIG = {
    "video": {"id": 76979871, "title": 'A } " { b', "duration": 60, "share_url": "https://vimeo.com/76979871",
              "thumbnail_url": "https://i.vimeocdn.com/1.jpg", "owner": {"name": "Vimeo"}},
    "request": {"files": {"hls": {"default_cdn": "b", "cdns": {"a": {"url": "https://a.test/m.m3u8"},
                                                               "b": {"avc_url": "https://b.test/x/y/m.m3u8"}}}},
                "text_tracks": [{"lang": "en", "url": "https://captions.vimeo.com/1.vtt"}]},
}


class FakePages:
    """The web, as a table of pages; every file is 5000 bytes, and an address not in it is refused."""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages
        self.asked: list[str] = []

    def text(self, url: str) -> str | None:
        self.asked.append(url)
        return self.pages.get(url)

    def size(self, url: str) -> int:
        return 5000


def read(url: str, pages: FakePages):
    source = source_from_url(url)
    return read_public(source, canonical_url(source, url), pages)


def player_page(config: dict) -> str:
    return f"<script>window.playerConfig = {json.dumps(config)}; var after = {{}};</script>"


def test_a_dash_list_gives_each_stream_as_a_file() -> None:
    formats = mpd_formats(MPD, "https://v.redd.it/abc/DASHPlaylist.mpd")
    assert mpd_seconds(MPD) == 80.5 and [fmt["format_id"] for fmt in formats] == ["v2", "v1", "a1"]
    assert formats[0]["url"] == "https://v.redd.it/abc/DASH_720.mp4?a=1&b=2"
    assert (formats[0]["height"], formats[0]["acodec"], formats[2]["vcodec"]) == (720, "none", "none")
    assert formats[0]["filesize_approx"] == 800000 * 80.5 / 8


def test_an_hls_list_keeps_sound_apart() -> None:
    sound, large, small = hls_formats(MASTER, "https://b.test/x/y/m.m3u8", 60)
    assert (sound["url"], large["url"]) == ("https://b.test/x/a.m3u8?st=audio", "https://b.test/x/v720.m3u8")
    assert (sound["vcodec"], large["acodec"], small["height"]) == ("none", "none", 360)
    assert large["filesize_approx"] == 18_000_000


def test_a_video_on_reddits_own_server_is_read_without_an_account() -> None:
    pages = FakePages({"https://v.redd.it/abc/DASHPlaylist.mpd": MPD})
    info = read("https://v.redd.it/abc", pages)
    assert info is not None and info["webpage_url"] == "https://v.redd.it/abc"
    result = parse_info(info)
    assert (result.heights, result.height_sizes[720], result.duration) == ([720, 360], 10000, 80.5)


def test_what_cannot_be_read_is_left_to_yt_dlp() -> None:
    """A Reddit post is never asked for, and a refused list, an unknown page, and no connection fall through."""
    pages = FakePages({})
    assert read("https://www.reddit.com/r/aww/comments/90bu6w/a_cool_dog/", pages) is None and pages.asked == []
    assert read("https://www.youtube.com/watch?v=aaaaaaaaaaa", pages) is None and pages.asked == []
    assert read("https://v.redd.it/abc", pages) is None
    assert read("https://vimeo.com/76979871", pages) is None
    assert read("https://vimeo.com/staff", pages) is None

    class Offline(FakePages):
        def text(self, url: str) -> str | None:
            raise OSError("no connection")
    assert read("https://vimeo.com/76979871", Offline({})) is None


@pytest.mark.parametrize(("url", "player"), [
    ("https://vimeo.com/76979871", "https://player.vimeo.com/video/76979871"),
    ("http://vimeo.com/channels/keypeele/75629013", "https://player.vimeo.com/video/75629013"),
    ("https://vimeo.com/393756517/0a1b2c", "https://player.vimeo.com/video/393756517?h=0a1b2c"),
    ("https://player.vimeo.com/video/393756517?h=0a1b2c", "https://player.vimeo.com/video/393756517?h=0a1b2c"),
    ("https://vimeo.com/staff", ""),
])
def test_a_vimeo_videos_player_is_found_by_number_and_key(url: str, player: str) -> None:
    assert vimeo.player_url(url) == player


def test_a_vimeo_video_is_read_from_its_player() -> None:
    pages = FakePages({"https://player.vimeo.com/video/76979871": player_page(CONFIG), "https://b.test/x/y/m.m3u8": MASTER})
    info = read("https://vimeo.com/76979871", pages)
    assert info is not None
    result = parse_info(info)
    assert (result.title, result.uploader, result.heights) == ('A } " { b', "Vimeo", [720, 360])
    assert result.height_sizes[720] == 18_000_000 and result.subtitle_langs == ["en"]


def test_vimeos_plain_files_are_taken_when_they_cover_every_quality() -> None:
    def files(*heights: int) -> dict:
        listed = [{"url": f"https://p.test/{height}.mp4", "height": height, "quality": f"{height}p"} for height in heights]
        request = {**CONFIG["request"], "files": {**CONFIG["request"]["files"], "progressive": listed}}
        return {**CONFIG, "request": request}

    for heights, protocol in (((720, 360), "https"), ((360,), "m3u8_native")):
        info = read("https://vimeo.com/76979871", FakePages({
            "https://player.vimeo.com/video/76979871": player_page(files(*heights)), "https://b.test/x/y/m.m3u8": MASTER}))
        assert info is not None and {fmt["protocol"] for fmt in info["formats"]} == {protocol}


def test_a_copy_protected_vimeo_video_says_so() -> None:
    protected = {**CONFIG, "request": {**CONFIG["request"], "drm": {"cdms": {"widevine": {}}}}}
    with pytest.raises(AnalyzeError) as refused:
        read("https://vimeo.com/76979871", FakePages({"https://player.vimeo.com/video/76979871": player_page(protected)}))
    assert refused.value.failure.category.key == "drm"


def test_a_player_page_cut_short_is_no_video() -> None:
    assert vimeo.player_config("<html>Sorry</html>") is None
    assert vimeo.player_config(player_page(CONFIG)[:120]) is None
    assert vimeo.video_details(CONFIG, []) is None and vimeo.streams_url({}) == ""
