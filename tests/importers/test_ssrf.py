import httpx
import pytest

from app.importers.ssrf import (
    FetchError,
    UnsafeUrlError,
    fetch_public_text,
    validate_public_url,
)

PUBLIC = "http://93.184.216.34"


class TestValidatePublicUrl:
    @pytest.mark.parametrize(
        "url",
        [
            "http://127.0.0.1/",
            "http://10.0.0.5/admin",
            "http://192.168.1.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://100.64.0.1/",
            "http://0.0.0.0/",
            "http://[::1]/",
            "http://[::ffff:127.0.0.1]/",
            "http://localhost/",
            "file:///etc/passwd",
            "ftp://93.184.216.34/file",
            "http://user:pass@93.184.216.34/",
            "http://93.184.216.34:5432/",
            "http:///no-host",
        ],
    )
    async def test_rejects_unsafe_urls(self, url: str) -> None:
        with pytest.raises(UnsafeUrlError):
            await validate_public_url(url)

    @pytest.mark.parametrize(
        "url", [f"{PUBLIC}/song", "https://93.184.216.34/song", f"{PUBLIC}:80/x"]
    )
    async def test_accepts_public_ip(self, url: str) -> None:
        await validate_public_url(url)


def _client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler, follow_redirects=False)


class TestFetchPublicText:
    async def test_returns_page_text(self) -> None:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200, text="Am F C G", headers={"content-type": "text/html"}
            )
        )
        async with _client(transport) as client:
            assert await fetch_public_text(f"{PUBLIC}/song", client=client) == "Am F C G"

    async def test_redirect_to_internal_address_is_blocked(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                302, headers={"location": "http://169.254.169.254/latest/meta-data/"}
            )

        async with _client(httpx.MockTransport(handler)) as client:
            with pytest.raises(UnsafeUrlError):
                await fetch_public_text(f"{PUBLIC}/song", client=client)

    async def test_redirect_loop_is_cut_off(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"location": f"{PUBLIC}/again"})

        async with _client(httpx.MockTransport(handler)) as client:
            with pytest.raises(FetchError, match="redirects"):
                await fetch_public_text(f"{PUBLIC}/song", client=client)

    async def test_oversized_response_is_rejected(self) -> None:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200, content=b"x" * 5_000, headers={"content-type": "text/plain"}
            )
        )
        async with _client(transport) as client:
            with pytest.raises(FetchError, match="larger"):
                await fetch_public_text(f"{PUBLIC}/big", client=client, max_bytes=1_000)

    async def test_non_text_content_type_is_rejected(self) -> None:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200, content=b"\x00", headers={"content-type": "application/zip"}
            )
        )
        async with _client(transport) as client:
            with pytest.raises(FetchError, match="content type"):
                await fetch_public_text(f"{PUBLIC}/file", client=client)


async def test_unreachable_site_is_a_fetch_error():
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("no answer", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as client:
        with pytest.raises(FetchError, match="did not answer"):
            await fetch_public_text("http://93.184.216.34/", client=client)
