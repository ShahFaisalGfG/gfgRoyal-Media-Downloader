"""The DNS server chosen in Preferences > Network, for downloads and everything else the app fetches.

yt-dlp and ffmpeg look names up with Windows, so they reach the chosen server through a small proxy inside
the app: it asks the server over HTTPS (RFC 8484) where a site is, connects there, and passes the bytes on
untouched. It listens on this PC only, and never falls back to Windows' DNS: when the server doesn't answer,
the connection is refused with DNS_FAILED, which core/errors.py tells the user about.
"""

from __future__ import annotations

import base64
import http.client
import ipaddress
import json
import secrets
import select
import socket
import socketserver
import ssl
import struct
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from gfgmd.config.defaults import NetworkDefaults
from gfgmd.core.web import USER_AGENT

# What the proxy answers a connection whose name the chosen server wouldn't look up: no web server uses it.
DNS_FAILED = 597
_ANSWER_S, _CONNECT_S, _NEXT_ADDRESS_S = 6.0, 15.0, 4.0
_HEAD_BYTES, _PIECE = 65_536, 262_144
_KEEP_S = (30, 3600)  # an address is remembered at least and at most this long
_A, _AAAA = 1, 28
# Names of the home network and of this PC, which no DNS server on the internet knows.
_HOME = (".local", ".lan", ".home", ".internal", ".home.arpa", ".localhost")


class DnsError(OSError):
    """The chosen DNS server didn't answer, or not as a DNS server does."""


@dataclass(frozen=True)
class DnsServer:
    """A DNS server reached over HTTPS, with its own addresses where they are known, so that finding it
    doesn't depend on the DNS it replaces."""

    url: str
    addresses: tuple[str, ...] = ()

    def for_browser(self) -> str:
        """The server as Chromium's "dns_over_https.templates" setting takes it."""
        server: dict[str, Any] = {"template": self.url}
        if self.addresses:
            server["endpoints"] = [{"ips": list(self.addresses)}]
        return json.dumps({"servers": [server]})


def check_server(url: str) -> str:
    """Return a DNS server's address, or raise ValueError when it can't be one."""
    url = url.strip()
    try:
        parts = urlsplit(url)
        usable = parts.scheme == "https" and bool(parts.hostname) and "@" not in parts.netloc and parts.port != 0
    except ValueError:
        usable = False
    if not usable or len(url) > 500 or any(char in url for char in " {}\"\\") or not url.isascii():
        raise ValueError("Type an address that starts with https://, such as https://dns.example/dns-query.")
    return url


def chosen_server(network: dict[str, Any]) -> DnsServer | None:
    """The server the network settings name; None for Windows' own DNS, and with a proxy, which looks
    names up itself."""
    code = str(network.get("dns", ""))
    if network.get("proxy") or code in ("", NetworkDefaults.DNS_AUTO):
        return None
    if code == NetworkDefaults.CUSTOM:
        try:
            return DnsServer(check_server(str(network.get("dns_custom", ""))))
        except ValueError:
            return None
    url, addresses = NetworkDefaults.DNS_SERVERS[code]
    return DnsServer(url, addresses)


# ── Asking the server ─────────────────────────────────────────────────────

class _Connection:
    """A connection to a DNS server at a known address, whose certificate still has to be for its name.

    It speaks the little of HTTP/2 (RFC 9113) that a DNS question takes, because some servers (Quad9) answer
    nothing else and the standard library has none, or HTTP/1.1 where the server picks that.
    """

    def __init__(self, host: str, port: int, address: str) -> None:
        self._host, self._port, self._address = host, port, address
        self._sock: ssl.SSLSocket | None = None
        self._old: http.client.HTTPConnection | None = None
        self._stream = -1

    def ask(self, path: str, query: bytes) -> bytes:
        """Send one question and return the answer; raises OSError or HTTPException."""
        sock = self._sock or self._connect()
        fields = {"content-type": "application/dns-message", "accept": "application/dns-message", "user-agent": USER_AGENT}
        if self._old is not None:
            self._old.request("POST", path, query, fields)
            response = self._old.getresponse()
            body = response.read(_HEAD_BYTES)
            if response.status != 200:
                raise DnsError(f"it answered {response.status}")
            return body
        self._stream += 2
        named = {":method": "POST", ":scheme": "https", ":authority": self._host, ":path": path, **fields,
                 "content-length": str(len(query))}
        head = b"".join(b"\0" + _text(name) + _text(value) for name, value in named.items())
        sock.sendall(_frame(_HEADERS, _END_HEADERS, self._stream, head) + _frame(_DATA, _END_STREAM, self._stream, query))
        return self._answer(sock)

    def _connect(self) -> ssl.SSLSocket:
        context = ssl.create_default_context()
        context.set_alpn_protocols(["h2", "http/1.1"])
        raw = socket.create_connection((self._address, self._port), _ANSWER_S)
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            self._sock = sock = context.wrap_socket(raw, server_hostname=self._host)
        except OSError:
            raw.close()
            raise
        if sock.selected_alpn_protocol() == "h2":
            sock.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + _frame(_SETTINGS, 0, 0, b""))
        else:
            self._old = http.client.HTTPConnection(self._host, self._port)
            self._old.sock, self._old.auto_open = sock, 0  # never a connection of its own, without encryption
        return sock

    def _answer(self, sock: ssl.SSLSocket) -> bytes:
        body, until = b"", time.monotonic() + _ANSWER_S
        while time.monotonic() < until and len(body) < _HEAD_BYTES:
            size, kind, flags, stream = struct.unpack("!IBBI", b"\0" + _exactly(sock, 9))
            data = _exactly(sock, size)
            if kind == _SETTINGS and not flags & _ACK:
                sock.sendall(_frame(_SETTINGS, _ACK, 0, b""))
            elif kind == _GOAWAY:
                raise DnsError("it ended the connection")
            elif stream != self._stream:
                continue
            elif kind == _RESET:
                raise DnsError("it refused the question")
            elif kind == _HEADERS and not _is_ok(data, flags):
                raise DnsError("it answered with an error")
            elif kind == _DATA:
                body += data[1:len(data) - data[0]] if flags & _PADDED else data
            if kind in (_HEADERS, _DATA) and flags & _END_STREAM:
                return body
        raise DnsError("it didn't finish its answer")

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()


# The kinds of HTTP/2 frame that matter here, and their flags.
_DATA, _HEADERS, _RESET, _SETTINGS, _GOAWAY = 0, 1, 3, 4, 7
_END_STREAM = _ACK = 0x1
_END_HEADERS, _PADDED, _PRIORITY = 0x4, 0x8, 0x20


def _frame(kind: int, flags: int, stream: int, data: bytes) -> bytes:
    return struct.pack("!IBBI", len(data), kind, flags, stream)[1:] + data


def _text(value: str) -> bytes:
    """A header's name or value as HTTP/2 writes it (RFC 7541, 5.2), uncompressed."""
    data, size = value.encode("ascii"), bytearray()
    if len(data) < 127:
        size.append(len(data))
    else:
        size.append(127)
        rest = len(data) - 127
        while rest >= 128:
            size.append(rest % 128 + 128)
            rest //= 128
        size.append(rest)
    return bytes(size) + data


def _is_ok(head: bytes, flags: int) -> bool:
    """Whether an answer's headers start with status 200, which HTTP/2 has a one-byte code for."""
    at = (1 if flags & _PADDED else 0) + (5 if flags & _PRIORITY else 0)
    while at < len(head) and head[at] & 0xE0 == 0x20:  # the size of the table of names comes first
        more = head[at] & 0x1F == 0x1F
        at += 1
        while more and at < len(head):
            more = head[at] >= 128
            at += 1
    return head[at:at + 1] == b"\x88"


def _exactly(sock: ssl.SSLSocket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        piece = sock.recv(size - len(data))
        if not piece:
            raise ConnectionError("it hung up")
        data += piece
    return data


class Resolver:
    """Looks names up with one server, and remembers the answers as long as they say."""

    def __init__(self, server: DnsServer, ipv4_only: bool = False) -> None:
        self.server, self.ipv4_only = server, ipv4_only
        self._known: dict[str, tuple[float, list[str]]] = {}
        self._idle: list[_Connection] = []
        self._lock = threading.Lock()

    def addresses(self, name: str) -> list[str]:
        """A name's addresses, IPv4 first; empty when there is no such name. Raises DnsError without an answer."""
        name = name.rstrip(".").lower()
        with self._lock:
            until, found = self._known.get(name, (0.0, []))
        if time.monotonic() < until:
            return found
        kinds = (_A,) if self.ipv4_only else (_A, _AAAA)
        with ThreadPoolExecutor(len(kinds)) as pool:
            answers = list(pool.map(lambda kind: self._ask(name, kind), kinds))
        found = [address for addresses, _ in answers for address in addresses]
        if found:
            keep = min(seconds for addresses, seconds in answers if addresses)
            with self._lock:
                self._known[name] = (time.monotonic() + min(max(keep, _KEEP_S[0]), _KEEP_S[1]), found)
        return found

    def _ask(self, name: str, kind: int) -> tuple[list[str], int]:
        query = _query(name, kind)
        with self._lock:
            waiting = self._idle.pop() if self._idle else None
        if waiting is not None:
            try:
                return self._post(waiting, query, kind)
            except (OSError, http.client.HTTPException):
                waiting.close()  # the server had ended it: ask again on a new one
        parts = urlsplit(self.server.url)
        host, port = str(parts.hostname), parts.port or 443
        last: Exception | None = None
        for address in self.server.addresses or (host,):
            connection = _Connection(host, port, address)
            try:
                return self._post(connection, query, kind)
            except (OSError, http.client.HTTPException) as error:
                connection.close()
                last = error
        raise DnsError(f"{host} didn't answer: {last}") from last

    def _post(self, connection: _Connection, query: bytes, kind: int) -> tuple[list[str], int]:
        parts = urlsplit(self.server.url)
        found = _answers(connection.ask((parts.path or "/") + (f"?{parts.query}" if parts.query else ""), query), kind)
        with self._lock:
            self._idle.append(connection)
        return found

    def close(self) -> None:
        with self._lock:
            idle, self._idle = self._idle, []
        for connection in idle:
            connection.close()


def _query(name: str, kind: int) -> bytes:
    """A DNS question (RFC 1035) for a name's addresses of one kind."""
    try:
        labels = name.encode("ascii" if name.isascii() else "idna").split(b".")
    except UnicodeError as error:
        raise DnsError(f"{name} is no server's name") from error
    if not all(0 < len(label) < 64 for label in labels):
        raise DnsError(f"{name} is no server's name")
    return struct.pack("!6H", 0, 0x0100, 1, 0, 0, 0) + b"".join(bytes([len(label)]) + label for label in labels) \
        + b"\0" + struct.pack("!2H", kind, 1)


def _answers(message: bytes, kind: int) -> tuple[list[str], int]:
    """The addresses in a server's answer, and for how many seconds they hold."""
    def after_name(at: int) -> int:
        while (size := message[at]) != 0:
            if size >= 0xC0:  # the rest is elsewhere in the message
                return at + 2
            at += size + 1
        return at + 1

    try:
        _id, flags, questions, count = struct.unpack_from("!4H", message)
        if not flags & 0x8000 or flags & 0xF not in (0, 3):  # 3: there is no such name
            raise DnsError(f"it couldn't look the name up (code {flags & 0xF})")
        at = 12
        for _ in range(questions):
            at = after_name(at) + 4
        found, keep = [], _KEEP_S[1]
        for _ in range(count):
            at = after_name(at)
            what, _class, seconds, size = struct.unpack_from("!2HIH", message, at)
            at += 10
            if what == kind:
                found.append(str(ipaddress.ip_address(message[at:at + size])))
            keep, at = min(keep, seconds), at + size
        return found, keep
    except (IndexError, struct.error, ValueError) as error:
        raise DnsError("it didn't answer as a DNS server does") from error


def measure_server(server: DnsServer) -> int:
    """How many milliseconds the server takes to answer; raises DnsError when it doesn't."""
    resolver = Resolver(server, ipv4_only=True)
    try:
        began = time.monotonic()
        if not resolver.addresses("example.com"):
            raise DnsError("it doesn't know example.com")
        return max(1, round((time.monotonic() - began) * 1000))
    finally:
        resolver.close()


# ── The proxy inside the app ──────────────────────────────────────────────

class _Refused(Exception):
    """A connection that can't be made, with the status and reason to answer."""


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    block_on_close = False
    request_queue_size = 64


class DnsProxy:
    """An HTTP proxy on this PC that finds sites with the chosen server."""

    def __init__(self, resolver: Resolver, system: Callable[[str], list[str]] | None = None) -> None:
        self.resolver = resolver
        self._system = system or _system_addresses
        # Its address goes only to programs the app starts; the word in it keeps other programs' requests out.
        self._word = secrets.token_hex(8)
        proxy = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                try:
                    proxy._serve(self.request)
                except OSError:
                    pass  # either side hung up, as downloads do when they are stopped

        self._server = _Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, name="dns-proxy", daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://app:{self._word}@127.0.0.1:{self._server.server_address[1]}"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self.resolver.close()

    def _serve(self, client: socket.socket) -> None:
        client.settimeout(_CONNECT_S)
        head, rest = _read_head(client)
        lines = head.decode("latin-1").split("\r\n")
        try:
            site, onward = self._site(lines)
        except _Refused as refusal:
            status, reason = refusal.args
            challenge = "Proxy-Authenticate: Basic realm=\"app\"\r\n" if status == 407 else ""
            client.sendall(f"HTTP/1.1 {status} {reason}\r\n{challenge}Content-Length: 0\r\nConnection: close\r\n\r\n"
                           .encode("latin-1", "replace"))
            return
        with site:
            if onward:
                site.sendall(onward + rest)
            else:
                client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                if rest:
                    site.sendall(rest)
            _pass_on(client, site)

    def _site(self, lines: list[str]) -> tuple[socket.socket, bytes]:
        """The connection a request asks for, and what goes to a plain http:// site first."""
        method, _, target = lines[0].partition(" ")
        target = target.rpartition(" ")[0]
        fields = [line for line in lines[1:] if line]
        if not any(name.strip().lower() == "proxy-authorization" and value.split()[1:] == [_basic(self._word)]
                   for name, _, value in (field.partition(":") for field in fields)):
            raise _Refused(407, "Proxy Authentication Required")
        tunnel = method == "CONNECT"
        try:
            parts = urlsplit(f"//{target}" if tunnel else target)
            host, port = parts.hostname, parts.port or (443 if tunnel else 80)
        except ValueError as error:
            raise _Refused(400, "Bad Request") from error
        if not host or not tunnel and parts.scheme != "http":
            raise _Refused(400, "Bad Request")
        site = self._connect(host, port)
        if tunnel:
            return site, b""
        kept = [field for field in fields if field.partition(":")[0].strip().lower() not in
                ("proxy-authorization", "proxy-connection", "connection", "keep-alive")]
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        return site, "\r\n".join([f"{method} {path} HTTP/1.1", *kept, "Connection: close", "", ""]).encode("latin-1")

    def _connect(self, host: str, port: int) -> socket.socket:
        try:
            addresses = [str(ipaddress.ip_address(host))]
        except ValueError:
            try:
                addresses = self._system(host) if _at_home(host) else self.resolver.addresses(host)
            except DnsError as error:
                raise _Refused(DNS_FAILED, "DNS server failed") from error
        if not addresses:
            raise _Refused(502, "No such site")
        for place, address in enumerate(addresses):
            last = place == len(addresses) - 1
            try:
                site = socket.create_connection((address, port), _CONNECT_S if last else _NEXT_ADDRESS_S)
            except OSError:
                continue
            site.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return site
        raise _Refused(504, "The site didn't answer")


def _basic(word: str) -> str:
    """What a program sends for the name and word in the proxy's address."""
    return base64.b64encode(f"app:{word}".encode()).decode()


def _at_home(host: str) -> bool:
    return "." not in host or host.lower().endswith(_HOME)


def _system_addresses(host: str) -> list[str]:
    try:
        return list(dict.fromkeys(str(found[4][0]) for found in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)))
    except OSError:
        return []


def _read_head(client: socket.socket) -> tuple[bytes, bytes]:
    """A request's first lines, and what came after them."""
    data = b""
    while b"\r\n\r\n" not in data:
        piece = client.recv(_HEAD_BYTES)
        if not piece or len(data) > _HEAD_BYTES:
            raise ConnectionError("no request")
        data += piece
    head, _, rest = data.partition(b"\r\n\r\n")
    return head, rest


def _pass_on(client: socket.socket, site: socket.socket) -> None:
    """Carry bytes both ways until both sides are done."""
    client.settimeout(None)
    site.settimeout(None)
    other = {client: site, site: client}
    reading = [client, site]
    while reading:
        for source in select.select(reading, [], [])[0]:
            data = source.recv(_PIECE)
            if data:
                other[source].sendall(data)
                continue
            reading.remove(source)
            if source is site:
                return  # nothing more is coming, whatever the client still says
            site.shutdown(socket.SHUT_WR)


# The app has one of these for as long as it runs: downloads that have started keep its address.
_proxy: DnsProxy | None = None
_starting = threading.Lock()


def proxy_for(network: dict[str, Any]) -> str:
    """The proxy the app's requests and downloads go through with these network settings: the user's own,
    the one here when a DNS server is chosen, or "" for neither."""
    global _proxy
    server = chosen_server(network)
    if server is None:
        return str(network.get("proxy", "") or "")
    ipv4_only = bool(network.get("force_ipv4", False))
    with _starting:
        if _proxy is None:
            _proxy = DnsProxy(Resolver(server, ipv4_only))
        elif (_proxy.resolver.server, _proxy.resolver.ipv4_only) != (server, ipv4_only):
            _proxy.resolver.close()
            _proxy.resolver = Resolver(server, ipv4_only)
        return _proxy.url
