"""Whether a file downloaded before is the one asked for now."""

from __future__ import annotations

import pytest

from gfgmd.core.options import DownloadOptions
from gfgmd.core.repeats import same_file, saved_as

VIDEO = {"kind": "video", "filepath": "C:/x/Clip (1080p).mp4", "height": 1080}
SONG = {"kind": "audio", "filepath": "C:/x/Song.mp3", "height": 0}


@pytest.mark.parametrize(("options", "made_with", "offered", "same"), [
    ({"max_height": 1080}, None, (), True),
    ({"max_height": 720}, None, (), False),
    ({"max_height": 0}, None, (), False),  # the best the link has isn't known
    ({"max_height": 0}, None, (1080, 720), True),
    ({"max_height": 0}, None, (2160, 1080), False),
    ({"max_height": 1440}, None, (2160, 1080), True),
    ({"max_height": 0}, {"max_height": 0}, (), True),
    ({"max_height": 1080, "container": "mkv"}, None, (), False),
    ({"max_height": 1080, "section_start": "0:10"}, None, (), False),
    ({"max_height": 1080}, {"max_height": 1080, "section_start": "0:10"}, (), False),
    ({"max_height": 1080, "vault": "a" * 32}, None, (), False),
    ({"kind": "audio"}, None, (), False),
])
def test_a_video_is_the_same_file(options, made_with, offered, same) -> None:
    made = DownloadOptions.from_dict(made_with) if made_with else None
    assert same_file(VIDEO, DownloadOptions.from_dict(options), made, offered) is same


def test_a_song_is_the_same_file() -> None:
    """A song's quality is known only from its own download's choices."""
    mp3 = DownloadOptions(kind="audio", audio_format="mp3", audio_quality=320)
    assert same_file(SONG, mp3, None) and same_file(SONG, mp3, mp3)
    assert not same_file(SONG, mp3, DownloadOptions(kind="audio", audio_format="mp3", audio_quality=128))
    assert not same_file(SONG, DownloadOptions(kind="audio", audio_format="flac"), None)


def test_what_the_file_is_said_to_be() -> None:
    assert saved_as(VIDEO) == "in 1080p MP4" and saved_as(SONG) == "as MP3"
