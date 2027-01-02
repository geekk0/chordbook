"""Chord sites whose pages the generic importer cannot read well on its own.

Three kinds of help, all small on purpose:
  - a *reader* turns unusual markup into plain text (chords above the words);
  - a *title pattern* says which part of the page title is the song and which the artist;
  - a *cleaner* rewrites a local way of naming chords.
A site that needs none of them is not listed here and goes through `generic`.
The markup was checked on the live sites on 2027-01-02.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urlsplit

from app.chords.notation import is_chord_line
from app.importers import generic
from app.importers.base import FetchText, ImportedSong, ImportFailed
from app.importers.text import normalize_sheet_text

_VOID = {"br", "img", "input", "hr", "meta", "link", "wbr", "source", "area", "base", "col"}


class _SheetReader(HTMLParser):
    """Walks the one element that holds the sheet (`sheet_class`) and hands out what is inside."""

    sheet_class = ""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []
        self._path: list[tuple[str, set[str]]] = []  # open elements, from the sheet element down

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        classes = set((dict(attrs).get("class") or "").split())
        if tag in _VOID or (not self._path and self.sheet_class not in classes):
            return
        self._path.append((tag, classes))
        self.opened(classes)

    def handle_endtag(self, tag: str) -> None:
        # Sloppy HTML: an unclosed child is closed together with its parent.
        if any(tag == open_tag for open_tag, _ in self._path):
            while self._path:
                open_tag, classes = self._path.pop()
                self.closed(open_tag, classes)
                if open_tag == tag:
                    break

    def handle_data(self, data: str) -> None:
        if self._path:
            self.text(data.replace("\xa0", " ").replace("\n", ""))

    def inside(self, name: str) -> bool:
        return any(name in classes for _, classes in self._path)

    def opened(self, classes: set[str]) -> None: ...

    def closed(self, tag: str, classes: set[str]) -> None: ...

    def text(self, data: str) -> None: ...


class _MychordsReader(_SheetReader):
    """A line of the song is a <div>; a pair "chords, words" is one <div> with two `subline` spans,
    each of them a line of its own with its spaces kept."""

    sheet_class = "w-words__text"

    def __init__(self) -> None:
        super().__init__()
        self._line = ""

    def _flush(self) -> None:
        self.lines.append(self._line)
        self._line = ""

    def closed(self, tag: str, classes: set[str]) -> None:
        if "subline" in classes or (tag == "div" and self._line):
            self._flush()

    def text(self, data: str) -> None:
        self._line += data


class _ChordieReader(_SheetReader):
    """Chords sit inside the words: a `chord` span comes right before the text it is played on."""

    sheet_class = "song-sheet"

    def __init__(self) -> None:
        super().__init__()
        self._chords = ""
        self._words = ""

    def closed(self, tag: str, classes: set[str]) -> None:
        if "sheet-line" not in classes:
            return
        if self._chords:
            self.lines.append(self._chords)
        # "[/]" stands for a beat; a line of nothing else is chords without words.
        if self._words.replace("[/]", "").strip() or not self._chords:
            self.lines.append(self._words)
        self._chords = self._words = ""

    def text(self, data: str) -> None:
        if not self.inside("sheet-line"):
            return
        if not self.inside("chord"):
            self._words += data
            return
        if self._chords and len(self._words) <= len(self._chords):
            # Two chords closer than their names are wide: move the words apart, not the chords.
            self._words = self._words.ljust(len(self._chords) + 1)
        self._chords = self._chords.ljust(len(self._words)) + data.strip()


def _read_with(reader_type: type[_SheetReader]) -> Callable[[str], str]:
    def read(html: str) -> str:
        reader = reader_type()
        reader.feed(html)
        reader.close()
        text = normalize_sheet_text("\n".join(reader.lines))
        if sum(is_chord_line(line) for line in text.split("\n")) < generic.MIN_CHORD_LINES:
            raise ImportFailed("no chord sheet found on the page")
        return text

    return read


# Brazilian chord names -> the usual ones. Longer first: 7(4) must not be taken for (4).
_BRAZILIAN = (("7(4)", "7sus4"), ("7(9)", "9"), ("(4)", "sus4"), ("(9)", "add9"), ("7M", "maj7"))
_CHORD_START = r"(?<![^\s(])([A-G][#b]?m?)"


def brazilian_to_usual(text: str) -> str:
    """Rewrites the names and keeps the chords that follow in their columns. Only chord lines are
    touched, so an "A7(4)" in the words stays."""

    def rewrite(line: str) -> str:
        result = line
        for name, usual in _BRAZILIAN:
            pattern = re.compile(_CHORD_START + re.escape(name) + r"(?=[\s/]|$)( *)")
            grow = len(usual) - len(name)

            def rename(match: re.Match[str], usual: str = usual, grow: int = grow) -> str:
                gap = match[2]
                return match[1] + usual + (" " * max(1, len(gap) - grow) if gap else "")

            result = pattern.sub(rename, result)
        words = re.sub(r"^\s*\[[^\]]*\]", "", result)
        return result if is_chord_line(words) else line

    return "\n".join(rewrite(line) for line in text.split("\n"))


@dataclass(frozen=True)
class Site:
    host: str
    title: re.Pattern[str] | None = None  # groups `song` and `artist`
    read: Callable[[str], str] | None = None
    clean: Callable[[str], str] | None = None


SITES = (
    Site("mychords.net", read=_read_with(_MychordsReader)),
    Site("chordie.com", read=_read_with(_ChordieReader)),
    Site(
        "cifraclub.com",
        title=re.compile(r"^(?P<song>.+?)(?: \([^)]*\))? - (?P<artist>.+) - Cifra Club$"),
        clean=brazilian_to_usual,
    ),
    Site(
        "guitartabs.cc",
        title=re.compile(r"^(?P<artist>.+?) - (?P<song>.+?) (?:Chords|Tab|Bass|Guitar)\b.*$"),
    ),
)


def find_site(url: str) -> Site | None:
    host = (urlsplit(url).hostname or "").lower()
    return next((s for s in SITES if host == s.host or host.endswith("." + s.host)), None)


def parse_page(html: str, source_url: str, site: Site) -> ImportedSong:
    content, page_title = generic.extract_sheet(html) if site.read is None else ("", "")
    if site.read is not None:
        content, page_title = site.read(html), generic.page_title(html)
    if site.clean is not None:
        content = site.clean(content)
    match = site.title.match(page_title) if site.title else None
    if match:
        title, artist = match["song"].strip(), match["artist"].strip()
    else:
        title, artist = generic.guess_title_and_artist(page_title)
    return ImportedSong(title=title, artist=artist, content=content, source_url=source_url)


class SiteImporter:
    def __init__(self, fetch: FetchText) -> None:
        self._fetch = fetch

    def can_handle(self, url: str) -> bool:
        return find_site(url) is not None

    async def import_song(self, url: str) -> ImportedSong:
        site = find_site(url)
        if site is None:
            raise ImportFailed("not a site this importer knows")
        return parse_page(await self._fetch(url), url, site)
