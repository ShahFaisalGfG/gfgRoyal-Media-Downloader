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


def test_mirror_uses_the_browser_playlist_instead_of_the_fallback_video():
    url = "https://allxh.blog/videos/example-xh123"
    playlist = "https://video.cdnsolutions.media/master.m3u8?a=1&b=2"
    page = (
        '<meta content="An &amp; example" property="og:title">'
        '<link as="fetch" href="https://video.cdnsolutions.media/master.m3u8?a=1&amp;b=2" rel="preload">'
        '<link rel="preload" as="fetch" href="https://example.test/ads.m3u8">'
        '<noscript><video src="https://video.cdnsolutions.media/480p.mp4"></video></noscript>'
    )
    master = (
        "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=2500000,RESOLUTION=1920x1080\n1080.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=750000,RESOLUTION=854x480\n480.m3u8\n"
    )
    pages = FakePages({url: page, playlist: master})
    info = read(url, pages)
    assert info is not None and pages.asked == [url, playlist]
    result = parse_info(info)
    assert result.title == "An & example" and result.heights == [1080, 480]
    assert info["formats"][0]["url"] == "https://video.cdnsolutions.media/1080.m3u8"
    assert info["http_headers"]["Referer"] == url


def test_mirror_leaves_missing_or_encrypted_playlists_to_the_normal_extractor():
    url = "https://xhopen.com/videos/example-xh123"
    address = "https://video.cdnsolutions.media/master.m3u8"
    page = f'<link rel=preload as=fetch href="{address}">'
    protected = ('#EXTM3U\n#EXT-X-SESSION-KEY:METHOD=SAMPLE-AES,URI="key"\n'
                 '#EXT-X-STREAM-INF:BANDWIDTH=2300000,RESOLUTION=1920x1080\n1080.m3u8')
    assert read(url, FakePages({url: page, address: protected})) is None
    assert read(url, FakePages({url: page})) is None
    other = "https://unrelated.test/videos/example-xh123"
    pages = FakePages({other: page, address: protected})
    assert read(other, pages) is None and pages.asked == []


def player_page(config: dict) -> str:
    return f"<script>window.playerConfig = {json.dumps(config)}; var after = {{}};</script>"


def test_a_dash_list_gives_each_stream_as_a_file() -> None:
    formats = mpd_formats(MPD, "https://v.redd.it/abc/DASHPlaylist.mpd")
    assert mpd_seconds(MPD) == 80.5 and [fmt["format_id"] for fmt in formats] == ["v2", "v1", "a1"]
    assert formats[0]["url"] == "https://v.redd.it/abc/DASH_720.mp4?a=1&b=2"
    assert (formats[0]["height"], formats[0]["acodec"], formats[2]["vcodec"]) == (720, "none", "none")
    assert formats[0]["filesize_approx"] == 800000 * 80.5 / 8


def test_a_dash_list_can_come_in_numbered_or_timed_pieces():
    listed = """<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" mediaPresentationDuration="PT10S"><BaseURL>v/</BaseURL>
<Period><AdaptationSet mimeType="video/mp4"><SegmentTemplate timescale="10" initialization="$RepresentationID$/i.mp4" media="$RepresentationID$/$Time$-$Bandwidth$.m4s">
<SegmentTimeline><S t="0" d="40" r="1"/><S d="20" r="-1"/></SegmentTimeline></SegmentTemplate>
<Representation id="hd" bandwidth="800" width="1920" height="1080" frameRate="30000/1001"/></AdaptationSet>
<AdaptationSet contentType="audio" lang="en"><Representation id="a" bandwidth="64000"><SegmentList><Initialization sourceURL="a0"/>
<SegmentURL media="a1"/><SegmentURL media="a2"/></SegmentList></Representation></AdaptationSet>
<AdaptationSet contentType="text"><Representation id="t"><BaseURL>sub.vtt</BaseURL></Representation></AdaptationSet></Period></MPD>"""
    video, sound = mpd_formats(listed, "https://a.test/x/list.mpd")
    base = "https://a.test/x/v"
    assert [piece["url"] for piece in video["fragments"]] == [
        f"{base}/hd/i.mp4", f"{base}/hd/0-800.m4s", f"{base}/hd/40-800.m4s", f"{base}/hd/80-800.m4s"]
    assert (video["height"], round(video["fps"], 2), video["protocol"]) == (1080, 29.97, "http_dash_segments")
    assert [piece["url"] for piece in sound["fragments"]] == [f"{base}/a0", f"{base}/a1", f"{base}/a2"]
    assert (sound["vcodec"], sound["language"]) == ("none", "en")


def test_a_dash_list_in_two_periods_is_one_stream_and_a_broken_one_is_none():
    period = """<Period><BaseURL>{0}/</BaseURL><AdaptationSet><Representation id="v" height="720" width="1280"><SegmentList>
<SegmentURL media="1"/><SegmentURL media="2"/></SegmentList></Representation></AdaptationSet></Period>"""
    listed = f"<MPD>{period.format('p1')}{period.format('p2')}</MPD>"
    (video,) = mpd_formats(listed, "https://a.test/list.mpd")
    assert [piece["url"][15:] for piece in video["fragments"]] == ["p1/1", "p1/2", "p2/1", "p2/2"]
    assert mpd_formats("<MPD><Period>", "https://a.test/list.mpd") == []
    assert mpd_formats("<!DOCTYPE x [<!ENTITY a 'b'>]><MPD/>", "https://a.test/list.mpd") == []


def test_a_list_read_over_http_may_name_http_streams_and_one_over_https_may_not():
    listed = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=9000\nhttp://a.test/v.m3u8"
    assert hls_formats(listed, "http://a.test/m.m3u8", 0) == []  # no resolution given
    (stream,) = hls_formats(listed, "http://a.test/m.m3u8", 0, unsized=True)
    assert (stream["url"], stream["format_id"], stream["height"]) == ("http://a.test/v.m3u8", "hls-9", None)
    assert hls_formats(listed, "https://a.test/m.m3u8", 0, unsized=True) == []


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
