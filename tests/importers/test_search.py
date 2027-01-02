"""Search pages in the markup of each site (checked live on 2027-01-02), with invented songs."""

import html
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.api.imports import get_fetcher, get_plain_fetcher
from app.importers.search import FoundSong, search_song, select
from app.importers.ssrf import FetchError
from app.main import app


def ug_page(*items: dict[str, object]) -> str:
    store = {"store": {"page": {"data": {"results": list(items)}}}}
    content = html.escape(json.dumps(store, ensure_ascii=False), quote=True)
    return f'<div class="js-store" data-content="{content}"></div>'


def ug_item(song: str, artist: str, votes: int, number: int, kind: str = "Chords"):
    return {
        "song_name": song,
        "artist_name": artist,
        "type": kind,
        "votes": votes,
        "rating": 4.84106,
        "tab_url": f"https://tabs.ultimate-guitar.com/tab/x/{number}",
    }


CHORDIE = """
<a class="search-result-title search-result-song-link" href="/source-songs/7/">
<span id="s1">Paper Boats</span> <span class="search-result-artist">The Testers</span></a>
<a href="/songs/8/">Versions</a>
"""
GUITARTABS = """
<table><tr><td width="35%"><a href="/tabs/t/the_testers/">The Testers</a></td>
<td><a href="/tabs/t/the_testers/paper_boats_tab.html">Paper Boats Tab</a></td></tr>
<tr><td width="35%"><a href="/tabs/t/the_testers/">The Testers</a></td>
<td><a href="/tabs/t/the_testers/paper_boats_crd_ver_2.html">Paper Boats (ver 2) Chords</a></td>
</tr></table>
"""
PAGES = {
    "www.chordie.com": CHORDIE,
    "www.guitartabs.cc": GUITARTABS,
}


class Web:
    """Both fetchers; remembers what was asked."""

    def __init__(self, ug: str | Exception, pages: dict[str, str] | None = None) -> None:
        self.ug = ug
        self.pages = PAGES if pages is None else pages
        self.asked: list[str] = []

    async def browser(self, url: str) -> str:
        self.asked.append(url)
        if isinstance(self.ug, Exception):
            raise self.ug
        return self.ug

    async def plain(self, url: str) -> str:
        self.asked.append(url)
        host = urlsplit(url).hostname or ""
        if host not in self.pages:
            raise FetchError("unexpected status 403", status=403)
        return self.pages[host]


async def _search(web: Web, title: str, artist: str = "", *, everywhere: bool = False):
    return await search_song(
        title, artist, browser_fetch=web.browser, plain_fetch=web.plain, everywhere=everywhere
    )


async def test_ultimate_guitar_is_enough_when_it_has_the_song():
    web = Web(
        ug_page(
            {"marketing_type": "TabPro", "song_name": "Paper Boats"},
            ug_item("Paper Boats", "The Testers", 5, 1),
            ug_item("Paper Boats", "The Testers", 900, 2),
            ug_item("Paper Boats", "The Testers", 999, 3, "Tabs"),
        )
    )
    found = await _search(web, "paper boats")
    assert [(s.votes, s.rating) for s in found.songs] == [(900, 4.8), (5, 4.8)]
    assert len(web.asked) == 1
    assert not found.complete


@pytest.mark.parametrize(
    "ug", [ug_page(), "<html>Just a moment...</html>", FetchError("unexpected status 403")]
)
async def test_other_sites_are_asked_when_it_has_nothing(ug: str | Exception):
    found = await _search(Web(ug), "Paper Boats", "the testers")
    assert found.complete
    assert {(s.title, s.artist) for s in found.songs} == {("Paper Boats", "The Testers")}
    assert [s.url for s in found.songs] == [
        "https://www.chordie.com/source-songs/7/",
        "https://www.guitartabs.cc/tabs/t/the_testers/paper_boats_crd_ver_2.html",
    ]
    assert found.failed == ([] if ug == ug_page() else ["Ultimate Guitar"])


async def test_everywhere_keeps_ultimate_guitar_first():
    web = Web(ug_page(ug_item("Paper Boats", "The Testers", 1, 1)))
    found = await _search(web, "Paper Boats", everywhere=True)
    assert [s.site for s in found.songs][:2] == ["Ultimate Guitar", "chordie.com"]
    assert len(found.songs) == 3


async def test_silent_and_changed_sites_do_not_spoil_the_search():
    pages = {"www.chordie.com": CHORDIE}
    found = await _search(Web(ug_page(), pages), "Paper Boats")
    assert [s.site for s in found.songs] == ["chordie.com"]
    assert found.failed == ["guitartabs.cc"]


async def test_title_and_artist_reach_the_sites():
    web = Web(ug_page())
    await _search(web, "Бумажный кораблик", "Тест")
    queries = {urlsplit(u).hostname: parse_qs(urlsplit(u).query) for u in web.asked}
    assert queries["www.ultimate-guitar.com"]["value"] == ["Бумажный кораблик Тест"]
    assert queries["www.chordie.com"]["query"] == ["Бумажный кораблик Тест"]
    assert queries["www.guitartabs.cc"]["song"] == ["Бумажный кораблик"]
    assert queries["www.guitartabs.cc"]["band"] == ["Тест"]


def _song(title: str, artist: str = "The Testers", votes: int = 0, url: str = "") -> FoundSong:
    return FoundSong(title, artist, url or f"{title}/{artist}/{votes}", "site", votes)


def test_select_drops_what_was_not_asked_for():
    songs = [_song("Paper Boats"), _song("Paper Planes"), _song("Paper Boats", "Somebody Else")]
    assert select(songs, "paper boats", "") == [songs[0], songs[2]]
    assert select(songs, "paper boats", "testers") == [songs[0]]


def test_select_forgives_typos_yo_and_apostrophes():
    assert select([_song("Звёздная пыль")], "звездная пыл", "")
    assert select([_song("Don't Sink")], "dont sink", "")


def test_select_finds_the_artist_named_in_a_cover():
    assert select([_song("Кораблик (Тест cover)", "Другие")], "кораблик", "тест")


def test_select_puts_the_exact_title_first_and_limits_versions():
    live = _song("Paper Boats Live", votes=999)
    versions = [_song("Paper Boats", votes=n) for n in (1, 4, 3, 2)]
    assert select([live, *versions, versions[1]], "Paper Boats", "") == [
        *(versions[1], versions[2], versions[3]),
        live,
    ]


async def test_endpoint(client: httpx.AsyncClient):
    web = Web(ug_page(ug_item("Paper Boats", "The Testers", 9, 1)))
    app.dependency_overrides[get_fetcher] = lambda: web.browser
    app.dependency_overrides[get_plain_fetcher] = lambda: web.plain
    try:
        response = await client.post("/api/import/search", json={"title": " Paper Boats "})
        empty = await client.post("/api/import/search", json={"title": "  "})
    finally:
        app.dependency_overrides.pop(get_fetcher)
        app.dependency_overrides.pop(get_plain_fetcher)
    assert response.status_code == 200
    assert response.json() == {
        "songs": [
            {
                "title": "Paper Boats",
                "artist": "The Testers",
                "url": "https://tabs.ultimate-guitar.com/tab/x/1",
                "site": "Ultimate Guitar",
                "votes": 9,
                "rating": 4.8,
            }
        ],
        "failed": [],
        "complete": False,
    }
    assert empty.status_code == 422
