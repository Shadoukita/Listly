"""
core/net.py `_validate` — SSRF guard (fixes #2 and #7).

socket.getaddrinfo is monkeypatched, so no test touches the network. Names in
FAKE_DNS resolve to the given address; IP literals resolve to themselves.
"""
import ipaddress
import socket

import pytest

import core.net
from core.net import UnsafeURLError, _ip_is_public, _validate

FAKE_DNS = {
    "example.com":     "93.184.216.34",
    "www.example.org": "93.184.215.14",
    "internal.lan":    "192.168.1.10",
    "rebind.test":     "127.0.0.1",
    "tailnet.test":    "100.101.102.103",
    "xn--bcher-kva.example": "93.184.216.34",   # bücher.example
}


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    calls = []

    def getaddrinfo(host, port, *args, **kwargs):
        calls.append(host)
        h = host.strip("[]").lower()
        try:
            h = h.encode("idna").decode("ascii")   # like the real resolver
        except UnicodeError:
            pass
        try:
            ip = ipaddress.ip_address(h)
        except ValueError:
            if h not in FAKE_DNS:
                raise socket.gaierror("no such host")
            ip = ipaddress.ip_address(FAKE_DNS[h])
        fam = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (str(ip), port))]

    monkeypatch.setattr(core.net.socket, "getaddrinfo", getaddrinfo)
    return calls


@pytest.mark.parametrize("url", [
    "http://example.com/",
    "https://example.com/recipe/123?x=1#frag",
    "https://www.example.org:8443/a.jpg",
    "http://93.184.216.34/",
    "HTTPS://EXAMPLE.COM/",
    "https://bücher.example/",
])
def test_public_urls_pass(url):
    _validate(url)


@pytest.mark.parametrize("url", [
    # parser-differential / userinfo
    "http://127.0.0.1\\@example.com/",
    "http://127.0.0.1:8080\\@example.com/",
    "http://example.com\\@127.0.0.1/",
    "http://user:pass@example.com/",
    "http://user@example.com/",
    "http://127.0.0.1@example.com/",
    "http://example.com@127.0.0.1/",
    # whitespace / control characters
    "http://example.com /",
    " http://example.com/",
    "http://example.com/\n",
    "http://exa\tmple.com/",
    "http://example.com/\x00",
    # schemes
    "file:///etc/passwd",
    "ftp://example.com/",
    "gopher://example.com/",
    "javascript:alert(1)",
    "//example.com/",
    "example.com",
    "http:///nohost",
    # loopback / private / link-local / metadata
    "http://127.0.0.1/",
    "http://localhost/",
    "http://0.0.0.0/",
    "http://10.0.0.1/",
    "http://192.168.1.1/",
    "http://172.16.0.1/",
    "http://169.254.169.254/latest/meta-data/",
    "http://internal.lan/",
    "http://rebind.test/",
    # non-global ranges (fix #7)
    "http://100.64.0.1/",
    "http://tailnet.test/",
    "http://198.18.0.1/",           # benchmarking
    "http://192.0.2.1/",            # documentation
    "http://224.0.0.1/",            # multicast
    # IPv6 and IPv4-embedding forms
    "http://[::1]/",
    "http://[fe80::1]/",
    "http://[fc00::1]/",
    "http://[::ffff:127.0.0.1]/",
    "http://[64:ff9b::7f00:1]/",     # NAT64 of 127.0.0.1
    "http://[64:ff9b::a9fe:a9fe]/",  # NAT64 of 169.254.169.254
    "http://[2002:7f00:1::]/",       # 6to4 of 127.0.0.1
    "http://[2002:a9fe:a9fe::]/",    # 6to4 of 169.254.169.254
    # unresolvable
    "http://does-not-exist.invalid/",
])
def test_unsafe_urls_rejected(url):
    with pytest.raises(UnsafeURLError):
        _validate(url)


@pytest.mark.parametrize("value", [None, 5, b"http://example.com/", ["http://example.com/"]])
def test_non_string_rejected(value):
    with pytest.raises(UnsafeURLError):
        _validate(value)


def test_backslash_rejected_before_any_dns_lookup(fake_dns):
    with pytest.raises(UnsafeURLError):
        _validate("http://127.0.0.1:8080\\@example.com/")
    assert fake_dns == []


def test_any_non_public_record_fails_the_whole_host(monkeypatch):
    """A name with one public and one private A record must be refused."""
    def getaddrinfo(host, port, *a, **k):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port)),
        ]
    monkeypatch.setattr(core.net.socket, "getaddrinfo", getaddrinfo)
    with pytest.raises(UnsafeURLError):
        _validate("http://example.com/")


@pytest.mark.parametrize("ip,public", [
    ("8.8.8.8", True), ("2606:4700::1111", True),
    ("100.64.0.1", False), ("100.127.255.254", False),
    ("64:ff9b::7f00:1", False), ("64:ff9b::808:808", True),   # NAT64 of 8.8.8.8
    ("2002:7f00:1::", False), ("2002:808:808::", True),       # 6to4 of 8.8.8.8
    ("::ffff:10.0.0.1", False), ("::ffff:8.8.8.8", True),
    ("2001:0:4136:e378:8000:63bf:80ff:fffe", False),          # Teredo -> 127.0.0.1
    ("ff02::1", False), ("not-an-ip", False),
])
def test_ip_is_public(ip, public):
    assert _ip_is_public(ip) is public


def test_fetch_external_rejects_before_requesting(monkeypatch):
    """fetch_external must validate before requests.get is ever called."""
    called = []
    monkeypatch.setattr(core.net.requests, "get", lambda *a, **k: called.append(a) or None)
    with pytest.raises(UnsafeURLError):
        core.net.fetch_external("http://127.0.0.1\\@example.com/", max_bytes=10)
    assert called == []
