# blocker_setup.py - put the ad and tracker blockers into one browser's profile, set up as Preferences say
#
# The profile keeps its extensions, so most starts find everything in place; a file beside it records what was
# put there. Settings are given to each blocker on a page of its own, in a view that is never seen.

from __future__ import annotations

import json
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer

from gfgmd.core.blockers import Blocker
from gfgmd.services.webview2 import Browser, WebView, WebViewError, WebViewEvents
from gfgmd.utils.logging import write_log

RECORD = "blockers.json"
_LIMIT_MS = 240_000
# How many times each wait is as long as the first try's: a slow PC needs far more for a first start.
_PATIENCE = (1, 3, 6)

# Both scripts return in any case: '' when the extension's worker isn't there, which in a new profile happens.
# `patience` is defined around them.

# uBlock blocks everywhere but on the allowed sites, with its usual strength.
_SET_UBLOCK = """(async () => {
  const none = %s;
  const wait = time => new Promise(done => setTimeout(done, time));
  const runs = async () => (await navigator.serviceWorker.getRegistrations()).some(one => one.active?.state === 'activated');
  for (let turn = 0; !await runs(); turn++) {
    if (turn === 15 * patience) return '';
    await wait(200);
  }
  const kept = await Promise.race([wait(8000 * patience), chrome.runtime.sendMessage({ what: 'setFilteringModeDetails',
    modes: { none, basic: [], optimal: ['all-urls'], complete: [] } })]);
  if (!kept) return '';
  return none.every(site => kept.none.includes(site)) && kept.none.length === none.length ? 'kept' : '';
})()"""
# Ghostery leaves ads to uBlock, keeps its reports, its pages, and its notices over pages to itself (a notice that
# was shown often enough doesn't come again), and pauses on the allowed sites. It
# writes its settings itself while it starts, so they are given again until they have stayed.
_SET_GHOSTERY = """(async () => {
  const paused = Object.fromEntries(%s.map(site => [site, { revokeAt: 0 }]));
  const wanted = { blockAds: false, blockTrackers: true, blockAnnoyances: true, feedback: false, sync: false,
    wtmSerpReport: false, pauseAssistant: false, onboarding: true };
  const notifications = Object.fromEntries(['youtube-ads', 'youtube-wall', 'youtube-share', 'pin-it', 'review']
    .map(id => [id, { id, shown: 1000, lastShownAt: Date.UTC(2100, 0) }]));
  const sites = value => Object.keys(value || {}).sort().join();
  const wait = time => new Promise(done => setTimeout(done, time));
  for (let turn = 0, stayed = 0; turn < 40 * patience; turn++) {
    const { options = {}, optionsVersion, notifications: shown = {} } = await Promise.race([wait(2000 * patience).then(() => ({})),
      chrome.storage.local.get(['options', 'optionsVersion', 'notifications'])]);
    if (sites(options.paused) === sites(paused) && Object.keys(notifications).every(id => shown[id]?.shown >= 1000)
        && Object.keys(wanted).every(name => options[name] === wanted[name])) {
      if (++stayed > 2) return 'kept';
    } else if (optionsVersion) {
      stayed = 0;
      await chrome.storage.local.set({ options: { ...options, ...wanted, paused }, notifications, youtube: { visits: 0, wall: false } });
      chrome.runtime.sendMessage({ action: 'updateOptions' }).catch(() => 0); // an answer may never come
    }
    await wait(100);
  }
  return '';
})()"""
# Each blocker's own page, and the script that gives it the allowed sites.
_SETTINGS = {"ublock": ("dashboard.html", _SET_UBLOCK), "ghostery": ("pages/settings/index.html", _SET_GHOSTERY)}


@dataclass(frozen=True)
class Wanted:
    """How a browser is to block: with which blockers, whether at all, and where not."""

    blockers: tuple[Blocker, ...]
    on: bool
    allowed: tuple[str, ...]


@dataclass(frozen=True)
class Outcome:
    """What came of it: whether both blockers work, and those the browser refused to load."""

    working: bool
    refused: tuple[str, ...] = ()


# A step waits for the answer of what it starts: it yields a function that is given the callback.
_Step = Callable[[Callable[..., None]], Any]
_Work = Generator[_Step, Any, Outcome]


def has_blockers(profile: Path) -> bool:
    """Whether a profile had both blockers set up, in whatever versions: the next start of them is a quick one."""
    record = _read_record(profile / RECORD)
    return record.keys() == _SETTINGS.keys() and all(entry["set"] for entry in record.values())


def holds(profile: Path, blockers: tuple[Blocker, ...]) -> bool:
    """Whether a profile has just these versions of the blockers."""
    record = _read_record(profile / RECORD)
    return bool(record) and {name: entry["folder"] for name, entry in record.items()} == {
        blocker.name: str(blocker.folder) for blocker in blockers}


def blocks_as(profile: Path, wanted: Wanted) -> bool:
    """Whether a profile has these versions, set up as wanted: a browser starts with them at once."""
    record = _read_record(profile / RECORD)
    return holds(profile, wanted.blockers) and all(
        entry["on"] == wanted.on and entry["set"] == _settings(name, wanted.allowed) for name, entry in record.items())


def _settings(blocker: str, allowed: tuple[str, ...]) -> str:
    """The script that gives a blocker its settings, which also tells one set of them from another."""
    return _SETTINGS[blocker][1] % json.dumps(sorted(allowed))


def _read_record(path: Path) -> dict[str, dict[str, Any]]:
    """What was put in a profile, by the blockers' names; nothing when that can't be told."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(record, dict):
        return {}
    return {name: entry for name, entry in record.items()
            if isinstance(entry, dict) and {"folder", "id", "on", "set"} <= entry.keys()}


class BlockerSetup(QObject):
    """The blockers of one running browser. apply() can be called again at any time; the last call counts."""

    def __init__(self, browser: Browser, window: int, profile: Path, finished: Callable[[Outcome], None],
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._browser = browser
        self._window = window
        self._path = profile / RECORD
        self._finished = finished
        self._view: WebView | None = None
        self._loaded: Callable[..., None] | None = None
        self._work: _Work | None = None
        self._next: Wanted | None = None
        self._stopped = False
        self._limit = QTimer(self)
        self._limit.setSingleShot(True)
        self._limit.setInterval(_LIMIT_MS)
        self._limit.timeout.connect(self._took_too_long)

    def apply(self, wanted: Wanted) -> None:
        """Bring the browser's blockers to what is wanted; `finished` tells the outcome."""
        self._next = wanted
        if self._work is None and not self._stopped:
            self._begin()

    def forget_settings(self) -> None:
        """The profile's data was cleared: the blockers are set up anew by the next apply()."""
        record = self._read()
        for entry in record.values():
            entry["set"] = ""
        self._write(record)

    def stop(self) -> None:
        """The browser is closing."""
        self._stopped = True
        self._end_work()

    # ── One step after another ────────────────────────────────────────────

    def _begin(self) -> None:
        wanted, self._next = self._next, None
        if wanted is None:
            return
        self._work = self._bring_to(wanted)
        self._limit.start()
        self._go_on(self._work)

    def _go_on(self, work: _Work, *answer: Any) -> None:
        """Take the work to its next step, outside of the browser's event that brought the answer."""
        def step() -> None:
            if work is not self._work:
                return
            try:
                start = work.send(answer[0] if answer else None)
                start(lambda *told: self._go_on(work, *told))
            except StopIteration as end:
                self._end(end.value)
            except (WebViewError, OSError, ValueError) as error:
                write_log(f"The ad blockers couldn't be set up: {type(error).__name__}: {error}", "critical")
                self._end(Outcome(False))

        QTimer.singleShot(0, self, step)

    def _took_too_long(self) -> None:
        write_log("The ad blockers didn't answer in time", "critical")
        self._end(Outcome(False))

    def _end(self, outcome: Outcome) -> None:
        self._end_work()
        if self._next is not None:
            self._begin()
        else:
            self._finished(outcome)

    def _end_work(self) -> None:
        self._limit.stop()
        self._work = self._loaded = None
        view, self._view = self._view, None
        if view is not None:
            view.close()

    # ── What is done ──────────────────────────────────────────────────────

    def _bring_to(self, wanted: Wanted) -> _Work:
        record = self._read()
        if not wanted.on and not any(entry["on"] for entry in record.values()):
            return Outcome(True)
        problem = yield self._open_view
        view = self._view
        if problem or view is None:
            raise WebViewError(problem)
        present = yield view.extensions
        folders = {blocker.name: str(blocker.folder) for blocker in wanted.blockers}
        for name, entry in list(record.items()):
            if entry["id"] in present and entry["folder"] == folders.get(name):
                continue
            if entry["id"] in present:
                yield lambda done, old=entry["id"]: view.remove_extension(old, done)
            del record[name]
            self._write(record)
        if not wanted.on:
            for entry in record.values():
                yield lambda done, old=entry["id"]: view.enable_extension(old, False, done)
                entry["on"] = False
            self._write(record)
            return Outcome(True)
        refused, working = [], True
        for blocker in wanted.blockers:
            entry = record.get(blocker.name)
            if entry is None:
                added = yield lambda done, folder=blocker.folder: view.add_extension(folder, done)
                if not added:
                    refused.append(blocker.name)
                    continue
                entry = record[blocker.name] = {"folder": str(blocker.folder), "id": added, "on": True, "set": ""}
            elif not entry["on"]:
                yield lambda done, old=entry["id"]: view.enable_extension(old, True, done)
                entry["on"] = True
            self._write(record)
            settings = _settings(blocker.name, wanted.allowed)
            if entry["set"] != settings:
                if (yield from self._settle(view, entry["id"], _SETTINGS[blocker.name][0], settings)):
                    entry["set"] = settings
                    self._write(record)
                else:
                    write_log(f"{blocker.label} didn't take its settings", "critical")
                    working = False
        return Outcome(working and not refused and len(wanted.blockers) == len(_SETTINGS), tuple(refused))

    def _settle(self, view: WebView, extension: str, page: str, settings: str) -> Generator[_Step, Any, bool]:
        """Run the settings script on the extension's page. One whose worker didn't start is switched off and on."""
        for turn, patience in enumerate(_PATIENCE):
            if turn:
                yield lambda done: self._load("about:blank", done)
                yield lambda done: view.enable_extension(extension, False, done)
                yield lambda done: view.enable_extension(extension, True, done)
            yield lambda done: self._load(f"chrome-extension://{extension}/{page}", done)
            script = f"{{ const patience = {patience}; {settings} }}"
            if (yield lambda done, script=script: view.evaluate(script, done)) == "kept":
                return True
        return False

    def _open_view(self, done: Callable[..., None]) -> None:
        """A view that is never seen; done("" once it is there, or why it can't be)."""
        self._view = self._browser.open(self._window, WebViewEvents(
            ready=lambda: done(""), failed=done, finished=lambda _ok: self._page_loaded()))
        self._view.set_visible(False)

    def _load(self, address: str, done: Callable[..., None]) -> None:
        self._loaded = done
        assert self._view is not None
        self._view.navigate(address)

    def _page_loaded(self) -> None:
        loaded, self._loaded = self._loaded, None
        if loaded is not None:
            loaded()

    # ── What was put in the profile ───────────────────────────────────────

    def _read(self) -> dict[str, dict[str, Any]]:
        return _read_record(self._path)

    def _write(self, record: dict[str, dict[str, Any]]) -> None:
        self._path.write_text(json.dumps(record), encoding="utf-8")
