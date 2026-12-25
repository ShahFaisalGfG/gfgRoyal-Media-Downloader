# format.py - human-readable sizes, speeds, and durations (stdlib only)

from __future__ import annotations

_UNITS = ("B", "KB", "MB", "GB", "TB")


def format_bytes(size: float) -> str:
    """A byte count in binary units with one decimal above KB: 1536 -> "1.5 KB"."""
    value = float(max(size, 0))
    for unit in _UNITS:
        if value < 1024 or unit == _UNITS[-1]:
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def format_received(done: float, total: float, approx: bool = False) -> str:
    """How much of a download is in: "130.0 of 180.0 MB" when both share a unit, else "820.0 KB of 1.2 GB";
    "~" before a total that is an estimate, and "130.0 MB downloaded" when there is none (0)."""
    received = format_bytes(done)
    if not total:
        return f"{received} downloaded"
    whole = format_bytes(total)
    number, _, unit = received.rpartition(" ")
    return f"{number if whole.endswith(f' {unit}') else received} of {'~' if approx else ''}{whole}"


def format_size(size: float) -> str:
    """A saved file's size as a list shows it: one decimal under 10 of a unit, none above, so sizes
    line up at a glance ("8.4 MB", "312 MB", "1.4 GB")."""
    value = float(max(size, 0))
    for unit in _UNITS:
        if value < 1024 or unit == _UNITS[-1]:
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}" if value < 10 else f"{value:.0f} {unit}"
        value /= 1024
    return f"{value:.0f} TB"


def file_facts(kind: str, label: str, height: int, duration: float, size: int, subtitles: bool = False,
               lyrics: bool = False) -> list[dict[str, str]]:
    """A saved file at a glance, each fact with the icon a row draws beside it: its kind and format
    with a video's quality ("MP4 720p"), its length, its size, and CC or Lyrics when it has them.
    What isn't known is left out."""
    facts: list[dict[str, str]] = []
    quality = f" {height}p" if kind == "video" and height > 0 else ""
    if label or quality:
        facts.append({"icon": {"audio": "audio", "photo": "photo"}.get(kind, "video"), "text": (label + quality).strip(),
                      "tip": "File type" + (" and quality" if quality else "")})
    if duration > 0:
        facts.append({"icon": "clock", "text": format_duration(duration), "tip": "Length"})
    if size > 0:
        facts.append({"icon": "", "text": format_size(size), "tip": "Size"})
    if subtitles and kind == "video":
        # The subtitles icon is itself a "CC" box, so it stands alone.
        facts.append({"icon": "subtitles", "text": "", "tip": "Has subtitles"})
    if lyrics and kind == "audio":
        facts.append({"icon": "lyrics", "text": "Lyrics", "tip": "Has lyrics"})
    return facts


def format_duration(seconds: float) -> str:
    """Seconds as m:ss or h:mm:ss: 75 -> "1:15", 3725 -> "1:02:05"."""
    total = int(max(seconds, 0))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_views(count: int) -> str:
    """A view count as people read it: 950 -> "950 views", 12_400 -> "12K views", 3_200_000 -> "3.2M views"."""
    if count < 1:
        return ""
    for limit, unit in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if count >= limit:
            value = count / limit
            text = f"{value:.1f}".rstrip("0").rstrip(".") if value < 10 else f"{value:.0f}"
            return f"{text}{unit} views"
    return "1 view" if count == 1 else f"{count} views"


def media_noun(kind: str, count: int = 1) -> str:
    """What to call downloaded media: "song" for audio, "picture" for photos, "video" otherwise, plural
    unless count is 1."""
    noun = {"audio": "song", "photo": "picture"}.get(kind, "video")
    return noun if count == 1 else noun + "s"


def count_media(count: int, kind: str) -> str:
    """A count of songs or videos: (1, "audio") -> "1 song", (8, "video") -> "8 videos"."""
    return f"{count} {media_noun(kind, count)}"


def about_time(seconds: float) -> str:
    """A rough length in words: "a few seconds", "about 40 seconds", "about 3 minutes", "about 1 hour 20 minutes".

    Plain words instead of "1:15", which reads as either minutes or hours.
    """
    total = int(max(seconds, 0))
    if total < 10:
        return "a few seconds"
    if total < 60:
        return f"about {round(total / 10) * 10} seconds"
    if total < 3600:
        minutes = max(1, round(total / 60))
        if minutes == 60:
            return "about 1 hour"
        return f"about {minutes} minute{'s' if minutes != 1 else ''}"
    hours, rest = divmod(total, 3600)
    minutes = round(rest / 300) * 5  # to the nearest 5 minutes
    if minutes == 60:
        hours, minutes = hours + 1, 0
    text = f"about {hours} hour{'s' if hours != 1 else ''}"
    if minutes and hours < 10:
        text += f" {minutes} minutes"
    return text


def format_time_left(seconds: float) -> str:
    """How long a download has left, as a part of its own: "About 3 minutes left"."""
    text = about_time(seconds)
    return f"{text[:1].upper()}{text[1:]} left"


def format_wait(seconds: float) -> str:
    """When something happens next: "in 20 seconds", "in 2 minutes", "in about 1 hour"."""
    total = max(int(seconds), 1)
    if total < 60:
        return f"in {total} second{'s' if total != 1 else ''}"
    if total < 3600:
        minutes = max(1, round(total / 60))
        return f"in {minutes} minute{'s' if minutes != 1 else ''}"
    return "in " + about_time(total)
