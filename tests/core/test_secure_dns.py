"""The chosen DNS server and the proxy that uses it, with a made-up DNS server and site on this PC."""

import http.client
import json
import struct
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from gfgmd.core import secure_dns
from gfgmd.core.errors import classify
from gfgmd.core.secure_dns import DnsError, DnsProxy, DnsServer, Resolver, check_server, chosen_server, proxy_for


class _Quiet(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # noqa: A002 - the base class's name
        pass

    def answer(self, body: bytes, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class FakeDns(_Quiet):
    """Knows site.test, by way of another name; has no other names."""

    asked: list[tuple[str, int]] = []
    status = 200
    code = 0

    def do_POST(self):
        query = self.rfile.read(int(self.headers["Content-Length"]))
        at, labels = 12, []
        while query[at]:
            labels.append(query[at + 1:at + 1 + query[at]].decode())
            at += query[at] + 1
        name, kind = ".".join(labels), struct.unpack_from("!H", query, at + 1)[0]
        FakeDns.asked.append((name, kind))
        known = name == "site.test" and kind == 1
        records = b""
        if known:
            alias = b"\x03cdn\x04test\x00"
            records = (b"\xc0\x0c" + struct.pack("!2HIH", 5, 1, 300, len(alias)) + alias
                       + alias + struct.pack("!2HIH", 1, 1, 60, 4) + bytes([127, 0, 0, 1]))
        head = struct.pack("!6H", 0, 0x8180 | (FakeDns.code or (0 if name == "site.test" else 3)), 1, 2 if known else 0, 0, 0)
        self.answer(head + query[12:] + records, FakeDns.status)


class Site(_Quiet):
    heard: list[str] = []

    def do_GET(self):
        Site.heard.append(f"{self.path} {self.headers['Host']} {self.headers.get('Proxy-Authorization')}")
        self.answer(b"film" * 200_000)


@pytest.fixture
def servers(monkeypatch):
    running = []
    for handler in (FakeDns, Site):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        running.append(server)
    dns_port, site_port = (server.server_address[1] for server in running)

    class Plain(secure_dns._Connection):
        """The DNS server without its certificate."""

        def _connect(self):
            self._old = http.client.HTTPConnection(self._address, dns_port, timeout=2)
            self._old.connect()
            self._sock = self._old.sock
            return self._sock

    monkeypatch.setattr(secure_dns, "_Connection", Plain)
    FakeDns.asked, FakeDns.status, FakeDns.code, Site.heard = [], 200, 0, []
    yield DnsServer("https://dns.test/dns-query", ("127.0.0.1",)), site_port
    for server in running:
        server.shutdown()
        server.server_close()


@pytest.fixture
def proxy(servers):
    running = DnsProxy(Resolver(servers[0]), system=lambda host: ["127.0.0.1"] if host == "router" else [])
    yield running
    running.close()


def fetch(proxy: DnsProxy, address: str) -> bytes:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy.url, "https": proxy.url}))
    with opener.open(address, timeout=5) as response:
        return response.read()


def test_names_are_looked_up_once_with_the_chosen_server(servers):
    resolver = Resolver(servers[0])
    assert resolver.addresses("Site.test.") == ["127.0.0.1"] == resolver.addresses("site.test")
    assert sorted(FakeDns.asked) == [("site.test", 1), ("site.test", 28)]
    assert resolver.addresses("nowhere.test") == []
    FakeDns.asked.clear()
    Resolver(servers[0], ipv4_only=True).addresses("site.test")
    assert FakeDns.asked == [("site.test", 1)]


def test_a_server_that_fails_is_not_replaced_by_windows_dns(servers, proxy):
    _server, port = servers
    for status, code in ((500, 0), (200, 2)):
        FakeDns.status, FakeDns.code = status, code
        with pytest.raises(DnsError):
            Resolver(servers[0]).addresses("site.test")
        with pytest.raises(urllib.error.HTTPError) as refused:
            fetch(proxy, f"http://site.test:{port}/")
        assert refused.value.code == secure_dns.DNS_FAILED
        with pytest.raises(OSError, match="597") as tunnel:
            fetch(proxy, "https://site.test/")
        assert classify(str(tunnel.value)).category.key == "dns" == classify("HTTP Error 597: x").category.key
    assert Site.heard == []


def test_the_proxy_carries_plain_and_encrypted_requests(servers, proxy):
    _server, port = servers
    assert len(fetch(proxy, f"http://site.test:{port}/film?part=1")) == 800_000
    assert Site.heard == [f"/film?part=1 site.test:{port} None"], "the proxy's own word stays with it"
    tunnel = http.client.HTTPConnection("127.0.0.1", proxy._server.server_address[1], timeout=5)
    tunnel.set_tunnel("site.test", port, {"Proxy-Authorization": "Basic " + secure_dns._basic(proxy._word)})
    tunnel.request("GET", "/tunnelled")
    assert len(tunnel.getresponse().read()) == 800_000
    tunnel.close()


def test_home_names_and_addresses_need_no_server(servers, proxy):
    _server, port = servers
    assert fetch(proxy, f"http://router:{port}/") and fetch(proxy, f"http://127.0.0.1:{port}/")
    assert FakeDns.asked == []


def test_other_programs_cant_use_the_proxy(servers, proxy):
    plain = f"http://127.0.0.1:{proxy._server.server_address[1]}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": plain}))
    with pytest.raises(urllib.error.HTTPError) as refused:
        opener.open(f"http://site.test:{servers[1]}/", timeout=5)
    assert refused.value.code == 407 and FakeDns.asked == Site.heard == []


def test_the_settings_choose_the_server(monkeypatch):
    assert chosen_server({}) is None and chosen_server({"dns": "auto"}) is None
    assert chosen_server({"dns": "quad9"}).addresses[0] == "9.9.9.10"
    assert chosen_server({"dns": "quad9", "proxy": "http://proxy.test:8080"}) is None
    assert chosen_server({"dns": "custom", "dns_custom": " https://dns.test/q "}) == DnsServer("https://dns.test/q")
    assert proxy_for({"dns": "quad9", "proxy": "http://proxy.test:8080"}) == "http://proxy.test:8080" and proxy_for({}) == ""
    monkeypatch.setattr(secure_dns, "_proxy", None)
    first = proxy_for({"dns": "quad9"})
    running = secure_dns._proxy
    assert running is not None
    try:
        # A download that has started keeps its proxy, which then asks the new server.
        assert proxy_for({"dns": "google", "force_ipv4": True}) == first
        assert running.resolver.server.url == "https://dns.google/dns-query" and running.resolver.ipv4_only
    finally:
        running.close()


def test_the_browser_gets_the_servers_own_addresses():
    assert json.loads(DnsServer("https://dns.test/q", ("192.0.2.1",)).for_browser()) == {
        "servers": [{"template": "https://dns.test/q", "endpoints": [{"ips": ["192.0.2.1"]}]}]}


@pytest.mark.parametrize("address", ["", "dns.test", "http://dns.test/q", "https://", "https://a@dns.test/", "https://dns.test/ q",
                                     "https://dns.test:x/", "https://dns.test/{?dns}"])
def test_addresses_that_are_no_dns_server(address):
    with pytest.raises(ValueError):
        check_server(address)


class Heard:
    """A socket that reads from what the server says, a few bytes at a time, and keeps what it is told."""

    def __init__(self, says: bytes) -> None:
        self.says, self.told = says, b""

    def recv(self, size: int) -> bytes:
        piece, self.says = self.says[:min(size, 5)], self.says[min(size, 5):]
        return piece

    def sendall(self, data: bytes) -> None:
        self.told += data


def test_http2_questions_and_answers():
    frame, long = secure_dns._frame, "x" * 300
    assert secure_dns._text("ab") == b"\x02ab" and secure_dns._text(long)[:3] == bytes([127, 0xAD, 0x01])
    other = frame(0, 1, 9, b"another stream's")
    settings, head = frame(4, 0, 0, b""), frame(1, 4, 1, b"\x3f\xe1\x1f\x88more")
    connection = secure_dns._Connection("dns.test", 443, "192.0.2.1")
    connection._sock = socket = Heard(settings + other + head + frame(0, 8, 1, b"\x02ans..") + frame(0, 1, 1, b"wer"))
    assert connection.ask("/q", b"question") == b"answer"
    assert b"\x05:path\x02/q" in socket.told and frame(0, 1, 1, b"question") in socket.told
    assert socket.told.endswith(frame(4, 1, 0, b"")), "the server's settings are taken note of"
    for refusal in (frame(1, 4, 3, b"\x8d"), frame(3, 0, 3, b"\0" * 4), frame(7, 0, 0, b"\0" * 8), b""):
        connection._sock, connection._stream = Heard(refusal), 1
        with pytest.raises(OSError):
            connection.ask("/q", b"question")
