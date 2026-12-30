# Copyright © 2025 Zubin Qayam — ZQAutoNXG Powered by ZQ AI LOGIC
# Licensed under the Apache License, Version 2.0

"""Careful web requests.

Automations fetch addresses that people type in, so every request, redirects
included, is checked before it is sent: only http and https, a size and time
limit, and no addresses inside the private network unless the owner allows it.
The connection goes to the very address that was checked.
"""

from __future__ import annotations

import gzip
import http.client
import io
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import zlib
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit
from urllib.request import getproxies, proxy_bypass

MAX_BYTES = 3 * 1024 * 1024
TOO_LARGE = "That page is too large to read (over 3 MB)."
MAX_REDIRECTS = 5
USER_AGENT = "ZQAutoNXG/7 (personal automation)"


class WebError(Exception):
    """A web request that could not be completed, in words for the user."""


class BlockedAddressError(WebError):
    """The address is not one that automations may open."""


@dataclass
class WebResponse:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes
    elapsed_ms: int
    text: str = field(init=False)

    def __post_init__(self) -> None:
        self.text = decode_text(self.body, self.headers.get("content-type", ""))

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 400

    def json(self) -> object:
        try:
            return json.loads(self.text)
        except ValueError as exc:
            raise WebError("The website did not answer with readable data.") from exc


def decode_text(body: bytes, content_type: str) -> str:
    match = re.search(r"charset=[\"']?([\w-]+)", content_type, re.I)
    if not match:
        match = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", body[:2048], re.I)
    name = match.group(1) if match else "utf-8"
    if isinstance(name, bytes):
        name = name.decode("ascii", "replace")
    try:
        return body.decode(name, "replace")
    except LookupError:
        return body.decode("utf-8", "replace")


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour
        if inner is None and ip in ipaddress.ip_network("64:ff9b::/96"):
            inner = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return _is_public(str(inner))
        if ip.teredo:
            return False
    return ip.is_global and not ip.is_multicast


def _resolve(host: str, port: int) -> list[str]:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as exc:
        raise WebError(f"Could not find a website called {host}.") from exc
    return list(dict.fromkeys(str(item[4][0]) for item in found))


def _tls_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


class _PinnedHTTP(http.client.HTTPConnection):
    """An http(s) connection that goes to one checked address."""

    def __init__(self, host: str, port: int, address: str, tls: bool, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._address, self._tls = address, tls

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)
        if self._tls:
            self.sock = _tls_context().wrap_socket(self.sock, server_hostname=self.host)


def check_url(url: str) -> str:
    """Return a tidy address, or say plainly what is wrong with it."""
    url = (url or "").strip()
    if not url:
        raise WebError("Enter a website address.")
    if "://" not in url:
        url = f"https://{url}"
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        raise BlockedAddressError("Only http and https addresses can be opened.")
    if not parts.hostname:
        raise WebError("That does not look like a website address.")
    if parts.username or parts.password:
        raise BlockedAddressError("Leave user names and passwords out of the address.")
    if re.search(r"(^|\.)(\d+|0x[0-9a-f]*)\.?$", parts.hostname):
        # Numbers are only taken as an ordinary address such as 93.184.216.34. Some
        # systems read others, such as 2130706433, as an address in disguise.
        try:
            ipaddress.IPv4Address(parts.hostname)
        except ValueError as exc:
            raise BlockedAddressError(
                "That is not an ordinary website address."
            ) from exc
    try:
        _ = parts.port
    except ValueError as exc:
        raise WebError("That does not look like a website address.") from exc
    if re.search(r"[\x00-\x20]", url):
        raise WebError("A website address cannot contain spaces.")
    return url


def _proxy_for(scheme: str, host: str) -> tuple[str, int] | None:
    proxy = getproxies().get(scheme)
    if not proxy or proxy_bypass(host):
        return None
    parts = urlsplit(proxy if "://" in proxy else f"http://{proxy}")
    if parts.scheme != "http" or not parts.hostname:
        return None
    return parts.hostname, parts.port or 80


def _open(
    url: str, timeout: float, allow_private: bool
) -> tuple[http.client.HTTPConnection, str]:
    parts = urlsplit(url)
    host = parts.hostname or ""
    tls = parts.scheme == "https"
    port = parts.port or (443 if tls else 80)
    proxy = _proxy_for(parts.scheme, host)
    try:
        addresses = _resolve(host, port)
    except WebError:
        # Behind a company proxy, names are often looked up by the proxy only.
        if proxy is None:
            raise
        addresses = []
    if not allow_private and not all(_is_public(item) for item in addresses):
        raise BlockedAddressError(
            f"{host} is on a private network. Turn on 'Allow addresses on my own "
            "network' in Settings if you want automations to reach it."
        )
    target = parts.path or "/"
    if parts.query:
        target += f"?{parts.query}"
    if proxy:
        if tls:
            connection = http.client.HTTPSConnection(
                *proxy, timeout=timeout, context=_tls_context()
            )
            connection.set_tunnel(host, port)
        else:
            connection = http.client.HTTPConnection(*proxy, timeout=timeout)
            target = url
        return connection, target
    last_error: Exception | None = None
    for address in addresses:
        connection = _PinnedHTTP(host, port, address, tls, timeout)
        try:
            connection.connect()
            return connection, target
        except ssl.SSLError:
            raise
        except OSError as exc:
            last_error = exc
    raise last_error or OSError("no address")


def _unpack(body: bytes, encoding: str, limit: int) -> bytes:
    try:
        if encoding == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as handle:
                body = handle.read(limit + 1)
        elif encoding == "deflate":
            body = zlib.decompressobj().decompress(body, limit + 1)
    except (OSError, EOFError, zlib.error) as exc:
        raise WebError("The website sent an answer that could not be read.") from exc
    if len(body) > limit:
        raise WebError(TOO_LARGE)
    return body


def _hang_up(sock: socket.socket, late: threading.Event) -> None:
    late.set()
    try:
        # Straight to the connection itself, also under https.
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass


def _read(
    response: http.client.HTTPResponse, limit: int, late: threading.Event
) -> bytes:
    """Read the whole answer, as it comes in, until the time or the size runs out."""
    expected = response.length
    chunks, size = [], 0
    while expected is None or size < expected:
        wanted = 65536 if expected is None else min(65536, expected - size)
        chunk = response.read1(wanted)
        if late.is_set():
            raise TimeoutError
        if not chunk:
            if expected is not None:
                raise WebError("The website's answer broke off halfway.")
            break
        size += len(chunk)
        if size > limit:
            raise WebError(TOO_LARGE)
        chunks.append(chunk)
    return b"".join(chunks)


def fetch(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: float = 20,
    allow_private: bool = False,
    max_bytes: int = MAX_BYTES,
) -> WebResponse:
    """Fetch an address safely, following a few redirects."""
    url = check_url(url)
    started = time.monotonic()
    deadline = started + timeout
    sent = {"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "gzip"}
    sent.update(headers or {})
    for _ in range(MAX_REDIRECTS + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise WebError(f"No answer within {timeout:g} seconds.")
        connection: http.client.HTTPConnection | None = None
        clock: threading.Timer | None = None
        late = threading.Event()
        try:
            connection, target = _open(url, remaining, allow_private)
            # The socket's own limit starts again with every byte, so a very slow
            # website is cut off by this clock instead.
            if connection.sock is None:
                connection.connect()
            clock = threading.Timer(
                max(0, deadline - time.monotonic()), _hang_up, [connection.sock, late]
            )
            clock.daemon = True
            clock.start()
            connection.request(method, target, body=body, headers=sent)
            response = connection.getresponse()
            received = {key.lower(): value for key, value in response.getheaders()}
            location = received.get("location")
            if response.status in {301, 302, 303, 307, 308} and location:
                following = check_url(urljoin(url, location))
                if urlsplit(following).netloc != urlsplit(url).netloc:
                    sent = {
                        key: value
                        for key, value in sent.items()
                        if key.lower() not in {"authorization", "cookie"}
                    }
                if response.status in {301, 302, 303} and method != "HEAD":
                    method, body = "GET", None
                    sent = {
                        key: value
                        for key, value in sent.items()
                        if key.lower() != "content-type"
                    }
                url = following
                continue
            content = _unpack(
                _read(response, max_bytes, late),
                received.get("content-encoding", ""),
                max_bytes,
            )
            return WebResponse(
                url=url,
                status=response.status,
                headers=received,
                body=content,
                elapsed_ms=round((time.monotonic() - started) * 1000),
            )
        except ssl.SSLCertVerificationError as exc:
            raise WebError(
                "The website's security certificate is not valid, so it was not opened."
            ) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise WebError(f"No answer within {timeout:g} seconds.") from exc
        except ConnectionRefusedError as exc:
            raise WebError("The website refused the connection.") from exc
        except (OSError, http.client.HTTPException) as exc:
            if late.is_set():
                raise WebError(f"No answer within {timeout:g} seconds.") from exc
            raise WebError("Could not connect to the website.") from exc
        finally:
            if clock is not None:
                clock.cancel()
            if connection is not None:
                connection.close()
    raise WebError("The website kept sending us to other addresses.")
