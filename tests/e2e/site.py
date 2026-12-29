"""A local video site for trying the Browser page by hand and on Android: `python tests/e2e/site.py`.

Its HTML offers only a 480p file, as sites with a script-driven player do; the script asks for the better
streams. Those streams need the page's cookie, its Referer, and a token that `/expire` runs out, so a
download works only with the session the browser had. FFmpeg makes the clips once, in build/e2e-media.

Pages: /watch (480p in the HTML, 1080p HLS from the script), /direct, /dash, /two (two videos), /ad (an
advert first), /embed (the player in a frame from another address), /protected (an encrypted list),
/popup, /storage.
"""

from __future__ import annotations

import argparse
import itertools
import mimetypes
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]
MEDIA = ROOT / "build" / "e2e-media"
PORT = 8931
MAIN_SECONDS, TRAILER_SECONDS, AD_SECONDS = 24, 16, 6

mimetypes.add_type("application/vnd.apple.mpegurl", ".m3u8")
mimetypes.add_type("application/dash+xml", ".mpd")
mimetypes.add_type("video/iso.segment", ".m4s")

# A small player in the way hls.js and dash.js work: it fetches the list, then feeds the pieces to the video.
PLAYER = """
const video = document.querySelector('video');
async function text(url) { const r = await fetch(url); if (!r.ok) throw new Error(url + ' ' + r.status); return r.text(); }
async function feed(source, mime, pieces) {
  const buffer = source.addSourceBuffer(mime);
  for (const piece of pieces) {
    const r = await fetch(piece);
    if (!r.ok) break;
    buffer.appendBuffer(await r.arrayBuffer());
    await new Promise(done => buffer.addEventListener('updateend', done, {once: true}));
  }
}
function opened() {
  const source = new MediaSource();
  video.src = URL.createObjectURL(source);
  return new Promise(done => source.addEventListener('sourceopen', () => done(source), {once: true}));
}
async function playHls(master) {
  const base = new URL(master, location.href);
  const lines = (await text(base)).split('\\n').map(l => l.trim());
  let best = 0, pick = '';
  lines.forEach((line, i) => {
    const size = /RESOLUTION=\\d+x(\\d+)/.exec(line);
    if (size && +size[1] > best) { best = +size[1]; pick = lines[i + 1]; }
  });
  const list = new URL(pick, base);
  const body = await text(list);
  const init = /#EXT-X-MAP:URI="([^"]+)"/.exec(body)[1];
  const pieces = [init, ...body.split('\\n').filter(l => l && !l.startsWith('#'))].map(p => new URL(p.trim(), list));
  const source = await opened();
  await feed(source, 'video/mp4; codecs="avc1.640028,mp4a.40.2"', pieces);
  source.endOfStream();
}
async function playDash(manifest) {
  const base = new URL(manifest, location.href);
  const doc = new DOMParser().parseFromString(await text(base), 'text/xml');
  const source = await opened();
  const feeds = [...doc.querySelectorAll('AdaptationSet')].map(set => {
    const one = [...set.querySelectorAll('Representation')].sort((a, b) => b.getAttribute('bandwidth') - a.getAttribute('bandwidth'))[0];
    const t = one.querySelector('SegmentTemplate') || set.querySelector('SegmentTemplate');
    const name = (text, n) => new URL(text.replace(/\\$RepresentationID\\$/g, one.id).replace(/\\$Number(%05d)?\\$/g, String(n).padStart(5, '0')) + base.search, base);
    const pieces = [name(t.getAttribute('initialization'), 0)];
    for (let n = 1; n <= PIECES; n++) pieces.push(name(t.getAttribute('media'), n));
    const mime = one.getAttribute('mimeType') || set.getAttribute('mimeType');
    return feed(source, `${mime}; codecs="${one.getAttribute('codecs')}"`, pieces);
  });
  await Promise.all(feeds);
  source.endOfStream();
}
const big = document.querySelector('#full');
if (big) big.onclick = () => document.fullscreenElement ? document.exitFullscreen() : document.querySelector('#stage').requestFullscreen();
""".replace("PIECES", str(MAIN_SECONDS // 4 + 1))

STYLE = "body{font:16px system-ui;margin:24px;max-width:900px}video{width:100%;background:#000}#stage{background:#000}"


def _run(ffmpeg: str, folder: Path, *args: str) -> None:
    """Run FFmpeg in the folder it saves to: it puts a stream's first piece in the working folder otherwise."""
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args], check=True, cwd=folder)


def _clip(size: str, seconds: int, tone: int) -> list[str]:
    """FFmpeg inputs for a moving test picture with a tone."""
    return ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate=25:duration={seconds}",
            "-f", "lavfi", "-i", f"sine=frequency={tone}:duration={seconds}"]


_ENCODE = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "100", "-keyint_min", "100",
           "-sc_threshold", "0", "-c:a", "aac", "-ac", "2"]


def _make_hls(ffmpeg: str, folder: Path, seconds: int, tone: int, sizes: dict[str, str]) -> None:
    """An HLS stream with one list per size, and the main list that names them."""
    master = ["#EXTM3U", "#EXT-X-VERSION:7"]
    for name, size in sizes.items():
        out = folder / name
        _run(ffmpeg, out, *_clip(size, seconds, tone), *_ENCODE, "-f", "hls", "-hls_time", "4", "-hls_playlist_type", "vod",
             "-hls_segment_type", "fmp4", "-hls_segment_filename", "piece%d.m4s", "index.m3u8")
        bits = sum(piece.stat().st_size for piece in out.glob("*.m4s")) * 8 // seconds
        master += [f'#EXT-X-STREAM-INF:BANDWIDTH={bits},RESOLUTION={size},CODECS="avc1.640028,mp4a.40.2"',
                   f"{name}/index.m3u8"]
    (folder / "master.m3u8").write_text("\n".join(master) + "\n", encoding="utf-8")


def make_media(ffmpeg: str, folder: Path = MEDIA) -> None:
    """Make the clips, once."""
    if (folder / "ready").exists():
        return
    shutil.rmtree(folder, ignore_errors=True)
    _run(ffmpeg, folder, *_clip("854x480", MAIN_SECONDS, 440), *_ENCODE, "-movflags", "+faststart", "fallback.mp4")
    _run(ffmpeg, folder, *_clip("1280x720", MAIN_SECONDS, 440), *_ENCODE, "-movflags", "+faststart", "direct.mp4")
    _make_hls(ffmpeg, folder / "main", MAIN_SECONDS, 440, {"1080": "1920x1080", "720": "1280x720"})
    _make_hls(ffmpeg, folder / "trailer", TRAILER_SECONDS, 660, {"720": "1280x720"})
    _make_hls(ffmpeg, folder / "advert", AD_SECONDS, 880, {"1080": "1920x1080"})
    _run(ffmpeg, folder / "dash", *_clip("1920x1080", MAIN_SECONDS, 440), *_ENCODE, "-f", "dash", "-seg_duration", "4",
         "-use_template", "1", "-use_timeline", "0", "manifest.mpd")
    locked = folder / "locked"
    locked.mkdir()
    (locked / "master.m3u8").write_text(
        '#EXTM3U\n#EXT-X-SESSION-KEY:METHOD=SAMPLE-AES,URI="skd://key",KEYFORMAT="com.apple.streamingkeydelivery"\n'
        '#EXT-X-STREAM-INF:BANDWIDTH=4000000,RESOLUTION=1920x1080\n1080/index.m3u8\n', encoding="utf-8")
    (folder / "ready").write_text("", encoding="utf-8")


def _page(title: str, script: str, video: str = '<video controls muted autoplay playsinline src="/open/fallback.mp4"></video>',
          extra: str = "") -> str:
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{title}</title>"
            f'<meta name=viewport content="width=device-width"><meta property="og:image" content="/open/poster.png">'
            f"<style>{STYLE}</style></head><body><h1>{title}</h1><div id=stage>{video}</div>"
            f"<p><button id=full>Full screen</button></p>{extra}<script>{PLAYER}\n{script}</script></body></html>")


class Site(BaseHTTPRequestHandler):
    """Serves the pages and, to a request with the page's session, the streams."""

    protocol_version = "HTTP/1.1"
    valid = 1  # the token in every stream address; /expire moves it on
    quiet = False

    def _tokened(self, path: str) -> str:
        return f"{path}?t={Site.valid}"

    def _pages(self) -> dict[str, str]:
        main, ad = self._tokened("/media/main/master.m3u8"), self._tokened("/media/advert/master.m3u8")
        host = self.headers.get("Host", "localhost").split(":")[0]
        # Another port is another origin on the same site, so a framed player keeps its session cookie.
        framed = f"http://{host}:{self.server.server_address[1] + 1}"
        away = f"http://{'127.0.0.1' if host == 'localhost' else 'localhost'}:{self.server.server_address[1]}"
        links = "".join(f"<li><a href=/{name}>{name}</a>" for name in
                        ("watch", "direct", "dash", "two", "ad", "embed", "protected", "popup", "storage"))
        return {
            "/": _page("Test site", "", extra=f"<ul>{links}</ul>"),
            "/watch": _page("Harbour at dawn", f"playHls('{main}');"),
            "/direct": _page("A direct file", "", video=f'<video controls muted autoplay playsinline src="{self._tokened("/media/direct.mp4")}"></video>'),
            "/dash": _page("A DASH stream", f"playDash('{self._tokened('/media/dash/manifest.mpd')}');"),
            "/two": _page("Two videos", f"playHls('{main}'); text('{self._tokened('/media/trailer/master.m3u8')}');"),
            "/ad": _page("Advert first", f"playHls('{ad}').then(() => {{ video.onended = () => playHls('{main}'); }}); setTimeout(() => text('{main}'), 500);"),
            "/embed": _page("A player in a frame", "", video=f'<iframe src="{framed}/watch" width=860 height=640 allow="autoplay; fullscreen" allowfullscreen></iframe>'),
            "/protected": _page("A protected video", f"text('{self._tokened('/media/locked/master.m3u8')}');"),
            "/popup": _page("Pop-ups", "window.open('/two');", extra='<p><a id=same target=_blank href="/direct">Same site, new window</a></p>'
                            f'<p><a id=away target=_blank href="{away}/dash">Another site, new window</a></p>'
                            '<p><a id=app href="mailto:someone@example.test">Opens another app</a></p>'),
            "/storage": _page("Storage", "const seen = localStorage.seen || ''; localStorage.seen = 'yes';"
                              "document.querySelector('#out').textContent = `cookie:${document.cookie.includes('mark=yes')} storage:${seen === 'yes'}`;"
                              "document.cookie = 'mark=yes; max-age=86400; path=/';", video="<p id=out></p>"),
        }

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path == "/expire":
            Site.valid += 1
            return self._send(200, b"expired", "text/plain")
        if url.path == "/open/fallback.mp4":
            return self._file(MEDIA / "fallback.mp4")
        if url.path.startswith("/media/"):
            return self._stream(url.path.removeprefix("/media/"), parse_qs(url.query).get("t", [""])[0])
        page = self._pages().get(url.path)
        if page is None:
            return self._send(404, b"", "text/plain")
        self._send(200, page.encode(), "text/html; charset=utf-8",
                   {"Set-Cookie": "session=ok; HttpOnly; Path=/; SameSite=Lax", "Cache-Control": "no-store"})

    def _stream(self, name: str, token: str) -> None:
        """A stream's file: 403 without the page's cookie, a Referer from this site, or a current token.
        Pieces carry no token of their own, as on most sites."""
        path = (MEDIA / name).resolve()
        listed = path.suffix in (".m3u8", ".mpd", ".mp4") and path.name != "index.m3u8" and path.name != "init.mp4"
        own = re.match(r"http://(localhost|127\.0\.0\.1|10\.0\.2\.2):", self.headers.get("Referer", ""))
        if "session=ok" not in self.headers.get("Cookie", "") or not own or (listed and token != str(Site.valid)):
            return self._send(403, b"", "text/plain")
        if MEDIA not in path.parents or not path.is_file():
            return self._send(404, b"", "text/plain")
        self._file(path)

    def _file(self, path: Path) -> None:
        size = path.stat().st_size
        kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        asked = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start, end = (int(asked[1]), min(int(asked[2] or size - 1), size - 1)) if asked else (0, size - 1)
        headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-store"}
        if asked:
            headers["Content-Range"] = f"bytes {start}-{end}/{size}"
        with path.open("rb") as file:
            file.seek(start)
            self._send(206 if asked else 200, file.read(end - start + 1), kind, headers)

    def _send(self, status: int, body: bytes, kind: str, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        for name, value in itertools.chain({"Content-Type": kind, "Content-Length": str(len(body))}.items(), (headers or {}).items()):
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except ConnectionError:
                self.close_connection = True  # the browser stopped the request, as players do

    def log_message(self, format: str, *args: object) -> None:
        if not self.quiet:
            agent = self.headers.get("User-Agent", "-") if hasattr(self, "headers") else "-"
            print(f"{format % args}  {agent[-60:]}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--ffmpeg", default="")
    args = parser.parse_args()
    ffmpeg = args.ffmpeg or shutil.which("ffmpeg") or next(
        (str(path) for path in (ROOT / "build" / "local" / "tools" / "ffmpeg").glob("*/ffmpeg*") if path.stem == "ffmpeg"), "")
    if not ffmpeg:
        sys.exit("FFmpeg wasn't found; give its path with --ffmpeg.")
    make_media(ffmpeg)
    print(f"http://localhost:{args.port}/", flush=True)
    framed = ThreadingHTTPServer(("127.0.0.1", args.port + 1), Site)
    threading.Thread(target=framed.serve_forever, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", args.port), Site).serve_forever()


if __name__ == "__main__":
    main()
