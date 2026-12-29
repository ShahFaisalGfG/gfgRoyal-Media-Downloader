"""gfgRoyal Media Downloader for Android: a yt-dlp that is started ahead of time.

Starting Python and loading yt-dlp takes seconds on a phone. The app starts this while it is on screen;
it loads yt-dlp, waits for one line of JSON (yt-dlp's arguments), and then runs exactly as yt-dlp would;
what follows that line is yt-dlp's own input (a link's details, with "--load-info-json -"). It ends
without doing anything when the app closes its input instead.
"""

import json
import sys

sys.path.insert(0, sys.argv[1])

import yt_dlp
import yt_dlp.extractor.youtube  # noqa: F401 - the site read most, loaded ahead with the rest

line = sys.stdin.readline()
if line.strip():
    yt_dlp.main(json.loads(line))
