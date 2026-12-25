"""The speed dial: the sites it starts with, and where a site keeps its icon."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

START_PAGES: tuple[tuple[str, str], ...] = (
    ("YouTube", "https://www.youtube.com/"),
    ("YouTube Music", "https://music.youtube.com/"),
    ("Facebook", "https://www.facebook.com/"),
    ("Instagram", "https://www.instagram.com/"),
    ("TikTok", "https://www.tiktok.com/"),
    ("X", "https://x.com/"),
    ("Reddit", "https://www.reddit.com/"),
    ("Vimeo", "https://vimeo.com/"),
    ("Dailymotion", "https://www.dailymotion.com/"),
    ("SoundCloud", "https://soundcloud.com/"),
    ("Twitch", "https://www.twitch.tv/"),
)

# An icon this wide or wider is sharp on a tile.
_SHARP = 96
_MAX_ICONS = 5
_LINK_TAG = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
_ATTRIBUTE = re.compile(r"""([a-z-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.IGNORECASE)
_ICON_SIZE = re.compile(r"(\d+)x\d+", re.IGNORECASE)


def icon_links(html: str, page: str) -> list[str]:
    """The icons the page at `page` names in its `html`, the best for a tile first, then where one is by custom."""
    named: list[tuple[str, int]] = []
    for tag in _LINK_TAG.findall(html):
        told = {name.lower(): double or single or bare for name, double, single, bare in _ATTRIBUTE.findall(tag)}
        rel = told.get("rel", "").lower().split(" ")
        apple = any(word.startswith("apple-touch-icon") for word in rel)
        address = _joined(page, told.get("href", "").strip().replace("&amp;", "&"))
        drawing = "svg" in told.get("type", "").lower() or urlsplit(address).path.lower().endswith(".svg")
        if not (apple or "icon" in rel) or drawing or not address.startswith("https://"):
            continue
        size = _ICON_SIZE.search(told.get("sizes", ""))
        named.append((address, int(size.group(1)) if size else 180 if apple else 32))
    sharp = sorted((icon for icon in named if icon[1] >= _SHARP), key=lambda icon: icon[1])
    small = sorted((icon for icon in named if icon[1] < _SHARP), key=lambda icon: -icon[1])
    found = [address for address, _ in sharp]
    found.append(_joined(page, "/apple-touch-icon.png"))
    found.extend(address for address, _ in small)
    found.append(_joined(page, "/favicon.ico"))
    return list(dict.fromkeys(found))[:_MAX_ICONS]


def _joined(page: str, href: str) -> str:
    try:
        return urljoin(page, href) if href else ""
    except ValueError:
        return ""
