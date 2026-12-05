"""
SSRF-safe outbound HTTP.

Any request made on behalf of a user-supplied URL (recipe import, image
download by URL) MUST go through fetch_external(). Never call requests.get()
or urllib.request.urlopen() directly on user input.

Guarantees
----------
* http / https only — blocks file://, ftp://, gopher:// and friends.
* Every address the hostname resolves to must be public — blocks loopback,
  private ranges, link-local (169.254.169.254 cloud metadata), multicast,
  reserved and unspecified addresses, including IPv4-mapped IPv6 forms.
* Redirects are followed manually and each hop is re-validated, so an
  allowed host cannot bounce the request to an internal one.
* The response body is hard-capped; oversized bodies are abandoned mid-stream.
* The whole download has a wall-clock deadline, so a server that drips bytes
  cannot pin a worker.
* URLs that different parsers could read differently (backslashes, userinfo,
  whitespace/control characters) are refused, and the host urllib3 will
  actually connect to must equal the host that was validated. Without this,
  "http://127.0.0.1\\@example.com/" validated as example.com but connected
  to loopback.

Residual risk: a DNS name whose record flips between the validation lookup and
the connection (DNS rebinding) is not defeated by name-based validation. That
requires attacker-controlled DNS with a near-zero TTL and precise timing.
"""
import ipaddress
import re
import socket
import time
from urllib.parse import urljoin, urlparse

import requests
from urllib3.util import parse_url

_ALLOWED_SCHEMES = {"http", "https"}
_MAX_REDIRECTS   = 3
_TIMEOUT         = 10
_CHUNK           = 64 * 1024
_DEADLINE        = 20   # seconds for the entire fetch, redirects included
_NAT64           = ipaddress.ip_network("64:ff9b::/96")

# Backslash, whitespace and control characters are where URL parsers disagree
_AMBIGUOUS_RE = re.compile(r"[\\\s\x00-\x1f\x7f]")


class UnsafeURLError(ValueError):
    """A user-supplied URL that must not be fetched."""


def _ip_is_public(raw: str) -> bool:
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    # IPv6 forms that carry an IPv4 address must be judged on that address:
    # ::ffff:a.b.c.d (mapped), 2002::/16 (6to4), Teredo, and NAT64 64:ff9b::/96
    # (which Python itself counts as global).
    if ip.version == 6:
        embedded = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if embedded is None and ip in _NAT64:
            embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if embedded is not None:
            ip = embedded
    # is_global also excludes CGNAT 100.64/10 (Tailscale), documentation and
    # benchmarking ranges, which a deny-list misses
    return ip.is_global and not ip.is_multicast


def _validate(url: str) -> None:
    """Raise UnsafeURLError unless url is http(s) and resolves only to public IPs."""
    if not isinstance(url, str) or _AMBIGUOUS_RE.search(url):
        raise UnsafeURLError("URL contains characters that are not allowed")

    parsed = urlparse(url)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES:
        raise UnsafeURLError("only http and https URLs are allowed")
    if "@" in parsed.netloc:
        raise UnsafeURLError("credentials in URLs are not allowed")

    host = parsed.hostname
    if not host:
        raise UnsafeURLError("URL has no host")

    # The host we validate must be the host requests/urllib3 will connect to
    try:
        prepared = requests.Request("GET", url).prepare().url
        actual   = (parse_url(prepared).host or "").strip("[]").lower()
    except Exception:
        raise UnsafeURLError("URL could not be parsed") from None
    expected = host.lower()
    try:
        # requests punycodes internationalised names; compare like with like
        expected = expected.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    if actual != expected:
        raise UnsafeURLError("URL host is ambiguous")

    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, ValueError):
        raise UnsafeURLError("host could not be resolved") from None
    if not infos:
        raise UnsafeURLError("host could not be resolved")

    for info in infos:
        if not _ip_is_public(info[4][0]):
            raise UnsafeURLError("URL resolves to a non-public address")


def fetch_external(url: str, *, max_bytes: int, headers: dict | None = None) -> tuple[bytes, str]:
    """
    Fetch a user-supplied URL. Returns (body, content_type).

    Raises UnsafeURLError for a URL we refuse to touch, or
    requests.RequestException for an ordinary network/HTTP failure.
    """
    current   = url
    redirects = 0
    deadline  = time.monotonic() + _DEADLINE

    while True:
        if time.monotonic() > deadline:
            raise UnsafeURLError("fetch took too long")
        _validate(current)
        resp = requests.get(
            current,
            headers=headers or {},
            timeout=_TIMEOUT,
            allow_redirects=False,
            stream=True,
        )
        try:
            if resp.is_redirect or resp.is_permanent_redirect:
                location = resp.headers.get("Location")
                if not location:
                    raise UnsafeURLError("redirect without a target")
                redirects += 1
                if redirects > _MAX_REDIRECTS:
                    raise UnsafeURLError("too many redirects")
                current = urljoin(current, location)
                continue

            resp.raise_for_status()

            body = bytearray()
            for chunk in resp.iter_content(_CHUNK):
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise UnsafeURLError("response body too large")
                if time.monotonic() > deadline:
                    raise UnsafeURLError("fetch took too long")

            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            return bytes(body), ctype
        finally:
            resp.close()
