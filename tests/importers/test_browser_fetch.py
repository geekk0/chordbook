from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest

from app.importers import browser_fetch
from app.importers.ssrf import FetchError, UnsafeUrlError

PUBLIC = "http://93.184.216.34/song"


class FakeResponse:
    def __init__(
        self,
        status: int = 200,
        body: bytes = b"<html>ok</html>",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status
        self.headers = {"content-type": "text/html; charset=utf-8", **(headers or {})}
        self.encoding = "utf-8"
        self._body = body

    async def aiter_content(self) -> AsyncIterator[bytes]:
        for i in range(0, len(self._body), 4):
            yield self._body[i : i + 4]


class FakeSession:
    responses: list[FakeResponse] = []
    requested: list[str] = []

    def __class_getitem__(cls, _item: object) -> type["FakeSession"]:
        return cls

    async def __aenter__(self) -> "FakeSession":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        return None

    @asynccontextmanager
    async def stream(self, _method: str, url: str, **kwargs: Any) -> AsyncIterator[FakeResponse]:
        assert kwargs["allow_redirects"] is False  # every hop must be validated by us
        FakeSession.requested.append(url)
        yield FakeSession.responses.pop(0)


@pytest.fixture(autouse=True)
def _fake_session(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeSession.responses = []
    FakeSession.requested = []
    monkeypatch.setattr(browser_fetch, "AsyncSession", FakeSession)
    monkeypatch.setattr(browser_fetch, "MIN_INTERVAL_SECONDS", 0.0)


async def test_returns_body() -> None:
    FakeSession.responses = [FakeResponse()]
    assert await browser_fetch.fetch_text_as_browser(PUBLIC) == "<html>ok</html>"


async def test_follows_redirect_and_validates_each_hop() -> None:
    FakeSession.responses = [FakeResponse(302, headers={"location": "/other"}), FakeResponse()]
    await browser_fetch.fetch_text_as_browser(PUBLIC)
    assert FakeSession.requested == [PUBLIC, "http://93.184.216.34/other"]


async def test_redirect_to_private_address_is_blocked() -> None:
    FakeSession.responses = [FakeResponse(302, headers={"location": "http://127.0.0.1/admin"})]
    with pytest.raises(UnsafeUrlError):
        await browser_fetch.fetch_text_as_browser(PUBLIC)
    assert FakeSession.requested == [PUBLIC]


async def test_redirect_loop_is_capped() -> None:
    FakeSession.responses = [FakeResponse(302, headers={"location": PUBLIC}) for _ in range(10)]
    with pytest.raises(FetchError, match="redirects"):
        await browser_fetch.fetch_text_as_browser(PUBLIC)


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse(403),
        FakeResponse(headers={"content-type": "application/pdf"}),
        FakeResponse(302),
    ],
)
async def test_bad_responses_raise_fetch_error(response: FakeResponse) -> None:
    FakeSession.responses = [response]
    with pytest.raises(FetchError):
        await browser_fetch.fetch_text_as_browser(PUBLIC)


async def test_size_limit() -> None:
    FakeSession.responses = [FakeResponse(body=b"x" * 100)]
    with pytest.raises(FetchError, match="larger"):
        await browser_fetch.fetch_text_as_browser(PUBLIC, max_bytes=50)
