"""gfgRoyal Media Downloader for Android: YouTube's plain files from the server that answers, in pieces.

yt-dlp fetches a plain file over one connection from the server its address names first. That is often a
cache at the internet provider, and when the cache is down or overloaded the download crawls or never
starts. The address also names a second server for that case, as YouTube's own player uses it. This step
runs before each download (--use-postprocessor GfgmdStreams:when=before_dl): it takes the server that
delivers a small sample first, then has yt-dlp fetch the file in pieces, several at once
(--concurrent-fragments), which carries on after a pause as any stream in pieces does.
"""

from __future__ import annotations

import os
import queue
import threading
import time
import urllib.parse

from yt_dlp.networking import Request
from yt_dlp.networking.exceptions import RequestError
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import prepend_extension

VIDEO_SERVERS = '.googlevideo.com'
# A paused download goes on by its piece number, so another size here would spoil the files of paused downloads.
PIECE_BYTES = 4 << 20
SAMPLE_BYTES = 256 << 10
# How long the first server has the line to itself: a good one has sent the sample by then.
HEAD_START = 0.8
SAMPLE_TIMEOUT = 8
CHOICE_TIMEOUT = 15


def second_server(url: str) -> str:
    """The same address at the second server it names, or "" when it names none."""
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qs(parts.query)
    groups = query.get('mn', [''])[0].split(',')
    number = query.get('fvip', [''])[0]
    if not (parts.hostname or '').endswith(VIDEO_SERVERS) or len(groups) < 2 or not number.isdigit():
        return ''
    if not groups[1].replace('-', '').isalnum():
        return ''
    return parts._replace(netloc=f'rr{number}---{groups[1]}{VIDEO_SERVERS}').geturl()


def pieces(url: str, size: int) -> list[dict[str, str]]:
    """The file at [url] as yt-dlp's fragments; YouTube takes the part wanted as a "range" in the address."""
    return [{'url': f'{url}&range={start}-{min(start + PIECE_BYTES, size) - 1}'} for start in range(0, size, PIECE_BYTES)]


class GfgmdStreamsPP(PostProcessor):
    """Points the chosen YouTube formats at the faster server and splits them into pieces."""

    def run(self, info: dict) -> tuple[list[str], dict]:
        """Prepare each plain YouTube file of [info] in place; anything else is left as it is."""
        merged = info.get('requested_formats')
        answers: dict[tuple[str, str], bool] = {}
        for item in merged or [info]:
            url = item.get('url') or ''
            host = urllib.parse.urlsplit(url).hostname or ''
            if item.get('protocol') != 'https' or not host.endswith(VIDEO_SERVERS) or info.get('is_live'):
                continue
            other = second_server(url)
            if other:
                pair = host, urllib.parse.urlsplit(other).hostname or ''
                if pair not in answers:
                    answers[pair] = self._second_is_faster(url, other, item.get('http_headers') or {})
                if answers[pair]:
                    url = item['url'] = other
            size = item.get('filesize') or 0
            if size > PIECE_BYTES and self._may_split(info, item if merged else None):
                item['protocol'] = 'http_dash_segments'
                item['fragments'] = pieces(url, size)
                # yt-dlp only estimates the size of a file in pieces; the app's progress reads the listed one here.
                self.to_screen(f'{item["format_id"]}: {size} bytes, in pieces')
        return [], info

    def _may_split(self, info: dict, item: dict | None) -> bool:
        """False when the file has to stay whole: a speed limit counts per piece, and FFmpeg cuts a part itself."""
        if self.get_param('ratelimit') or info.get('section_start') or info.get('section_end'):
            return False
        name = self._downloader.prepare_filename(info, 'temp')
        if item:
            name = prepend_extension(name, f'f{item["format_id"]}', info['ext'])
        # What an earlier try began as one file ends as one file.
        return os.path.exists(f'{name}.ytdl') or not os.path.exists(f'{name}.part')

    def _second_is_faster(self, first: str, second: str, headers: dict) -> bool:
        """True when [second] delivers its sample before [first], which starts HEAD_START seconds sooner."""
        results: queue.Queue[tuple[str, bool]] = queue.Queue()
        decided = threading.Event()
        began = time.monotonic()

        def sample(name: str, url: str) -> None:
            results.put((name, self._delivers(url, headers, decided)))

        def start(name: str, url: str) -> None:
            threading.Thread(target=sample, args=(name, url), daemon=True).start()

        start('first', first)
        winner = ''
        try:
            winner = 'first' if results.get(timeout=HEAD_START)[1] else ''
            waiting = 1
        except queue.Empty:
            waiting = 2
        if not winner:
            start('second', second)
            while waiting and not winner:
                left = CHOICE_TIMEOUT - (time.monotonic() - began)
                try:
                    name, delivered = results.get(timeout=max(left, 0))
                except queue.Empty:
                    break
                waiting -= 1
                winner = name if delivered else ''
        decided.set()
        self.to_screen(f'{winner or "no"} server answered in {time.monotonic() - began:.1f} s')
        return winner == 'second'

    def _delivers(self, url: str, headers: dict, decided: threading.Event) -> bool:
        """True once the server has sent the sample; False when it fails or the other server was taken."""
        request = Request(url, headers={**headers, 'Range': f'bytes=0-{SAMPLE_BYTES - 1}'}, extensions={'timeout': SAMPLE_TIMEOUT})
        try:
            with self._downloader.urlopen(request) as response:
                while block := response.read(16 << 10):
                    if decided.is_set():
                        return False
                return True
        except (RequestError, OSError) as error:
            self.write_debug(f'a video server did not answer: {type(error).__name__}')
            return False
