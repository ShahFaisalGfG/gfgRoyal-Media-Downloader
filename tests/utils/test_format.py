"""Sizes, lengths, and media nouns in plain words."""

import pytest

from gfgmd.utils.format import (about_time, count_media, file_facts, format_bytes, format_duration, format_received, format_size,
                                format_time_left, format_wait, media_noun)


def test_sizes_and_durations() -> None:
    assert format_bytes(1536) == "1.5 KB" and format_bytes(12) == "12 B"
    assert format_duration(75) == "1:15" and format_duration(3725) == "1:02:05"


def test_songs_and_videos_are_named_by_kind() -> None:
    assert media_noun("audio") == "song" and media_noun("video", 2) == "videos" and media_noun("live") == "video"
    assert count_media(1, "audio") == "1 song" and count_media(8, "video") == "8 videos"


@pytest.mark.parametrize(("seconds", "words"), [
    (3, "a few seconds"), (42, "about 40 seconds"), (75, "about 1 minute"), (200, "about 3 minutes"),
    (3590, "about 1 hour"), (4800, "about 1 hour 20 minutes"), (7200, "about 2 hours"),
    (40_000, "about 11 hours"),
])
def test_rough_lengths_in_words(seconds: float, words: str) -> None:
    assert about_time(seconds) == words


def test_time_left_and_waits() -> None:
    assert format_time_left(200) == "About 3 minutes left" and format_time_left(3) == "A few seconds left"
    assert format_wait(20) == "in 20 seconds" and format_wait(1) == "in 1 second"
    assert format_wait(130) == "in 2 minutes" and format_wait(5400) == "in about 1 hour 30 minutes"


def test_saved_sizes_line_up_without_a_needless_decimal() -> None:
    assert [format_size(size) for size in (512, 8.4 * 1024 ** 2, 312 * 1024 ** 2, 1.42 * 1024 ** 3)] ==         ["512 B", "8.4 MB", "312 MB", "1.4 GB"]


def test_a_saved_files_facts_name_what_is_known_with_their_icons() -> None:
    video = file_facts("video", "MP4", 720, 1887.0, int(1.4 * 1024 ** 3), subtitles=True, lyrics=True)
    assert [(fact["icon"], fact["text"]) for fact in video] == [
        ("video", "MP4 720p"), ("clock", "31:27"), ("", "1.4 GB"), ("subtitles", "")]  # lyrics are a song's
    song = file_facts("audio", "MP3", 0, 564.0, 22_700_000, subtitles=True, lyrics=True)
    assert [fact["text"] for fact in song] == ["MP3", "9:24", "22 MB", "Lyrics"]  # no CC on a song
    assert file_facts("photo", "", 0, 0, 0) == [] and all(fact["tip"] for fact in video + song)


def test_what_a_download_has_received_reads_plainly() -> None:
    """The whole size when it is known, marked when it is an estimate, and never a bare number without one."""
    mb = 1024 * 1024
    assert format_received(130 * mb, 180 * mb) == "130.0 of 180.0 MB"
    assert format_received(130 * mb, 180 * mb, approx=True) == "130.0 of ~180.0 MB"
    assert format_received(820 * 1024, 1.2 * 1024 * mb) == "820.0 KB of 1.2 GB"
    assert format_received(130 * mb, 0, approx=True) == "130.0 MB downloaded"
