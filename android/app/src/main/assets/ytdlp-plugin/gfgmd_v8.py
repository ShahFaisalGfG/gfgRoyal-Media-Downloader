"""gfgRoyal Media Downloader for Android: YouTube's JavaScript challenges solved by the phone's V8.

yt-dlp solves YouTube's challenges by running its solver program in a JavaScript runtime. On the phone
that runtime is QuickJS, an interpreter that needs half a minute per video; Android's own V8 (the
isolated JavaScript sandbox of the system WebView) needs about a second. This provider sends the same
program to the app, which runs it in V8 and answers on a local connection only the app's own yt-dlp
runs know about (its port and token are in their environment). When the app can't answer, the next
provider (QuickJS) solves the challenge as before.
"""

from __future__ import annotations

import os
import socket
import struct

from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP
from yt_dlp.extractor.youtube.jsc.provider import (
    JsChallengeProvider,
    JsChallengeProviderError,
    JsChallengeRequest,
    register_preference,
    register_provider,
)

_PORT = 'GFGMD_JSC_PORT'
_TOKEN = 'GFGMD_JSC_TOKEN'
_TIMEOUT = 90
# The solver prints its answer with console.log; V8's sandbox has no console, so the lines are kept and
# returned as the program's value.
_PRELUDE = (
    'var __gfgmdOut = [];\n'
    'var console = {log: function () { __gfgmdOut.push(Array.prototype.join.call(arguments, " ")); },'
    ' error: function () {}, warn: function () {}, info: function () {}, debug: function () {}};\n'
    # Android's sandbox has no language data, so writing a date or number for a language fails with "Icu
    # error", and YouTube's player does that while it starts. The plain form is enough: no challenge uses it.
    '(function () {\n'
    '  function plainly(type, name, fallback) {\n'
    '    var original = type.prototype[name];\n'
    '    type.prototype[name] = function () {\n'
    '      try { return original.apply(this, arguments); } catch (error) { return fallback(this); }\n'
    '    };\n'
    '  }\n'
    '  ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"].forEach(function (name) {\n'
    '    plainly(Date, name, function (date) { return date.toISOString(); });\n'
    '  });\n'
    '  plainly(Number, "toLocaleString", function (number) { return String(number); });\n'
    '})();\n'
)
# The answer is the solver's last line, without the preprocessed player it adds (megabytes that yt-dlp
# doesn't use while its player cache is off, and more than a sandbox call can carry back).
_EPILOGUE = '''
;(function () {
  var line = __gfgmdOut.length ? __gfgmdOut[__gfgmdOut.length - 1] : "";
  try { var answer = JSON.parse(line); delete answer.preprocessed_player; return JSON.stringify(answer); }
  catch (error) { return line; }
})();
'''


@register_provider
class GfgmdV8JCP(EJSBaseJCP):
    PROVIDER_VERSION = '1.0.1'
    BUG_REPORT_LOCATION = 'https://github.com/ShahFaisalGfG/gfgRoyal-Media-Downloader/issues'
    # The solver scripts are the ones yt-dlp gives QuickJS; the program only runs elsewhere.
    JS_RUNTIME_NAME = 'quickjs'

    def is_available(self, /) -> bool:
        return bool(os.environ.get(_PORT) and os.environ.get(_TOKEN)) and super().is_available()

    def _run_js_runtime(self, stdin: str, /) -> str:
        program = (_PRELUDE + stdin + _EPILOGUE).encode('utf-8')
        token = os.environ[_TOKEN].encode('ascii')
        try:
            with socket.create_connection(('127.0.0.1', int(os.environ[_PORT])), timeout=_TIMEOUT) as connection:
                connection.sendall(b'GFGMD1 ' + token + b'\n' + struct.pack('>Q', len(program)) + program)
                status = _read(connection, 1)[0]
                length = struct.unpack('>Q', _read(connection, 8))[0]
                answer = _read(connection, length).decode('utf-8')
        except (OSError, ValueError, struct.error) as error:
            raise JsChallengeProviderError(f'The app did not answer: {error}') from error
        if status != 0:
            raise JsChallengeProviderError(f'V8 could not run the solver: {answer}')
        return answer


def _read(connection: socket.socket, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = connection.recv(min(size - len(data), 1 << 20))
        if not chunk:
            raise OSError('the connection closed early')
        data += chunk
    return bytes(data)


@register_preference(GfgmdV8JCP)
def preference(provider: JsChallengeProvider, requests: list[JsChallengeRequest]) -> int:
    return 2000  # ahead of QuickJS (850), which stays as the fallback
