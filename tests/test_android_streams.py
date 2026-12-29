"""The Android app's yt-dlp step that picks YouTube's video server and splits plain files into pieces.

The step runs inside the phone's yt-dlp. The few yt-dlp names it uses are stood in for here, so the tests
need neither yt-dlp nor a site.
"""

import importlib.util
import io
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

PLUGIN = Path(__file__).parents[1] / "android/app/src/main/assets/ytdlp-plugin/gfgmd_streams.py"
FIRST = "rr2---sn-near-aixz.googlevideo.com"
SECOND = "rr5---sn-far7.googlevideo.com"
QUERY = "expire=1&mn=sn-near-aixz%2Csn-far7&fvip=5&mvi=2&itag=137"
MB = 1 << 20


class RequestError(Exception):
    """yt-dlp's base class for every failed request."""


class Request:
    def __init__(self, url, headers=None, extensions=None):
        self.url, self.headers, self.extensions = url, headers or {}, extensions or {}


class PostProcessor:
    def __init__(self, downloader: Any = None):
        self._downloader = downloader

    def get_param(self, name):
        return self._downloader.params.get(name)

    def to_screen(self, text):
        self._downloader.lines.append(text)

    write_debug = to_screen


def prepend_extension(filename, extension, _expected=None):
    path = Path(filename)
    return str(path.with_name(f"{path.stem}.{extension}{path.suffix}"))


class SlowBody(io.BytesIO):
    """A server that sends a block every [pause] seconds."""

    def __init__(self, data, pause):
        super().__init__(data)
        self.pause = pause

    def read(self, size=-1, /):
        time.sleep(self.pause)
        return super().read(size)


class Downloader:
    """yt-dlp's downloader: [servers] maps a host to its pause per block, or to the error it fails with."""

    def __init__(self, folder, servers, **params):
        self.folder, self.servers, self.params = folder, servers, params
        self.lines, self.asked = [], []

    def urlopen(self, request):
        host = urlsplit(request.url).hostname
        self.asked.append((host, request.headers["Range"]))
        behaviour = self.servers[host]
        if isinstance(behaviour, Exception):
            raise behaviour
        return SlowBody(b"x" * (256 << 10), behaviour)

    def prepare_filename(self, info, _kind):
        return str(self.folder / f"video.{info['ext']}")


@pytest.fixture
def streams(monkeypatch):
    """The step's module, loaded with the stand-ins."""
    names = {
        "yt_dlp": {}, "yt_dlp.networking": {"Request": Request}, "yt_dlp.networking.exceptions": {"RequestError": RequestError},
        "yt_dlp.postprocessor": {}, "yt_dlp.postprocessor.common": {"PostProcessor": PostProcessor},
        "yt_dlp.utils": {"prepend_extension": prepend_extension},
    }
    for name, members in names.items():
        module = types.ModuleType(name)
        module.__dict__.update(members)
        monkeypatch.setitem(sys.modules, name, module)
    spec = importlib.util.spec_from_file_location("gfgmd_streams", PLUGIN)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "HEAD_START", 0.05)
    return module


def plain(size: int | None = 10 * MB, itag="137", host=FIRST):
    return {"url": f"https://{host}/videoplayback?{QUERY}", "protocol": "https", "filesize": size, "format_id": itag,
            "http_headers": {"User-Agent": "Mozilla/5.0"}}


def prepared(streams, folder, servers, info, **params):
    downloader = Downloader(folder, servers, **params)
    files, result = streams.GfgmdStreamsPP(downloader).run(info)
    assert files == []
    return downloader, result


def host_of(item):
    return urlsplit(item["url"]).hostname


def test_the_second_server_is_the_one_the_address_names(streams):
    assert streams.second_server(f"https://{FIRST}/videoplayback?{QUERY}") == f"https://{SECOND}/videoplayback?{QUERY}"
    for address in (
        f"https://{FIRST}/videoplayback?mn=sn-near-aixz&fvip=5",  # one server only
        f"https://{FIRST}/videoplayback?mn=sn-near-aixz,sn-far7",  # no machine number
        f"https://{FIRST}/videoplayback?mn=a,evil.example/&fvip=5",
        f"https://cdn.example/videoplayback?{QUERY}",
        "",
    ):
        assert streams.second_server(address) == ""


def test_pieces_cover_the_file_once(streams):
    size = 2 * streams.PIECE_BYTES + 5
    ranges = [piece["url"].rsplit("&range=", 1)[1] for piece in streams.pieces("https://a/?x=1", size)]
    assert ranges == [f"0-{4 * MB - 1}", f"{4 * MB}-{8 * MB - 1}", f"{8 * MB}-{8 * MB + 4}"]


def test_a_good_first_server_keeps_the_download(streams, tmp_path, monkeypatch):
    monkeypatch.setattr(streams, "HEAD_START", 5)  # a busy PC can take longer than the short one to start a thread
    info = {"ext": "mp4", "requested_formats": [plain(), plain(3 * MB, "140")]}
    downloader, _ = prepared(streams, tmp_path, {FIRST: 0, SECOND: 0}, info)
    video, sound = info["requested_formats"]
    assert host_of(video) == host_of(sound) == FIRST
    # Both files are on one server, which is asked once, for a small sample.
    assert downloader.asked == [(FIRST, f"bytes=0-{(256 << 10) - 1}")]
    assert (video["protocol"], len(video["fragments"])) == ("http_dash_segments", 3)
    assert sound["protocol"] == "https" and "fragments" not in sound
    # The app reads the size of a split file from this line, in these words (ProgressTest.aSplitSongKeepsItsSize).
    assert [line for line in downloader.lines if "bytes" in line] == [f"137: {10 * MB} bytes, in pieces"]


@pytest.mark.parametrize("first", [RequestError("timed out"), OSError("refused"), 0.2])
def test_a_dead_or_crawling_first_server_gives_way(streams, tmp_path, first):
    info = {"ext": "mp4", "requested_formats": [plain(), plain(3 * MB, "140")]}
    began = time.monotonic()
    downloader, _ = prepared(streams, tmp_path, {FIRST: first, SECOND: 0}, info)
    assert time.monotonic() - began < 10
    assert [host_of(item) for item in info["requested_formats"]] == [SECOND, SECOND]
    assert all(urlsplit(piece["url"]).hostname == SECOND for piece in info["requested_formats"][0]["fragments"])
    assert not any("googlevideo" in line for line in downloader.lines), "addresses stay out of the log"


def test_the_first_server_stays_when_neither_answers(streams, tmp_path):
    info = {"ext": "m4a", **plain()}
    prepared(streams, tmp_path, {FIRST: RequestError(), SECOND: RequestError()}, info)
    assert host_of(info) == FIRST


def test_the_choice_does_not_wait_forever(streams, tmp_path, monkeypatch):
    monkeypatch.setattr(streams, "CHOICE_TIMEOUT", 0.2)
    release = threading.Event()
    downloader = Downloader(tmp_path, {})

    def hang(_request):
        release.wait(60)
        raise RequestError("too late")

    monkeypatch.setattr(downloader, "urlopen", hang)
    info = {"ext": "m4a", **plain()}
    began = time.monotonic()
    streams.GfgmdStreamsPP(downloader).run(info)
    release.set()
    assert time.monotonic() - began < 10
    assert host_of(info) == FIRST


def test_a_limited_or_cut_download_stays_whole(streams, tmp_path):
    for extra, params in (({}, {"ratelimit": 500_000}), ({"section_start": 5}, {}), ({"section_end": 9}, {})):
        info = {"ext": "m4a", **plain(), **extra}
        prepared(streams, tmp_path, {FIRST: RequestError(), SECOND: 0}, info, **params)
        assert (host_of(info), info["protocol"]) == (SECOND, "https")


def test_a_paused_file_goes_on_the_way_it_began(streams, tmp_path):
    servers = {FIRST: 0, SECOND: 0}
    (tmp_path / "video.f137.mp4.part").write_bytes(b"x")
    info = {"ext": "mp4", "requested_formats": [plain(), plain(itag="251")]}
    prepared(streams, tmp_path, servers, info)
    assert [item["protocol"] for item in info["requested_formats"]] == ["https", "http_dash_segments"]
    # yt-dlp keeps the piece number beside a file in pieces.
    (tmp_path / "video.f137.mp4.ytdl").write_text("{}")
    info = {"ext": "mp4", "requested_formats": [plain()]}
    prepared(streams, tmp_path, servers, info)
    assert info["requested_formats"][0]["protocol"] == "http_dash_segments"


def test_other_streams_are_left_alone(streams, tmp_path):
    untouched = [
        {**plain(host="cdn.example")},
        {**plain(), "protocol": "m3u8_native"},
        {**plain(), "is_live": True},
        {"url": None, "protocol": None},
    ]
    for item in untouched:
        info = {"ext": "mp4", **item}
        before = dict(info)
        downloader, _ = prepared(streams, tmp_path, {}, info)
        assert info == before and downloader.asked == []


def test_a_file_without_a_size_only_changes_server(streams, tmp_path):
    info = {"ext": "m4a", **plain(size=None)}
    prepared(streams, tmp_path, {FIRST: RequestError(), SECOND: 0}, info)
    assert (host_of(info), info["protocol"]) == (SECOND, "https")
