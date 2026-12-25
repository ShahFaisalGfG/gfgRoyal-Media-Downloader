"""The speed dial: which of a site's icons is asked for first."""

import pytest

from gfgmd.core.speed_dial import START_PAGES, icon_links

SITE = "https://site.test"


@pytest.mark.parametrize(("html", "page", "links"), [
    ("", f"{SITE}/watch", [f"{SITE}/apple-touch-icon.png", f"{SITE}/favicon.ico"]),
    ('<link rel="icon" sizes="32x32" href="/32.png"><link rel="icon" sizes="192x192" href="/192.png">'
     '<link rel="apple-touch-icon" href="/apple.png">', SITE + "/",
     [f"{SITE}/apple.png", f"{SITE}/192.png", f"{SITE}/apple-touch-icon.png", f"{SITE}/32.png", f"{SITE}/favicon.ico"]),
    ("<LINK REL='shortcut icon' HREF='//cdn.test/i.ico?a=1&amp;b=2'>", f"{SITE}/a/b",
     [f"{SITE}/apple-touch-icon.png", "https://cdn.test/i.ico?a=1&b=2", f"{SITE}/favicon.ico"]),
    ('<link rel=icon type=image/svg+xml href=/i.svg><link rel="mask-icon" href="/mask.png"><link rel="icon" href="http://site.test/plain.png">',
     SITE + "/", [f"{SITE}/apple-touch-icon.png", f"{SITE}/favicon.ico"]),
    ('<link rel="icon" href="icon.png" sizes="any">', f"{SITE}/a/b.html",
     [f"{SITE}/apple-touch-icon.png", f"{SITE}/a/icon.png", f"{SITE}/favicon.ico"]),
])
def test_a_sites_icons_come_best_first(html: str, page: str, links: list[str]) -> None:
    assert icon_links(html, page) == links


def test_the_first_sites_are_whole_addresses() -> None:
    assert all(title and address.startswith("https://") and address.endswith("/") for title, address in START_PAGES)
