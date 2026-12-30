from collections.abc import Callable

import httpx
import pytest

from app.api.imports import get_fetcher, get_plain_fetcher
from app.importers.base import FetchText
from app.importers.ssrf import FetchError, UnsafeUrlError
from app.main import app
from tests.importers.test_generic import SHEET, page
from tests.importers.test_ultimate_guitar import URL, make_page


def _use_fetcher(
    result: str | Exception, dependency: Callable[[], FetchText] = get_fetcher
) -> list[str]:
    calls: list[str] = []

    async def fetch(url: str) -> str:
        calls.append(url)
        if isinstance(result, Exception):
            raise result
        return result

    app.dependency_overrides[dependency] = lambda: fetch
    return calls


@pytest.fixture(autouse=True)
def _clear_overrides() -> None:
    app.dependency_overrides.pop(get_fetcher, None)
    app.dependency_overrides.pop(get_plain_fetcher, None)


async def test_import_returns_preview(client: httpx.AsyncClient) -> None:
    calls = _use_fetcher(make_page())
    response = await client.post("/api/import", json={"url": URL})
    assert response.status_code == 200
    body = response.json()
    assert (body["title"], body["artist"], body["source_url"]) == ("Some Song", "Someone", URL)
    assert "[ch]" not in body["content"]
    assert calls == [URL]
    # preview only: nothing is stored
    assert (await client.get("/api/songs")).json() == []


async def test_other_sites_use_generic_importer_with_plain_fetcher(
    client: httpx.AsyncClient,
) -> None:
    ug_calls = _use_fetcher("<html>should not be used</html>")
    plain_calls = _use_fetcher(page(f"<pre>{SHEET}</pre>"), get_plain_fetcher)
    response = await client.post("/api/import", json={"url": "https://example.com/song"})
    assert response.status_code == 200
    body = response.json()
    assert (body["title"], body["artist"]) == ("Song", "Artist")
    assert body["content"] == SHEET.strip()
    assert plain_calls == ["https://example.com/song"]
    assert ug_calls == []


async def test_generic_page_without_sheet_is_502(client: httpx.AsyncClient) -> None:
    _use_fetcher(page("<p>nothing here</p>"), get_plain_fetcher)
    response = await client.post("/api/import", json={"url": "https://example.com/song"})
    assert response.status_code == 502


async def test_ultimate_guitar_preview_says_what_kind_of_page_it_is(
    client: httpx.AsyncClient,
) -> None:
    _use_fetcher(make_page())
    body = (await client.post("/api/import", json={"url": URL})).json()
    assert "tab_type" in body
    _use_fetcher(page(f"<pre>{SHEET}</pre>"), get_plain_fetcher)
    other = (await client.post("/api/import", json={"url": "https://example.com/song"})).json()
    assert other["tab_type"] == ""  # a generic page has no such notion


async def test_paste_text_returns_normalized_preview(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/import/text",
        json={"text": "  Am   F  \r\n  la la\r\n", "title": " Song ", "artist": ""},
    )
    assert response.status_code == 200
    assert response.json() == {
        "title": "Song",
        "artist": "",
        "content": "Am   F\nla la",
        "source_url": "",
        "tab_type": "",
    }


@pytest.mark.parametrize("payload", [{"text": ""}, {"text": "x" * 50_001}])
async def test_paste_text_validation(client: httpx.AsyncClient, payload: dict[str, str]) -> None:
    assert (await client.post("/api/import/text", json=payload)).status_code == 422


async def test_paste_text_requires_token(client: httpx.AsyncClient) -> None:
    client.headers.pop("Authorization")
    assert (await client.post("/api/import/text", json={"text": "Am"})).status_code == 401


@pytest.mark.parametrize(
    ("error", "status"),
    [(UnsafeUrlError("non-public address"), 400), (FetchError("unexpected status 403"), 502)],
)
async def test_fetch_errors_map_to_http(
    client: httpx.AsyncClient, error: Exception, status: int
) -> None:
    _use_fetcher(error)
    response = await client.post("/api/import", json={"url": URL})
    assert response.status_code == status
    assert str(error) in response.json()["detail"]


async def test_unparsable_page_is_502(client: httpx.AsyncClient) -> None:
    _use_fetcher("<html>Just a moment...</html>")
    assert (await client.post("/api/import", json={"url": URL})).status_code == 502


async def test_rejects_non_http_url_and_requires_token(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/import", json={"url": "file:///etc/passwd"})).status_code == 422
    client.headers.pop("Authorization")
    assert (await client.post("/api/import", json={"url": URL})).status_code == 401


# ---- batch import: planning, bookmarks, and the way a refusal differs from a missing page

UG = "https://tabs.ultimate-guitar.com/tab"


async def test_plan_classifies_dedupes_and_does_not_fetch(client: httpx.AsyncClient) -> None:
    calls = _use_fetcher(make_page())
    urls = [
        f"{UG}/a/one-chords-1",
        f"{UG}/a/one-chords-1?utm_source=x",  # the same song
        f"{UG}/a/two-tabs-2",
        "https://example.com/song",
        "javascript:alert(1)",
    ]
    response = await client.post("/api/import/plan", json={"urls": urls})
    assert response.status_code == 200
    items = response.json()["items"]
    assert [(i["url"], i["kind"]) for i in items] == [
        (f"{UG}/a/one-chords-1", "ug-chords"),
        (f"{UG}/a/two-tabs-2", "ug-other"),
        ("https://example.com/song", "other"),
    ]
    assert all(i["known_song_id"] is None for i in items)
    assert calls == []  # planning never touches the network


async def test_plan_marks_links_that_are_already_a_songs_source(client: httpx.AsyncClient) -> None:
    saved = f"{UG}/a/one-chords-1"
    created = await client.post(
        "/api/songs", json={"title": "One", "content": "Am F", "source_urls": [saved]}
    )
    song_id = created.json()["id"]
    response = await client.post("/api/import/plan", json={"urls": [saved, f"{UG}/a/new-chords-9"]})
    known = {i["url"]: i["known_song_id"] for i in response.json()["items"]}
    assert known == {saved: song_id, f"{UG}/a/new-chords-9": None}


async def test_plan_limits_and_auth(client: httpx.AsyncClient) -> None:
    too_many = [f"https://example.com/{i}" for i in range(501)]
    assert (await client.post("/api/import/plan", json={"urls": too_many})).status_code == 422
    assert (await client.post("/api/import/plan", json={"urls": []})).json() == {"items": []}
    client.headers.pop("Authorization")
    assert (await client.post("/api/import/plan", json={"urls": []})).status_code == 401
    assert (await client.post("/api/import/bookmarks", json={"html": ""})).status_code == 401


async def test_bookmarks_file_becomes_a_classified_list(client: httpx.AsyncClient) -> None:
    html = (
        '<DL><DT><A HREF="https://tabs.ultimate-guitar.com/tab/oasis/wonderwall-chords-39080">'
        'Wonderwall</A><DT><A HREF="https://example.com/x">Other</A>'
        '<DT><A HREF="https://tabs.ultimate-guitar.com/tab/oasis/wonderwall-ukulele-5">Uke</A></DL>'
    )
    response = await client.post("/api/import/bookmarks", json={"html": html})
    assert response.status_code == 200
    items = response.json()["items"]
    assert [(i["title"], i["kind"]) for i in items] == [
        ("Wonderwall", "ug-chords"),
        ("Other", "other"),
        ("Uke", "ug-other"),
    ]


async def test_oversized_bookmarks_file_is_rejected(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/import/bookmarks", json={"html": "x" * 3_000_001})
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("site_status", "our_status"),
    [(403, 429), (429, 429), (503, 429), (404, 404), (410, 404), (500, 502), (None, 502)],
)
async def test_a_refusing_site_is_told_apart_from_a_missing_page(
    client: httpx.AsyncClient, site_status: int | None, our_status: int
) -> None:
    _use_fetcher(FetchError(f"unexpected status {site_status}", status=site_status))
    response = await client.post("/api/import", json={"url": URL})
    assert response.status_code == our_status
