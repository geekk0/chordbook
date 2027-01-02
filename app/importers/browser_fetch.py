"""Fetching pages that sit behind bot protection (Cloudflare) with a browser TLS fingerprint.

Same safety rules as `fetch_public_text` (every hop validated, size limit, content-type
check), but the transport is curl_cffi impersonating Chrome, because plain httpx gets
challenged by Ultimate Guitar. Requests are spaced out process-wide: a live site's rate
limit is unknown, so be conservative.
"""

import asyncio
import time
from typing import cast
from urllib.parse import urljoin

from curl_cffi.requests import AsyncSession, BrowserTypeLiteral, Response
from curl_cffi.requests.exceptions import RequestException

from app.importers.ssrf import (
    ALLOWED_CONTENT_TYPES,
    DEFAULT_MAX_BYTES,
    MAX_REDIRECTS,
    FetchError,
    validate_public_url,
)

IMPERSONATE: BrowserTypeLiteral = "chrome124"
MIN_INTERVAL_SECONDS = 2.0

_lock = asyncio.Lock()
_last_request = 0.0


async def _pace() -> None:
    global _last_request
    async with _lock:
        wait = _last_request + MIN_INTERVAL_SECONDS - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request = time.monotonic()


async def fetch_text_as_browser(
    url: str, *, max_bytes: int = DEFAULT_MAX_BYTES, request_timeout: float = 15.0
) -> str:
    try:
        async with AsyncSession[Response]() as session:
            current = url
            for _ in range(MAX_REDIRECTS + 1):
                await validate_public_url(current)
                await _pace()
                async with session.stream(
                    "GET",
                    current,
                    impersonate=IMPERSONATE,
                    allow_redirects=False,
                    timeout=request_timeout,
                ) as response:
                    if 300 <= response.status_code < 400:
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
                    # curl_cffi leaves the chunk type of aiter_content() unannotated
                    async for chunk in response.aiter_content():  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
                        body.extend(cast(bytes, chunk))
                        if len(body) > max_bytes:
                            raise FetchError(f"response larger than {max_bytes} bytes")
                    return body.decode(response.encoding or "utf-8", errors="replace")
    except RequestException as exc:  # cannot connect, timed out, broken connection
        raise FetchError("the site did not answer") from exc
    raise FetchError(f"more than {MAX_REDIRECTS} redirects")
