"""Site-independent importer: find the block of the page that looks most like a chord sheet.

No per-site selectors. The page is flattened into text blocks the way a browser would render
them (whitespace is preserved only inside <pre>/<textarea>; &nbsp; keeps its alignment role),
every candidate element is scored by how many of its lines are chord-only lines, and the best
block wins. Lines like "Am I the only one" are not chords (see `is_chord_line`), which is what
keeps a block of lyrics or a navigation menu from scoring.
"""

import re
from html.parser import HTMLParser
from typing import NamedTuple

from app.chords.notation import is_chord_line, is_chord_token
from app.importers.base import FetchText, ImportedSong, ImportFailed
from app.importers.text import normalize_sheet_text

MIN_CHORD_LINES = 3
MIN_DENSITY = 0.15
_MAX_BLOCK_CHARS = 100_000
_MAX_TITLE_LEN = 200

_CANDIDATES = {"pre", "div", "p", "td", "article", "section", "main", "code", "textarea", "body"}
_BLOCKS = _CANDIDATES | {"tr", "li", "ul", "ol", "table", "blockquote", "h1", "h2", "h3", "h4"}
_TRACKED = _CANDIDATES | _BLOCKS
_RAW = {"pre", "textarea"}
_SKIPPED = {"script", "style", "noscript", "template", "svg"}
_WS_RE = re.compile(r"[ \t\r\n]+")
_INVISIBLE_RE = re.compile("[\u200b\u2060\ufeff]")  # zero-width; glued to a chord they hide it
_PRE_STYLE_RE = re.compile(r"white-space\s*:\s*pre", re.IGNORECASE)  # also pre-wrap/pre-line


class _Open(NamedTuple):
    tag: str
    start: int  # index into the parts when the element opened
    raw: bool
    at_line_start: bool


class _Flattener(HTMLParser):
    """`inline_pre_blocks`: inside <pre>, a <div> that holds just a chord does not start a new
    line. Some sites (amdm.ru) put every chord in such a <div>, which their CSS shows inline over
    the line of words, and the spaces between those divs are the chord line; taken as blocks each
    chord lands on a line of its own and the columns are lost. Other <div>s (a section name) stay
    blocks. Which reading is right is decided by the caller (see `extract_sheet`)."""

    def __init__(self, *, inline_pre_blocks: bool = False) -> None:
        super().__init__()
        self._inline_pre_blocks = inline_pre_blocks
        self.parts: list[str] = []
        self.blocks: list[tuple[int, int]] = []  # (start, end) indexes into `parts`
        self.title = ""
        self._stack: list[_Open] = []
        self._skip_depth = 0
        self._raw_depth = 0
        self._in_title = False
        self._at_line_start = True

    def _emit(self, text: str) -> None:
        if text:
            self.parts.append(text)
            self._at_line_start = text.endswith("\n")

    def _newline(self) -> None:
        if not self._at_line_start:
            self._emit("\n")

    def _breaks_line(self, tag: str) -> bool:
        # Inside <pre> a <div> is decided when it closes (see _close_inline_div), not when it opens.
        return tag in _RAW or not (tag == "div" and self._inline_pre_blocks and self._raw_depth)

    def _close_inline_div(self, opened: _Open) -> None:
        """A <div> inside <pre> that holds only a chord stays inline; any other is a block, with
        its line break put before its text (if the line was not empty) and after it."""
        text = "".join(self.parts[opened.start :]).replace("\xa0", " ").strip()
        if is_chord_token(text):
            return
        if not opened.at_line_start and opened.start < len(self.parts):
            self.parts[opened.start] = "\n" + self.parts[opened.start]
        self._newline()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED:
            self._skip_depth += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            attributes = dict(attrs)
            if attributes.get("property") == "og:title" and attributes.get("content"):
                self.title = attributes["content"] or ""
        elif tag == "br" and not self._skip_depth:
            self._emit("\n")
        elif tag in _TRACKED and not self._skip_depth:
            if tag in _BLOCKS and self._breaks_line(tag):
                self._newline()
            at_line_start = self._at_line_start
            raw = tag in _RAW or _PRE_STYLE_RE.search(dict(attrs).get("style") or "") is not None
            if raw:
                self._raw_depth += 1
            self._stack.append(_Open(tag, len(self.parts), raw, at_line_start))

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in _TRACKED and not self._skip_depth:
            # Sloppy HTML (unclosed <p>, <li>): close everything above the matching tag too.
            for depth in range(len(self._stack) - 1, -1, -1):
                if self._stack[depth].tag == tag:
                    break
            else:
                return
            if tag in _BLOCKS and self._breaks_line(tag):
                self._newline()
            elif tag == "div" and self._inline_pre_blocks and self._raw_depth:
                self._close_inline_div(self._stack[depth])
            while len(self._stack) > depth:
                closed = self._stack.pop()
                if closed.raw:
                    self._raw_depth -= 1
                if closed.tag in _CANDIDATES:
                    self.blocks.append((closed.start, len(self.parts)))

    def handle_data(self, data: str) -> None:
        data = _INVISIBLE_RE.sub("", data)
        if self._in_title:
            if not self.title:
                self.title = data.strip()
            return
        if self._skip_depth:
            return
        if self._raw_depth:
            self._emit(data)
            return
        text = _WS_RE.sub(" ", data)  # browser-style collapsing; \xa0 is untouched
        if self._at_line_start:
            text = text.lstrip(" ")
        self._emit(text)


def page_title(html: str) -> str:
    flattener = _Flattener()
    flattener.feed(html)
    flattener.close()
    return flattener.title


def _score(text: str) -> float:
    lines = [line for line in text.split("\n") if line.strip()]
    chords = sum(1 for line in lines if is_chord_line(line))
    if chords < MIN_CHORD_LINES:
        return 0.0
    density = chords / len(lines)
    return chords * density if density >= MIN_DENSITY else 0.0


def _best_block(html: str, *, inline_pre_blocks: bool) -> tuple[str, float, str]:
    flattener = _Flattener(inline_pre_blocks=inline_pre_blocks)
    flattener.feed(html)
    flattener.close()
    best_text, best_score = "", 0.0
    # Blocks are recorded innermost-first, so `>` keeps the inner one on ties.
    for start, end in flattener.blocks:
        text = "".join(flattener.parts[start:end]).replace("\xa0", " ")
        if len(text) > _MAX_BLOCK_CHARS:
            continue
        score = _score(text)
        if score > best_score:
            best_text, best_score = text, score
    return best_text, best_score, flattener.title


def _lines(text: str) -> int:
    """All the lines, blank ones too: a reading that breaks the line around a chord <div> and then
    meets the line break of the text leaves a blank line behind each, which is how it shows."""
    return len(text.strip("\n").split("\n"))


# The plain reading must have this many times the lines of the inline one to lose to it.
_INVENTED_LINES_RATIO = 1.4


def extract_sheet(html: str) -> tuple[str, str]:
    """Return (sheet_text, page_title) of the block with the most chord-line content.

    The page is read twice: every <div> a line of its own (the plain reading), and chord-only
    <div>s inside <pre> kept inline. A lone chord on each line scores *better* than chords above the
    words, so the score cannot choose. The inline reading is taken when it still holds a chord
    sheet and the plain one has far more lines: the page's own line breaks are the ones in the text,
    and the plain reading invented the rest. A <pre> made of one <div> per line collapses into a
    single line the inline way, has no chord lines left, and keeps the plain reading.
    """
    plain = _best_block(html, inline_pre_blocks=False)
    inline = _best_block(html, inline_pre_blocks=True)
    invented = _lines(plain[0]) > _INVENTED_LINES_RATIO * _lines(inline[0])
    text, _, title = inline if inline[1] > 0 and invented else plain
    if not text:
        raise ImportFailed("no chord sheet found on the page")
    return normalize_sheet_text(text), title


_TITLE_NOISE_RE = re.compile(r"\s*\b(?:chords?|tabs?|lyrics|guitar|ukulele)\b.*$", re.IGNORECASE)
_SITE_SEPARATOR_RE = re.compile(r"\s+[|–—-]\s+")


_RUSSIAN_NOISE_RE = re.compile(r"[,:(]?\s*аккорд.*$", re.IGNORECASE)


def guess_title_and_artist(page_title: str) -> tuple[str, str]:
    """Best effort for headings like "Song Chords by Artist - Site"; the user edits the preview.

    Russian sites write "Artist - Song, аккорды песни для гитары" (the other way round), which
    the word "аккорды" gives away.
    """
    if re.search("аккорд", page_title, re.IGNORECASE):
        named = _RUSSIAN_NOISE_RE.sub("", page_title).strip()
        parts = _SITE_SEPARATOR_RE.split(named, maxsplit=1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            return parts[1].strip()[:_MAX_TITLE_LEN], parts[0].strip()[:_MAX_TITLE_LEN]
    head = _SITE_SEPARATOR_RE.split(page_title.strip(), maxsplit=1)[0]
    match = re.match(r"^(?P<song>.+?)\s+by\s+(?P<artist>.+)$", head, re.IGNORECASE)
    if match:
        song, artist = match["song"], match["artist"]
        artist = _TITLE_NOISE_RE.sub("", artist)
    else:
        song, artist = head, ""
    song = _TITLE_NOISE_RE.sub("", song).strip()
    return song[:_MAX_TITLE_LEN] or "Untitled", artist.strip()[:_MAX_TITLE_LEN]


def parse_page(html: str, source_url: str) -> ImportedSong:
    content, page_title = extract_sheet(html)
    title, artist = guess_title_and_artist(page_title)
    return ImportedSong(title=title, artist=artist, content=content, source_url=source_url)


class GenericImporter:
    def __init__(self, fetch: FetchText) -> None:
        self._fetch = fetch

    def can_handle(self, url: str) -> bool:  # noqa: ARG002 - last resort, accepts any site
        return True

    async def import_song(self, url: str) -> ImportedSong:
        return parse_page(await self._fetch(url), url)
