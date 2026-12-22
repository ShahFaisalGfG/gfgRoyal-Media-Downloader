"""One video of a list: paused, put first, or tried again while the list downloads."""

import threading
from pathlib import Path

import pytest

from gfgmd.core.command import first_links, items_first, items_hold
from gfgmd.core.jobs import ItemControls, JobExecutor
from tests.core.test_jobs import TOOLS, make_spec


@pytest.mark.parametrize("items, number, held", [
    ("", 7, True), ("1:5,8", 3, True), ("1:5,8", 8, True), ("1:5,8", 6, False), ("2::3", 5, True),
    ("2::3", 6, False), ("3:9:3", 9, True), ("3:9:3", 12, False), ("4-6", 5, True), ("-2:", 5, False),
])
def test_a_choice_of_videos_says_which_numbers_it_takes(items, number, held):
    assert items_hold(items, number) is held


def test_videos_put_first_lead_the_choice_once():
    assert items_first("", [4]) == "4,1:"
    assert items_first("1:5,8", [8, 3, 8, 6]) == "8,3,1:5,8"  # 6 isn't chosen; 8 once
    assert items_first("2::3", [4]) == "2::3"  # another run's video (Videos at once)
    assert items_first("1:5", []) == "1:5"
    assert first_links(["a", "b", "c"], ["c", "x", "c"]) == ("c", "a", "b")


class Runs:
    """A stand-in yt-dlp: each run returns its (code, stopped); a run given `None` waits for its stop."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.commands: list[list[str]] = []
        self.started = threading.Event()

    def __call__(self, command, on_line, stop):
        self.commands.append(command)
        outcome = self.outcomes.pop(0)
        self.started.set()
        if outcome is None:
            assert stop.wait(10)
            return 1, True
        return outcome


def value(command: list[str], flag: str) -> str:
    return command[command.index(flag) + 1] if flag in command else ""


def test_pausing_or_putting_a_video_first_starts_the_list_again_at_once(tmp_path: Path):
    controls = ItemControls()
    runs = Runs(None, (0, False))
    executor = JobExecutor(make_spec(tmp_path, "ok", kind="playlist"), lambda: TOOLS, runner=runs,
                           controls=lambda: controls)
    done: list = []
    worker = threading.Thread(target=lambda: done.append(executor.run(sleep=lambda _seconds: False)))
    worker.start()
    assert runs.started.wait(10)
    controls = ItemControls(held=("held1",), first=(4,))
    executor.replan(restart=True, number=4)
    worker.join(20)
    assert done and done[0].state == "done" and executor.retries == 0  # no try counted
    first, second = runs.commands
    assert value(first, "--playlist-items") == "" and "id!=held1" not in value(first, "--match-filters")
    assert value(second, "--playlist-items") == "4,1:" and "id!=held1" in value(second, "--match-filters")


def test_a_resumed_or_retried_video_gets_one_more_run_before_the_list_ends(tmp_path: Path):
    asked = [ItemControls(), ItemControls(retry=("bad",))]
    spec = make_spec(tmp_path, "ok", kind="playlist", skip_ids=("bad",))
    runs = Runs((0, False), (0, False))
    executor = JobExecutor(spec, lambda: TOOLS, runner=runs, controls=lambda: asked.pop(0) if asked else ItemControls())
    original = runs.__call__

    def first_run_then_ask(command, on_line, stop):
        if not runs.commands:
            executor.replan(restart=False)  # resumed while the run goes on
        return original(command, on_line, stop)

    executor._runner = first_run_then_ask
    assert executor.run(sleep=lambda _seconds: False).state == "done"
    first, second = runs.commands
    assert "id!=bad" in value(first, "--match-filters") and "id!=bad" not in value(second, "--match-filters")


def test_another_runs_video_leaves_this_run_alone(tmp_path: Path):
    spec = make_spec(tmp_path, "ok", kind="playlist")
    executor = JobExecutor(spec.__class__(**{**spec.__dict__, "options": spec.options.with_changes(items="2::3")}),
                           lambda: TOOLS)
    executor.replan(restart=True, number=4)
    assert not executor._restarting() and not executor._more_asked()
    executor.replan(restart=True, number=5)
    assert executor._restarting() and executor._more_asked()
