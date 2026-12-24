"""The details links were read with, kept for their downloads."""

from gfgmd.core.details import KEEP_LINKS, KEEP_SECONDS, DetailsStore, can_start
from gfgmd.core.options import DownloadOptions

INFO = {"id": "a", "formats": [{"format_id": "18"}]}


def test_details_are_kept_for_a_while_by_link_and_account() -> None:
    now = [0.0]
    store = DetailsStore(lambda: now[0])
    store.keep(("https://a.test/1", 0), INFO)
    assert store.get(("https://a.test/1", 0)) is INFO and store.get(("https://a.test/1", 7)) is None
    now[0] = KEEP_SECONDS + 1
    assert store.get(("https://a.test/1", 0)) is None
    store.keep(("https://a.test/1", 0), INFO)
    store.forget(("https://a.test/1", 0))
    assert store.get(("https://a.test/1", 0)) is None


def test_the_oldest_details_go_first_and_lists_are_left_out() -> None:
    store = DetailsStore()
    store.keep(("list", 0), {"_type": "playlist", "entries": []})
    for number in range(KEEP_LINKS + 1):
        store.keep((str(number), 0), INFO)
    assert store.get(("list", 0)) is None and store.get(("0", 0)) is None and store.get(("1", 0)) is INFO


def test_only_a_finished_video_downloaded_whole_starts_from_its_details() -> None:
    assert can_start(INFO, DownloadOptions()) and can_start({**INFO, "live_status": "was_live"}, DownloadOptions())
    for changed in ({"is_live": True}, {"live_status": "is_upcoming"}, {"_type": "playlist"}, {"formats": []}):
        assert not can_start({**INFO, **changed}, DownloadOptions())
    for options in (DownloadOptions(items="1"), DownloadOptions(live_from_start=True), DownloadOptions(wait_for_video=True)):
        assert not can_start(INFO, options)
