# queue_rows.py - the Downloads list's rows: one per download, one per video of an open playlist, and one
# per gfgLock vault with downloads, which stands for them until the vault is unlocked
#
# Pure functions from stored jobs, their items, and live progress to the values QML shows, kept apart
# from the queue's running logic. Every row carries every role (blank where it doesn't apply), since
# QML reads them by name whichever row it draws.

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from gfgmd.core.naming import format_label
from gfgmd.core.progress import PHASE_DOWNLOAD, PHASE_POST, PHASE_WAIT, Snapshot
from gfgmd.core.sources import shown_address
from gfgmd.core.store import PRIVATE_ORIGIN
from gfgmd.services.thumbnails import saved_file
from gfgmd.utils.format import (about_time, file_facts, format_bytes, format_duration, format_received, format_time_left,
                                media_noun)
from gfgmd.utils.helpers import DOT
from gfgmd.utils.paths import file_url

ROLES = ("rowKey", "rowType", "jobId", "itemId", "number", "title", "url", "site", "kind", "thumbnail", "jobState",
         "entryState", "statusText", "progress", "detail", "itemText", "message", "action", "folder", "lastFile",
         "canPause", "canResume", "canRetry", "canRedownload", "entryCount", "savedCount", "expanded", "format",
         "videosAtOnce", "canVideosAtOnce", "facts", "duration", "canMoveUp", "canMoveDown", "canFirst",
         "canPauseItem", "canResumeItem", "canFirstItem", "canRetryItem", "deleted", "vaultId", "inVault")
BLANK: dict[str, Any] = {
    "rowKey": "", "rowType": "job", "jobId": 0, "itemId": "", "number": 0, "title": "", "url": "", "site": "",
    "kind": "video", "thumbnail": "", "jobState": "", "entryState": "", "statusText": "", "progress": 0.0,
    "detail": "", "itemText": "", "message": "", "action": "", "folder": "", "lastFile": "", "canPause": False,
    "canResume": False, "canRetry": False, "canRedownload": False, "entryCount": 0, "savedCount": 0,
    "expanded": False, "format": "", "videosAtOnce": 1, "canVideosAtOnce": False, "facts": [], "duration": "",
    "canMoveUp": False, "canMoveDown": False, "canFirst": False, "canPauseItem": False, "canResumeItem": False,
    "canFirstItem": False, "canRetryItem": False, "deleted": False, "vaultId": "", "inVault": False,
}
# The Downloads list shows what is happening first: what downloads (or finishes up) now, then what
# failed, tries again soon, or needs a sign-in, then what waits its turn (paused ones included), then
# what has ended. Each group keeps the queue's own order, so the waiting ones show the order they start in.
JOB_GROUPS = {"running": 0, "retry_wait": 1, "failed": 1, "needs_auth": 1, "queued": 2, "scheduled": 2,
              "waiting_live": 2, "paused": 2, "done": 3, "cancelled": 3}
# A playlist's videos the same way: the ones downloading, then the ones that couldn't download, wait
# for another try, or were skipped, then the ones still to come (paused ones too), then the ones saved
# (here or before). Each group keeps the playlist's order, and every video keeps its number in it.
ENTRY_GROUPS = {"active": 0, "failed": 1, "deferred": 1, "skipped": 1, "pending": 2, "held": 2, "done": 3,
                "archived": 3}
WAITING_GROUP = 2
# Links that are lists whatever they hold; a page of another kind counts as one once it lists more
# than one video. Their videos can download several at once (core/lanes.py).
_LIST_KINDS = ("playlist", "channel", "profile")
# Jobs still to finish: their waiting videos say "Waiting"; once a job has ended they say "Not downloaded".
ACTIVE = ("queued", "scheduled", "waiting_live", "running", "paused", "retry_wait", "needs_auth")
# Item states that count as finished for a playlist's progress.
FINISHED_ITEMS = ("done", "archived", "skipped")
STATE_TEXT = {
    "queued": "Waiting to start", "scheduled": "Scheduled", "waiting_live": "Waiting for the stream to start",
    "running": "Starting", "paused": "Paused", "retry_wait": "Trying again soon", "needs_auth": "Sign-in needed",
    "failed": "Failed", "done": "Done", "cancelled": "Cancelled",
}
# What a vault's Pause, Resume, and Try again act on, by the state of its downloads.
PAUSABLE = ("queued", "scheduled", "waiting_live", "running", "retry_wait")
RESUMABLE = ("paused",)
TROUBLED = ("failed", "needs_auth")
# A download whose files are no longer where they were saved.
DELETED = "Deleted"
_ENTRY_TEXT = {
    "done": "Saved", "archived": "Downloaded before", "skipped": "Skipped", "failed": "Couldn't download",
    "deferred": "Waiting for its server", "held": "Paused",
}


def job_group(state: str) -> int:
    """Where a download in `state` sits in the Downloads list (see JOB_GROUPS)."""
    return JOB_GROUPS.get(state, WAITING_GROUP)


def jobs_by_group(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Downloads in the list's order: by group, each group in queue order (the sort is stable)."""
    return sorted(jobs, key=lambda job: job_group(str(job["state"])))


def entries_by_group(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A playlist's video rows in the list's order: by group, each group in playlist order."""
    return sorted(rows, key=lambda row: ENTRY_GROUPS.get(str(row["entryState"]), WAITING_GROUP))


def item_controls(job: dict[str, Any]) -> tuple[bool, bool]:
    """Whether a download's videos can each be paused, resumed, and tried again, and whether one can be
    put first. A list of videos or songs can (yt-dlp leaves a video out by its ID); Spotify's songs,
    pictures, and an audio extraction can't. Putting first counts on the video's number in its
    playlist, or on its own link in a list of links, so a channel, whose numbers count its tabs,
    can't."""
    kind = json.loads(job["options_json"]).get("kind", "video")
    controllable = not job.get("input_path") and kind != "photo" and job.get("site") != "spotify"
    return controllable, controllable and (bool(job.get("batch")) or job.get("source_kind") == "playlist")


def job_key(job_id: int) -> str:
    """The list key of a download's row."""
    return f"j{job_id}"


def entry_key(job_id: int, item_id: str) -> str:
    """The list key of one video's row under its playlist."""
    return f"e{job_id}:{item_id}"


def kind_of(options: dict[str, Any]) -> str:
    """"audio", "video", or "live" (a stream recorded as it plays) for a job's options."""
    if options.get("live_from_start") or options.get("wait_for_video"):
        return "live"
    return str(options.get("kind", "video"))


def running_values(snap: Snapshot) -> dict[str, Any]:
    """What one downloading video shows: its step, its progress (-1: unknown), and sizes, speed, and time left."""
    parts: list[str] = []
    stage = snap.stage
    if snap.stage == "Saved":
        progress = 1.0
    elif snap.is_live or snap.phase == PHASE_WAIT or not snap.phase:
        progress = -1.0
        if snap.phase == PHASE_WAIT and snap.wait_seconds >= 0 and snap.stage.startswith("Waiting for the stream"):
            stage = f"{snap.stage} ({about_time(snap.wait_seconds)})"
    elif snap.phase == PHASE_POST:
        progress = snap.convert_fraction if snap.convert_fraction >= 0 else -1.0
        if snap.convert_fraction >= 0:
            parts.append(f"{int(snap.convert_fraction * 100)}%")
        if snap.downloaded:
            parts.append(format_received(snap.downloaded, 0))
    else:
        moving = snap.downloaded > 0 or snap.total > 0 or snap.item_fraction > 0
        progress = snap.item_fraction if moving and stage != "Connection trouble, trying again" else -1.0
        if snap.size_guessed:
            pass
        elif snap.total or snap.downloaded:
            parts.append(format_received(snap.downloaded, snap.total, snap.size_approx))
        if snap.speed:
            parts.append(f"{format_bytes(int(snap.speed))}/s")
    if snap.eta >= 0 and not snap.is_live and snap.phase in (PHASE_DOWNLOAD, PHASE_POST):
        parts.append(format_time_left(snap.eta))
    if snap.phase == PHASE_WAIT and snap.reason:
        parts.append(snap.reason)
    return {"statusText": stage, "progress": progress, "detail": DOT.join(parts)}


def collection_values(snap: Snapshot, counts: dict[str, int], total: int, kind: str,
                      numbers: list[int]) -> dict[str, Any]:
    """What a downloading playlist shows: its step, which videos ("Video 4 of 97", or "Videos 4, 5, 6
    of 97" with Videos at once), how many are saved, and steady progress.

    Progress counts the videos finished in any attempt, so a restart doesn't send the bar back.
    """
    finished = sum(counts.get(state, 0) for state in FINISHED_ITEMS)
    current = sum(_moving(lane) for lane in snap.lanes or [snap])
    progress = min((finished + current) / total, 1.0) if total else (-1.0 if snap.phase == PHASE_WAIT else snap.overall)
    parts: list[str] = []
    saved = counts.get("done", 0)
    if saved:
        parts.append(f"{saved} saved")
    if snap.speed and snap.phase == PHASE_DOWNLOAD:
        parts.append(f"{format_bytes(int(snap.speed))}/s")
    if snap.phase == PHASE_WAIT and snap.reason:
        parts.append(snap.reason)
    item = ""
    if numbers and total and snap.phase != PHASE_WAIT:
        noun = media_noun(kind if kind == "audio" else "video", len(numbers)).capitalize()
        item = f"{noun} {', '.join(str(number) for number in sorted(numbers))} of {total}"
    return {"statusText": snap.stage, "progress": progress, "detail": DOT.join(parts), "itemText": item}


def _moving(snap: Snapshot) -> float:
    """How far one run's current video is: its download, or its conversion."""
    if snap.phase == PHASE_DOWNLOAD:
        return snap.item_fraction
    if snap.phase == PHASE_POST and snap.convert_fraction >= 0:
        return snap.convert_fraction
    return 0.0


def videos_at_once_values(job: dict[str, Any], options: dict[str, Any], total: int) -> dict[str, Any]:
    """A download's Videos at once, and whether it can be changed: a list still to finish, of videos
    or songs (not a Spotify list, whose songs are found first, nor pictures)."""
    is_list = job["source_kind"] in _LIST_KINDS or total > 1
    changeable = (is_list and not job["input_path"] and options.get("kind") != "photo" and job["site"] != "spotify"
                  and job["state"] not in ("done", "cancelled"))
    return {"videosAtOnce": int(options.get("videos_at_once") or 1), "canVideosAtOnce": changeable}


def record_facts(record: dict[str, Any]) -> list[dict[str, str]]:
    """A saved file's facts from its library record: kind and format, length, size, CC, lyrics."""
    return file_facts(str(record.get("kind") or "video"), format_label(str(record.get("filepath") or "")),
                      int(record.get("height") or 0), float(record.get("duration") or 0), int(record.get("size") or 0),
                      bool(record.get("subtitles")), bool(record.get("lyrics")))


def saved_picture(record: dict[str, Any]) -> str:
    """The address of a saved file's own small picture, which the cache keeps when the file is deleted."""
    return saved_file(str(record["filepath"]), str(record["kind"]), record["finished"])


def untitled(url: str, reading: bool) -> str:
    """What a download is called until its title is known: its link, so that one that failed can be told apart."""
    return "Reading the link..." if reading else shown_address(url)


def job_row(job: dict[str, Any], site_label: str, last_file: str, counts: dict[str, int], expanded: bool,
            noun_kind: str, record: dict[str, Any] | None = None) -> dict[str, Any]:
    """One download's row as stored (a running one gets its live values on top). A finished download
    of one file shows that file's facts (`record`, its library record) and its length on the thumbnail."""
    options = json.loads(job["options_json"])
    state = job["state"]
    detail = job["message"] or site_label
    if state in ("scheduled", "waiting_live") and job["not_before"]:
        detail = "Starts " + datetime.fromtimestamp(job["not_before"]).strftime("%A at %H:%M")
    total = int(job["items_total"] or 0)
    total = total if total > 1 else 0  # a list of one is that one video
    finished = sum(counts.get(name, 0) for name in FINISHED_ITEMS)
    # A private download keeps nothing to start again from once it has ended.
    private = job["origin"] == PRIVATE_ORIGIN
    # Without a picture from its site, a download shows its file's own. One kept from others isn't cached.
    picture = job["thumbnail"]
    if not picture and record and not private and not options.get("vault"):
        picture = saved_picture(record)
    elif not picture and options.get("kind") == "photo":
        picture = file_url(last_file)
    if state == "done":
        progress = 1.0
    else:
        progress = finished / total if total else 0.0
    return {
        **BLANK,
        "rowKey": job_key(job["id"]), "rowType": "job", "jobId": job["id"], "title": job["title"] or untitled(job["url"], state in ("queued", "running")),
        "url": job["url"], "site": site_label, "kind": kind_of(options),
        "thumbnail": picture,
        "jobState": state, "statusText": STATE_TEXT.get(state, ""), "progress": progress, "detail": detail,
        "message": job["message"], "action": job["action"], "folder": job["output_root"],
        "lastFile": last_file,
        "canPause": state in PAUSABLE,
        "canResume": state == "paused" or state == "cancelled" and not private,
        # A finished download can only gain from Try again when something in it was skipped.
        "canRetry": not private and state in ("failed", "needs_auth")
        or (state == "done" and (counts.get("skipped", 0) > 0 or job["skip_ids_json"] not in ("", "[]"))),
        "canRedownload": state == "done" and bool(job["url"]) and not private,
        "entryCount": total, "savedCount": counts.get("done", 0), "expanded": expanded and total > 0,
        "format": format_label(last_file, options),
        "itemText": "" if not total or state == "done" else f"{finished} of {total} {media_noun(noun_kind, total)}",
        "facts": record_facts(record) if record and state == "done" and not total else [],
        "duration": format_duration(float(record.get("duration") or 0))
        if record and not total and record.get("duration") else "",
    }


def vault_key(vault: str) -> str:
    """The list key of a vault's row."""
    return f"v{vault}"


def vault_row(vault: str, name: str, jobs: list[dict[str, Any]], saved: int, fractions: dict[int, float],
              left_behind: int, speed: float, is_open: bool) -> dict[str, Any]:
    """A vault's row, above its downloads once it `is_open` and in their place until then. It says how far they
    are together, and never what they are.

    `saved` counts the downloads that are in the vault already and off the list, `fractions` tells how far each
    one is, and `left_behind` counts the finished ones whose files the vault didn't take.
    """
    states = [str(job["state"]) for job in jobs]
    counted = [job for job in jobs if job["state"] != "cancelled"]
    total = saved + len(counted)
    progress = (saved + sum(fractions.get(job["id"], 0.0) for job in counted)) / total if total else 0.0
    troubled = left_behind + sum(state in TROUBLED for state in states)
    if "running" in states or "retry_wait" in states:
        state, status = "running", "Downloading"
    elif any(state in PAUSABLE for state in states):
        state, status = "queued", "Waiting"
    elif "paused" in states:
        state, status = "paused", "Paused"
    elif troubled:
        state, status = "failed", "Not finished"
    elif counted:
        state, status = "running", "Saving to the vault"
    else:
        state, status = "cancelled", "Cancelled"
    parts = [f"{int(progress * 100)}%"] if counted else []
    if speed > 0:
        parts.append(f"{format_bytes(int(speed))}/s")
    if troubled:
        parts.append(f"{troubled} need{'s' if troubled == 1 else ''} attention")
    return {
        **BLANK, "rowKey": vault_key(vault), "rowType": "vault", "vaultId": vault, "title": name, "jobState": state,
        "statusText": status, "progress": progress, "detail": DOT.join(parts), "expanded": is_open,
        "itemText": f"{saved} of {total} saved" if total > 1 else "", "entryCount": len(jobs), "savedCount": saved,
        "canPause": any(state in PAUSABLE for state in states), "canResume": any(state in RESUMABLE for state in states),
        "canRetry": any(state in TROUBLED for state in states),
    }


def entry_row(job: dict[str, Any], item: dict[str, Any], number: int, kind: str, record: dict[str, Any] | None,
              snap: Snapshot | None) -> dict[str, Any]:
    """One video of a playlist, under its download's row: its length on the thumbnail, and once saved,
    the file's facts (`record`, its library record) in place of a bare "Saved"."""
    state = str(item["state"])
    active = job["state"] in ACTIVE
    file = str(record["filepath"]) if record else ""
    saved = state in ("done", "archived")
    deleted = saved and bool(record and record.get("missing"))
    length = float((record or {}).get("duration") or item.get("duration") or 0)
    row = {
        **BLANK,
        "rowKey": entry_key(job["id"], item["item_id"]), "rowType": "entry", "jobId": job["id"],
        # A video its list named by link only shows its ID until its title is read (see core.describe).
        "itemId": item["item_id"], "number": number, "title": item["title"] or item["item_id"] or "Untitled",
        "url": item["url"], "kind": kind, "jobState": job["state"],
        "thumbnail": item["thumbnail"] or (saved_picture(record) if record else ""),
        "entryState": state, "lastFile": "" if deleted else file, "deleted": deleted,
        "canRedownload": saved and bool(item["url"]),
        "format": format_label(file, json.loads(job["options_json"])) if file else "",
        "duration": format_duration(length) if length else "",
    }
    # Its own button: Pause while it downloads or waits, Resume once paused, Download first while it
    # waits (or wasn't downloaded), and Try again once it couldn't download.
    controllable, firstable = item_controls(job)
    if snap is not None and snap.item_id == item["item_id"] and state not in ("done", "skipped", "held"):
        row.update(running_values(snap))
        row["entryState"] = "active"
        row["canPauseItem"] = controllable
        return row
    row["canPauseItem"] = controllable and active and state == "pending"
    row["canFirstItem"] = firstable and state == "pending"
    row["canResumeItem"] = controllable and state == "held"
    row["canRetryItem"] = controllable and state in ("failed", "skipped", "deferred")
    if state == "pending":
        row["statusText"] = "Waiting" if active else "Not downloaded"
    else:
        row["statusText"] = DELETED if deleted else _ENTRY_TEXT.get(state, "")
        row["progress"] = 1.0 if saved else 0.0
        if saved and record:
            row["facts"] = record_facts(record)
        if state == "deferred":
            row["detail"] = "It gets another try after the rest" if active else ""
        elif state in ("skipped", "failed"):
            row["detail"] = str(item["message"] or "")
    return row
