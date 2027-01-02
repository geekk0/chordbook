"""Importer for Ultimate Guitar chord pages.

UG pages embed the sheet as JSON in `<div class="js-store" data-content="...">`; the text
lives in `store.page.data.tab_view.wiki_tab.content` and marks chords as `[ch]Am[/ch]`.
The paths below come from memory of the site and are pinned by the fixture test - if UG
changes its layout, this is the one place to fix (and `ImportFailed` says which step broke).
"""

import json
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

from app.importers.base import FetchText, ImportedSong, ImportFailed
from app.importers.text import normalize_sheet_text

CONTENT_PATH = ("store", "page", "data", "tab_view", "wiki_tab", "content")
TITLE_PATH = ("store", "page", "data", "tab", "song_name")
ARTIST_PATH = ("store", "page", "data", "tab", "artist_name")
TYPE_PATH = ("store", "page", "data", "tab", "type")
RESULTS_PATH = ("store", "page", "data", "results")

_MARKUP_RE = re.compile(r"\[/?(?:ch|tab)\]")


class _StoreParser(HTMLParser):
    """Collects `data-content` of the first element with class `js-store`."""

    def __init__(self) -> None:
        super().__init__()
        self.data_content: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.data_content is not None:
            return
        attributes = dict(attrs)
        if "js-store" in (attributes.get("class") or "").split():
            self.data_content = attributes.get("data-content")


def is_ultimate_guitar_url(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return host == "ultimate-guitar.com" or host.endswith(".ultimate-guitar.com")


def _dig(data: Any, path: tuple[str, ...]) -> Any:
    for key in path:
        if not isinstance(data, dict) or key not in data:
            raise ImportFailed(f"UG page layout changed: missing {'.'.join(path)}")
        data = data[key]  # pyright: ignore[reportUnknownVariableType]
    return data  # pyright: ignore[reportUnknownVariableType]


def markup_to_text(raw: str) -> str:
    """Strip `[ch]`/`[tab]` tags and normalise the text.

    UG pads chord lines against the *visible* text, so removing the tags keeps the chords
    above the right syllables (checked against a real page).
    """
    return normalize_sheet_text(_MARKUP_RE.sub("", raw))


def _read_store(html: str) -> Any:
    parser = _StoreParser()
    parser.feed(html)
    if parser.data_content is None:
        raise ImportFailed("no js-store block on the page (blocked, or not a UG song page)")
    try:
        return json.loads(parser.data_content)
    except json.JSONDecodeError as exc:
        raise ImportFailed("js-store data is not valid JSON") from exc


def parse_search_results(html: str) -> list[dict[str, Any]]:
    """The raw items of a UG search page: songs of every kind, and some advertising."""
    results = _dig(_read_store(html), RESULTS_PATH)
    return [item for item in results if isinstance(item, dict)]


def parse_page(html: str, source_url: str) -> ImportedSong:
    data = _read_store(html)
    content = _dig(data, CONTENT_PATH)
    if not isinstance(content, str) or not content.strip():
        raise ImportFailed("UG page has no sheet text")
    return ImportedSong(
        title=_optional_str(data, TITLE_PATH) or "Untitled",
        artist=_optional_str(data, ARTIST_PATH),
        content=markup_to_text(content),
        source_url=source_url,
        tab_type=_optional_str(data, TYPE_PATH),
    )


def _optional_str(data: Any, path: tuple[str, ...]) -> str:
    try:
        value = _dig(data, path)
    except ImportFailed:
        return ""
    return value.strip() if isinstance(value, str) else ""


class UltimateGuitarImporter:
    def __init__(self, fetch: FetchText) -> None:
        self._fetch = fetch

    def can_handle(self, url: str) -> bool:
        return is_ultimate_guitar_url(url)

    async def import_song(self, url: str) -> ImportedSong:
        return parse_page(await self._fetch(url), url)
