"""Find a song by title (and artist, if given) on the sites the importers can read.

Ultimate Guitar is asked first. The others are asked together, and only when it has nothing
suitable, did not answer, or the user wants more. What a site returns is checked against the
request, because most of them answer something loosely similar rather than nothing. The sites'
own search pages are used; their markup was checked live on 2027-01-02.
"""

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin

import httpx

from app.importers import ultimate_guitar
from app.importers.base import FetchText, ImportFailed
from app.importers.ssrf import FetchError, UnsafeUrlError

SITE_TIMEOUT_SECONDS = 15.0
MAX_RESULTS = 20
MAX_VERSIONS = 3  # of the same song on one site
_SIMILAR = 0.8  # a word may differ by a typo


@dataclass(frozen=True)
class FoundSong:
    title: str
    artist: str
    url: str
    site: str
    votes: int = 0
    rating: float = 0.0


@dataclass
class SearchResult:
    songs: list[FoundSong] = field(default_factory=list[FoundSong])
    failed: list[str] = field(default_factory=list[str])  # sites that did not answer
    complete: bool = False  # every site has been asked


@dataclass
class _Link:
    href: str
    classes: set[str]
    text: str = ""
    spans: list[str] = field(default_factory=list[str])


class _Links(HTMLParser):
    """Every <a> of a page with its text, and the text of each <span> inside it."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.links: list[_Link] = []
        self._open = False
        self._span = False
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a":
            classes = set((attributes.get("class") or "").split())
            self.links.append(_Link(attributes.get("href") or "", classes))
            self._open, self._span = True, False
        elif tag == "span" and self._open:
            self.links[-1].spans.append("")
            self._span = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._open = False
        elif tag == "span":
            self._span = False

    def handle_data(self, data: str) -> None:
        if self._open:
            self.links[-1].text += data
            if self._span:
                self.links[-1].spans[-1] += data


def _clean(text: str) -> str:
    return " ".join(text.split())


def _ultimate_guitar(body: str, base: str) -> list[FoundSong]:  # noqa: ARG001 - links are absolute
    found: list[FoundSong] = []
    for item in ultimate_guitar.parse_search_results(body):
        url, title = item.get("tab_url"), item.get("song_name")
        if item.get("type") != "Chords" or not isinstance(url, str) or not isinstance(title, str):
            continue  # tabs, bass, paid "official" versions and advertising
        if not ultimate_guitar.is_ultimate_guitar_url(url):
            continue
        found.append(
            FoundSong(
                title=title,
                artist=str(item.get("artist_name") or ""),
                url=url,
                site="Ultimate Guitar",
                votes=int(item.get("votes") or 0),
                rating=round(float(item.get("rating") or 0), 1),
            )
        )
    return found


def _chordie(body: str, base: str) -> list[FoundSong]:
    return [
        FoundSong(
            _clean(link.spans[0]), _clean(link.spans[1]), urljoin(base, link.href), "chordie.com"
        )
        for link in _Links(body).links
        if "search-result-song-link" in link.classes and len(link.spans) >= 2
    ]


_GUITARTABS_ARTIST = re.compile(r"^/tabs/[^/]+/[^/]+/$")
_GUITARTABS_SONG = re.compile(r"^/tabs/[^/]+/[^/]+/[^/]+_crd(?:_ver_\d+)?\.html$")
_GUITARTABS_SUFFIX = re.compile(r"(?: \(ver \d+\))? Chords$")


def _guitartabs(body: str, base: str) -> list[FoundSong]:
    found: list[FoundSong] = []
    artist = ""
    for link in _Links(body).links:  # a row is the artist's link, then the song's
        if _GUITARTABS_ARTIST.match(link.href):
            artist = _clean(link.text)
        elif _GUITARTABS_SONG.match(link.href):
            title = _GUITARTABS_SUFFIX.sub("", _clean(link.text))
            found.append(FoundSong(title, artist, urljoin(base, link.href), "guitartabs.cc"))
    return found


@dataclass(frozen=True)
class _Source:
    name: str
    url: Callable[[str, str], str]  # (title, artist) -> address of the search page
    parse: Callable[[str, str], list[FoundSong]]  # (body, address) -> songs


def _words(title: str, artist: str) -> str:
    return f"{title} {artist}".strip()


_FIRST = _Source(
    "Ultimate Guitar",
    lambda title, artist: (
        "https://www.ultimate-guitar.com/search.php?"
        + urlencode({"search_type": "title", "value": _words(title, artist)})
    ),
    _ultimate_guitar,
)
_OTHERS = (
    _Source(
        "chordie.com",
        lambda t, a: "https://www.chordie.com/search/?" + urlencode({"query": _words(t, a)}),
        _chordie,
    ),
    _Source(
        "guitartabs.cc",
        lambda t, a: (
            "https://www.guitartabs.cc/search.php?"
            + urlencode({"tabtype": "any", "band": a, "song": t})
        ),
        _guitartabs,
    ),
)


def _tokens(text: str) -> list[str]:
    text = re.sub(r"['’`]", "", text.lower().replace("ё", "е"))
    return re.findall(r"\w+", text)


def _has_words(wanted: list[str], text: str) -> bool:
    words = _tokens(text)
    return all(
        any(w == word or SequenceMatcher(None, w, word).ratio() >= _SIMILAR for word in words)
        for w in wanted
    )


def select(songs: list[FoundSong], title: str, artist: str) -> list[FoundSong]:
    """Keep what was asked for, best first: the exact title before longer ones ("... live"), then
    the version most people voted for. Sites without votes keep their own order."""
    wanted_title, wanted_artist = _tokens(title), _tokens(artist)
    fitting = [
        song
        for song in songs
        if _has_words(wanted_title, song.title)
        and _has_words(wanted_artist, f"{song.artist} {song.title}")
    ]
    fitting.sort(key=lambda song: (_tokens(song.title) != wanted_title, -song.votes))
    kept: list[FoundSong] = []
    versions: dict[tuple[str, ...], int] = {}
    urls: set[str] = set()
    for song in fitting:
        key = (song.site, *_tokens(song.title), "/", *_tokens(song.artist))
        if song.url in urls or versions.get(key, 0) >= MAX_VERSIONS:
            continue
        urls.add(song.url)
        versions[key] = versions.get(key, 0) + 1
        kept.append(song)
    return kept


async def _ask(
    source: _Source, fetch: FetchText, title: str, artist: str
) -> list[FoundSong] | None:
    """The suitable songs of one site, or None when it did not answer or its page has changed:
    one broken site must not spoil the search."""
    url = source.url(title, artist)
    try:
        body = await asyncio.wait_for(fetch(url), SITE_TIMEOUT_SECONDS)
        return select(source.parse(body, url), title, artist)
    except (
        *(FetchError, UnsafeUrlError, ImportFailed, httpx.HTTPError, OSError, TimeoutError),
        *(ValueError, KeyError, TypeError, AttributeError),  # an answer of an unexpected shape
    ):
        return None


async def search_song(
    title: str,
    artist: str,
    *,
    browser_fetch: FetchText,
    plain_fetch: FetchText,
    everywhere: bool = False,
) -> SearchResult:
    result = SearchResult()

    def add(source: _Source, songs: list[FoundSong] | None) -> None:
        if songs is None:
            result.failed.append(source.name)
        else:
            result.songs.extend(songs)

    add(_FIRST, await _ask(_FIRST, browser_fetch, title, artist))
    if everywhere or not result.songs:
        answers = await asyncio.gather(*(_ask(s, plain_fetch, title, artist) for s in _OTHERS))
        for source, songs in zip(_OTHERS, answers, strict=True):
            add(source, songs)
        result.complete = True
    result.songs = result.songs[:MAX_RESULTS]
    return result
