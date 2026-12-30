"""Helpers for importing many songs at once: telling which links are worth fetching, and pulling
the links out of a bookmarks file exported from a browser.

Nothing here touches the network. The fetching stays one page at a time, through the same
importers and the same SSRF checks as a single import, and is paced by the client.
"""

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from app.importers.ultimate_guitar import is_ultimate_guitar_url

LinkKind = Literal["ug-chords", "ug-other", "unsupported", "other", "invalid"]

MAX_LINKS = 5000
# Sites whose pages cannot be turned into a chord sheet: Chordify draws the chords as pictures (and
# refuses plain requests), GuitarTuna ties them to the beats of a bar, not to the words. They are
# skipped up front instead of failing, or worse, giving a noisy text.
_UNSUPPORTED_HOSTS = ("chordify.net", "guitartuna.com")
_UG_TAB_PATH = re.compile(r"^/tab/[^/]+/[^/]+-(?P<kind>[a-z-]+?)-\d+$")
# The short form, /tab/2407583, is what Ultimate Guitar uses for many non-Latin titles: its type is
# not in the address, so it is fetched and the page says what it is (see ImportedSong.tab_type).
_UG_SHORT_PATH = re.compile(r"^/tab/\d+$")


@dataclass(frozen=True)
class Link:
    url: str
    title: str = ""


def normalize_url(raw: str) -> str | None:
    """A clean http(s) URL, or None when it is not one. Fragments are dropped; for Ultimate
    Guitar so is the query string (tracking parameters), which is how a song is stored."""
    parts = urlsplit(raw.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    query = "" if is_ultimate_guitar_url(raw) else parts.query
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, query, ""))


def classify_url(url: str) -> LinkKind:
    """Chord pages of Ultimate Guitar can be imported; its other pages (tabs, ukulele, bass, pro,
    official...) are not chord sheets; sites known not to give a chord sheet are "unsupported";
    any other site goes to the generic importer. The short
    /tab/<number> form counts as a candidate: the page itself tells its type."""
    normalized = normalize_url(url)
    if normalized is None:
        return "invalid"
    host = (urlsplit(normalized).hostname or "").lower()
    if any(host == site or host.endswith(f".{site}") for site in _UNSUPPORTED_HOSTS):
        return "unsupported"
    if not is_ultimate_guitar_url(normalized):
        return "other"
    path = urlsplit(normalized).path
    if _UG_SHORT_PATH.match(path):
        return "ug-chords"
    match = _UG_TAB_PATH.match(path)
    return "ug-chords" if match and match["kind"] == "chords" else "ug-other"


class _Anchors(HTMLParser):
    """The <a href> links of a bookmarks file (the Netscape format every browser exports)."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[Link] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._href is not None:
            url = normalize_url(self._href)
            if url is not None and len(self.links) < MAX_LINKS:
                self.links.append(Link(url, " ".join("".join(self._text).split())))
            self._href = None


def parse_bookmarks(html: str) -> list[Link]:
    """Every http(s) link of a bookmarks file, once each, in file order."""
    parser = _Anchors()
    parser.feed(html)
    parser.close()
    seen: set[str] = set()
    unique: list[Link] = []
    for link in parser.links:
        if link.url not in seen:
            seen.add(link.url)
            unique.append(link)
    return unique
