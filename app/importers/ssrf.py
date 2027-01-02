"""Safe fetching of user-supplied URLs.

Importing a song "by link" makes the server request an address chosen by the
user, which is the textbook SSRF setup: without checks, a link to
http://169.254.169.254/ or http://localhost:5432/ turns the app into a probe of
its own network. Every hop (including redirects) is validated before it is
requested.

Known limitation: the hostname is resolved here for validation and again by
the HTTP client when connecting, so a DNS-rebinding attacker controlling the
domain could answer differently the second time. Closing that fully needs the
connection pinned to the validated IP (custom transport); acceptable for a
single-user deployment, worth revisiting before exposing this publicly.
"""

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

MAX_REDIRECTS = 3
DEFAULT_MAX_BYTES = 2_000_000
_ALLOWED_PORTS = {None, 80, 443}
ALLOWED_CONTENT_TYPES = ("text/html", "text/plain", "application/xhtml+xml")


class UnsafeUrlError(ValueError):
    """The URL points somewhere the importer must never fetch from."""


class FetchError(RuntimeError):
    """The URL was safe but could not be fetched (size, type, status, redirects).

    `status` is the HTTP status the site answered with, when it was the status that failed.
    """

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _ensure_public_ip(address: str) -> None:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if not ip.is_global or ip.is_multicast:
        raise UnsafeUrlError(f"non-public address: {address}")


async def validate_public_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        raise UnsafeUrlError(f"unsupported scheme: {parts.scheme!r}")
    if not parts.hostname:
        raise UnsafeUrlError("missing host")
    if parts.username or parts.password:
        raise UnsafeUrlError("credentials in URL are not allowed")
    try:
        port = parts.port
    except ValueError as exc:
        raise UnsafeUrlError("invalid port") from exc
    if port not in _ALLOWED_PORTS:
        raise UnsafeUrlError(f"port not allowed: {port}")

    host = parts.hostname
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        _ensure_public_ip(host)
        return

    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM
        )
    except socket.gaierror as exc:
        raise UnsafeUrlError(f"cannot resolve host: {host}") from exc
    for info in infos:
        _ensure_public_ip(str(info[4][0]))


async def fetch_public_text(
    url: str,
    *,
    client: httpx.AsyncClient | None = None,
    max_bytes: int = DEFAULT_MAX_BYTES,
    request_timeout: float = 10.0,
) -> str:
    """GET a public page and return its text, validating every redirect hop."""
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=request_timeout, follow_redirects=False)
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            await validate_public_url(current)
            async with http.stream("GET", current) as response:
                if response.is_redirect:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("redirect without Location header")
                    current = urljoin(current, location)
                    continue
                if response.status_code != 200:
                    raise FetchError(
                        f"unexpected status {response.status_code}", status=response.status_code
                    )
                content_type = response.headers.get("content-type", "").lower()
                if not content_type.startswith(ALLOWED_CONTENT_TYPES):
                    raise FetchError(f"unsupported content type: {content_type!r}")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise FetchError(f"response larger than {max_bytes} bytes")
                return body.decode(response.encoding or "utf-8", errors="replace")
        raise FetchError(f"more than {MAX_REDIRECTS} redirects")
    except httpx.HTTPError as exc:  # cannot connect, timed out, broken connection
        raise FetchError("the site did not answer") from exc
    finally:
        if owns_client:
            await http.aclose()
