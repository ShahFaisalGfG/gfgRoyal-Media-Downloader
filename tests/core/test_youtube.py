"""A YouTube video's qualities and a playlist's videos from YouTube's own pages, through an injected
fetcher (no site is contacted)."""

import json
import threading
from typing import Any

import pytest

from gfgmd.core.options import DownloadOptions
from gfgmd.core.sources import source_from_url
from gfgmd.core.youtube import LIST_MAX_PAGES, LIST_URL, open_list_id, page_video_id, read_list, read_video

ID = "aaaaaaaaaaa"
VIDEO = source_from_url(f"https://www.youtube.com/watch?v={ID}")
LIST = source_from_url("https://www.youtube.com/playlist?list=PL123")
OPTIONS = DownloadOptions(max_height=0)


# ── One video ─────────────────────────────────────────────────────────────

def video_format(width: int, height: int, size: int | None) -> dict[str, Any]:
    return {"mimeType": 'video/mp4; codecs="avc1.640028"', "width": width, "height": height, "bitrate": 800_000,
            "approxDurationMs": "100000", **({"contentLength": str(size)} if size else {})}


def page(**changes: Any) -> str:
    """The page of a 1080p video with one audio track, whose description holds what could end it early."""
    data = {
        "playabilityStatus": {"status": "OK"},
        "videoDetails": {"videoId": ID, "title": "Clip", "author": "Channel", "lengthSeconds": "100",
                         "shortDescription": 'a } " { b</script>',
                         "thumbnail": {"thumbnails": [{"url": "https://i.ytimg.com/vi/x/hq.jpg", "width": 480, "height": 360}]}},
        "streamingData": {"adaptiveFormats": [
            video_format(1920, 1080, 50_000_000), video_format(1280, 720, None),
            {"mimeType": 'audio/mp4; codecs="mp4a.40.2"', "contentLength": "2000000", "approxDurationMs": "100000"},
            {"mimeType": "text/vtt"}, "odd"]},
        **changes,
    }
    return f"<html><script>var ytInitialPlayerResponse = {json.dumps(data)};var meta = {{}};</script></html>"


DETAILS = {"videoId": ID, "title": "Clip", "lengthSeconds": "100"}


def test_a_videos_page_lists_its_qualities_and_sizes() -> None:
    asked: list[tuple[str, Any]] = []

    def get(url: str, body: Any) -> str:
        asked.append((url, body))
        return page()

    result = read_video(VIDEO, OPTIONS, get)
    assert result is not None and asked == [(f"https://www.youtube.com/watch?v={ID}&hl=en", None)]
    assert (result.kind, result.title, result.uploader, result.duration) == ("video", "Clip", "Channel", 100.0)
    assert result.heights == [1080, 720] and result.thumbnail.startswith("https://")
    # 1080p's own size and the audio's; 720p's size comes from its bitrate and length.
    assert result.height_sizes == {1080: 52_000_000, 720: 12_000_000}


@pytest.mark.parametrize("text", [
    page(playabilityStatus={"status": "LOGIN_REQUIRED"}), page(videoDetails={**DETAILS, "videoId": "other"}),
    page(videoDetails={**DETAILS, "isLive": True}), page(videoDetails=None), page(streamingData={}), page(streamingData=[]),
    "<html>Before you continue</html>", page()[:200], "",
])
def test_anything_but_a_plain_page_is_left_to_yt_dlp(text: str) -> None:
    assert read_video(VIDEO, OPTIONS, lambda _url, _body: text) is None


def test_only_youtubes_videos_are_read() -> None:
    assert page_video_id(VIDEO) == ID
    for url in ("https://www.youtube.com/playlist?list=PLtest123", "https://www.youtube.com/@name", "https://vimeo.com/76979871"):
        assert page_video_id(source_from_url(url)) == ""


# ── A playlist ────────────────────────────────────────────────────────────

def video(video_id: str, title: str, length: str, kind: str = "VIDEO") -> dict[str, Any]:
    return {"lockupViewModel": {
        "contentId": video_id, "contentType": f"LOCKUP_CONTENT_TYPE_{kind}",
        "metadata": {"lockupMetadataViewModel": {"title": {"content": title}}},
        "contentImage": {"thumbnailViewModel": {"overlays": [
            {"thumbnailBottomOverlayViewModel": {"badges": [{"thumbnailBadgeViewModel": {"text": length}}]}},
            {"thumbnailHoverOverlayToggleActionsViewModel": {}}]}}}}


def more(token: str) -> dict[str, Any]:
    return {"continuationItemViewModel": {"continuationCommand": {"innertubeCommand": {"continuationCommand": {"token": token}}}}}


def first(*items: Any) -> dict[str, Any]:
    owner = {"avatarStack": {"avatarStackViewModel": {"text": {"content": "by Singer"}}}}
    return {
        "contents": {"twoColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"content": {"sectionListRenderer": {
            "contents": [{"itemSectionRenderer": {"contents": list(items)}}, more("recommended")]}}}}]}},
        "metadata": {"playlistMetadataRenderer": {"title": "Road trip"}},
        "header": {"pageHeaderRenderer": {"content": {"pageHeaderViewModel": {"metadata": {"contentMetadataViewModel": {
            "metadataRows": [{"metadataParts": [owner]}]}}}}}},
        "microformat": {"microformatDataRenderer": {"thumbnail": {"thumbnails": [
            {"url": "https://i.ytimg.com/a.jpg", "width": 480, "height": 270}]}}},
    }


def later(*items: Any) -> dict[str, Any]:
    return {"onResponseReceivedActions": [{"appendContinuationItemsAction": {"continuationItems": list(items)}}]}


def test_every_pages_videos_keep_their_places() -> None:
    asked: list[dict[str, Any]] = []
    answers = [first(video("aaaaaaaaaaa", "One", "3:55"), video("bbbbbbbbbbb", "Two", "1:02:03"), more("page-2")),
               later(video("ccccccccccc", "Three", "LIVE"))]

    def post(url: str, body: Any) -> str:
        assert url == LIST_URL
        asked.append(body)
        return json.dumps(answers[len(asked) - 1])

    result = read_list(LIST, OPTIONS, post)
    assert result is not None and result.kind == "playlist" and result.selectable
    assert (result.title, result.uploader, result.thumbnail) == ("Road trip", "Singer", "https://i.ytimg.com/a.jpg")
    assert [(e.index, e.title, e.duration) for e in result.entries] == [(1, "One", 235.0), (2, "Two", 3723.0), (3, "Three", 0.0)]
    assert result.entries[2].url == "https://www.youtube.com/watch?v=ccccccccccc" and result.entries[2].thumbnail
    # Unavailable videos are asked for, so the numbers are yt-dlp's.
    assert (asked[0]["browseId"], asked[0]["params"]) == ("VLPL123", "wgYCCAA=") and asked[1]["continuation"] == "page-2"


KNOWN = video("aaaaaaaaaaa", "One", "3:55")


@pytest.mark.parametrize("answers", [
    [first(KNOWN, {"messageRenderer": {}})],  # another kind of item
    [first(KNOWN, video("PL9", "List", "", kind="PLAYLIST"))],  # a list inside the list
    [first(video("", "One", "3:55"))],  # no ID
    [first()], [{"alerts": []}], [[]], [None],  # empty, private, or not an answer
    [first(KNOWN, more("page-2")), {}],  # a later page that isn't one
])
def test_a_list_with_anything_unfamiliar_is_left_to_yt_dlp(answers: list[Any]) -> None:
    sent = iter(answers)
    assert read_list(LIST, OPTIONS, lambda _url, _body: json.dumps(next(sent))) is None


def test_a_list_that_fails_stops_or_never_ends_is_left_to_yt_dlp() -> None:
    def offline(_url: str, _body: Any) -> str:
        raise OSError("offline")
    assert read_list(LIST, OPTIONS, offline) is None
    stop = threading.Event()
    stop.set()
    assert read_list(LIST, OPTIONS, lambda _url, _body: json.dumps(first(KNOWN)), stop) is None
    pages = []

    def endless(_url: str, _body: Any) -> str:
        pages.append(1)
        return json.dumps(later(KNOWN, more("next")) if len(pages) > 1 else first(KNOWN, more("next")))
    assert read_list(LIST, OPTIONS, endless) is None and len(pages) <= LIST_MAX_PAGES + 1


def test_only_open_lists_are_read() -> None:
    def list_id(name: str) -> str:
        return open_list_id(source_from_url(f"https://www.youtube.com/playlist?list={name}"))
    for name in ("PLabc_-1", "OLAK5uy_abc", "UUabc"):
        assert list_id(name) == name
    for name in ("WL", "LL", "RDdQw4w9WgXcQ", "RDCLAK5uy_abc"):
        assert list_id(name) == ""
    assert open_list_id(VIDEO) == ""
