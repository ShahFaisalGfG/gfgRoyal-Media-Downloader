"""The graphics card for an Exact cut: which encoder, remembered per ffmpeg build, and the fallback."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from gfgmd.core import jobs, naming
from gfgmd.core.command import RunPaths, download_command, gpu_cut
from gfgmd.core.gpu import CACHE_NAME, ENCODERS, RECHECK_SECONDS, cut_args, find_encoder, gpu_encoder
from gfgmd.core.jobs import JobExecutor
from gfgmd.core.options import DownloadOptions
from gfgmd.core.runner import run_to_completion
from gfgmd.core.sources import source_from_url
from gfgmd.core.tools import ToolSet
from tests.core.test_jobs import TOOLS, make_spec

VIDEO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
CUT = DownloadOptions(section_start="1:05", section_end="2:10", exact_cut=True)


class Encoders:
    """A stand-in test encode: these encoders work, and every test command is kept."""

    def __init__(self, *working: str) -> None:
        self.working = working
        self.tried: list[str] = []

    def __call__(self, command: list[str]) -> bool:
        encoder = command[command.index("-c:v") + 1]
        self.tried.append(encoder)
        return encoder in self.working


def test_the_first_working_encoder_wins_in_order() -> None:
    assert find_encoder("ffmpeg", Encoders("h264_qsv", "h264_amf")) == "h264_amf"
    tried = Encoders()
    assert find_encoder("ffmpeg", tried) == ""
    assert tried.tried == ["h264_nvenc", "h264_amf", "h264_qsv"]


def test_the_answer_is_remembered_per_ffmpeg_build(tmp_path: Path) -> None:
    ffmpeg = tmp_path / "ffmpeg.exe"
    ffmpeg.write_bytes(b"build one")
    cache = tmp_path / "cache"
    first = Encoders("h264_qsv")
    assert gpu_encoder(str(ffmpeg), cache, first, now=lambda: 1000.0) == "h264_qsv"
    again = Encoders()
    assert gpu_encoder(str(ffmpeg), cache, again, now=lambda: 2000.0) == "h264_qsv" and not again.tried
    # A month on (a new driver, perhaps), it is tested again.
    later = Encoders()
    assert gpu_encoder(str(ffmpeg), cache, later, now=lambda: 1000.0 + RECHECK_SECONDS) == ""
    assert later.tried
    # A new ffmpeg build is tested again too.
    ffmpeg.write_bytes(b"build two, larger")
    updated = Encoders("h264_nvenc")
    assert gpu_encoder(str(ffmpeg), cache, updated, now=lambda: 5000.0) == "h264_nvenc"
    # A damaged note is tested over, and no ffmpeg at all needs no test.
    (cache / CACHE_NAME).write_text("{not json", encoding="utf-8")
    assert gpu_encoder(str(ffmpeg), cache, Encoders("h264_qsv"), now=lambda: 6000.0) == "h264_qsv"
    assert json.loads((cache / CACHE_NAME).read_text(encoding="utf-8"))["encoder"] == "h264_qsv"
    missing = Encoders("h264_qsv")
    assert gpu_encoder(str(tmp_path / "none.exe"), cache, missing) == "" and not missing.tried


def _command(tmp_path: Path, options: DownloadOptions, encoder: str) -> list[str]:
    paths = RunPaths(tmp_path, tmp_path / ".archives" / "a.txt", tmp_path / "job", tmp_path / "cache")
    return download_command(VIDEO, source_from_url(VIDEO), options.validate(),
                            ToolSet("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe"), paths,
                            video_encoder=encoder)


def test_only_an_exact_cut_of_a_video_into_mp4_or_mkv_uses_it(tmp_path: Path) -> None:
    cut = _command(tmp_path, CUT, "h264_qsv")
    assert cut[cut.index("--downloader-args") + 1] == "ffmpeg_o:" + " ".join(ENCODERS["h264_qsv"])
    assert gpu_cut(CUT.with_changes(container="mkv"))
    for options in (CUT.with_changes(container="webm"), CUT.with_changes(kind="audio"),
                    CUT.with_changes(exact_cut=False), DownloadOptions(exact_cut=True)):
        assert not gpu_cut(options)
        assert "--downloader-args" not in _command(tmp_path, options, "h264_qsv")
    assert "--downloader-args" not in _command(tmp_path, CUT, "") and cut_args("unknown") == []


def test_a_failed_attempt_goes_on_with_the_processor(fake_ytdlp: list[str], tmp_path: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """The graphics card may be why it failed, so the next attempt encodes on the processor."""
    monkeypatch.setattr(jobs, "gpu_encoder", lambda _ffmpeg, _cache: "h264_qsv")
    monkeypatch.setattr(naming, "video_quality", lambda *_args, **_kwargs: 720)
    spec = replace(make_spec(tmp_path, "flaky"), options=CUT)
    commands: list[list[str]] = []

    def runner(command: list[str], on_line, stop):
        commands.append(command)
        return run_to_completion(fake_ytdlp + command[1:], on_line, stop)

    result = JobExecutor(spec, lambda: TOOLS, runner=runner).run(sleep=lambda _seconds: False)
    assert result.state == "done"
    assert ["--downloader-args" in command for command in commands] == [True, False]
