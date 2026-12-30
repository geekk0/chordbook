"""Synthetic pages in the layout described in the importer's docstring.

They pin what the parser expects, not what the site serves today: if the site changes its
layout, only a real import will show it.
"""

import html
import json
import re
from pathlib import Path

import pytest

from app.chords.notation import is_chord_line
from app.chords.transpose import transpose_text
from app.importers.base import ImportedSong, ImportFailed
from app.importers.ultimate_guitar import (
    UltimateGuitarImporter,
    is_ultimate_guitar_url,
    markup_to_text,
    parse_page,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"
URL = "https://tabs.ultimate-guitar.com/tab/someone/some-song-chords-1"
SHEET = (
    "[Intro]\r\n[ch]Am[/ch] [ch]F[/ch]\r\n\r\n"
    "[Verse 1]\r\n[ch]Am[/ch]       [ch]F[/ch]\r\nCount the lanterns one by one\r\n"
)


def make_page(
    content: object = SHEET, *, title: object = "Some Song", artist: object = "Someone"
) -> str:
    store = {
        "store": {
            "page": {
                "data": {
                    "tab": {"song_name": title, "artist_name": artist},
                    "tab_view": {"wiki_tab": {"content": content}},
                }
            }
        }
    }
    attr = html.escape(json.dumps(store), quote=True)
    return f'<html><body><div class="foo js-store" data-content="{attr}"></div></body></html>'


class TestMarkupToText:
    def test_strips_tags_and_keeps_columns(self) -> None:
        text = markup_to_text("[ch]Am[/ch]       [ch]F[/ch]\r\nCount the lanterns one by one")
        assert text == "Am       F\nCount the lanterns one by one"

    def test_chord_lines_stay_chord_lines(self) -> None:
        text = markup_to_text(SHEET)
        chord_lines = [line for line in text.splitlines() if is_chord_line(line)]
        assert chord_lines == ["Am F", "Am       F"]

    def test_keeps_section_markers(self) -> None:
        assert "[Verse 1]" in markup_to_text(SHEET)

    def test_tab_blocks_keep_content(self) -> None:
        assert markup_to_text("[tab]e|--0--|[/tab]") == "e|--0--|"

    def test_caps_blank_lines_and_trims(self) -> None:
        assert markup_to_text("\n\nA\n\n\n\n\nB\n\n") == "A\n\n\nB"

    def test_strips_trailing_whitespace(self) -> None:
        assert markup_to_text("[ch]C[/ch]   \nla") == "C\nla"


class TestParsePage:
    def test_extracts_song(self) -> None:
        song = parse_page(make_page(), URL)
        assert song == ImportedSong(
            title="Some Song", artist="Someone", content=markup_to_text(SHEET), source_url=URL
        )

    def test_missing_title_and_artist_are_tolerated(self) -> None:
        song = parse_page(make_page(title=None, artist=None), URL)
        assert (song.title, song.artist) == ("Untitled", "")

    @pytest.mark.parametrize(
        "page",
        [
            "<html><body>Just a moment...</body></html>",
            '<div class="js-store" data-content="{not json"></div>',
            '<div class="js-store" data-content="{}"></div>',
            make_page(content=""),
            make_page(content=42),
        ],
    )
    def test_unusable_pages_raise_import_failed(self, page: str) -> None:
        with pytest.raises(ImportFailed):
            parse_page(page, URL)

    def test_layout_change_names_the_missing_path(self) -> None:
        with pytest.raises(ImportFailed, match="wiki_tab"):
            parse_page('<div class="js-store" data-content="{&quot;store&quot;:{}}"></div>', URL)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://tabs.ultimate-guitar.com/tab/x", True),
        ("https://www.ultimate-guitar.com/x", True),
        ("https://ultimate-guitar.com/x", True),
        ("https://evil-ultimate-guitar.com/x", False),
        ("https://ultimate-guitar.com.evil.com/x", False),
        ("https://example.com/", False),
    ],
)
def test_is_ultimate_guitar_url(url: str, expected: bool) -> None:
    assert is_ultimate_guitar_url(url) is expected


async def test_importer_uses_injected_fetch() -> None:
    requested: list[str] = []

    async def fetch(url: str) -> str:
        requested.append(url)
        return make_page()

    importer = UltimateGuitarImporter(fetch)
    assert importer.can_handle(URL)
    song = await importer.import_song(URL)
    assert song.title == "Some Song"
    assert requested == [URL]


class TestPageFixture:
    """The layout and markup of a real UG page (checked 2026-10-16) with an invented song.

    Pins the site layout: the song text, title and artist sit where the importer expects them.
    """

    URL = "https://tabs.ultimate-guitar.com/tab/the-test-signals/paper-lanterns-chords-1000001"

    @pytest.fixture
    def song(self) -> ImportedSong:
        page = (FIXTURES / "ug_page.html").read_text(encoding="utf-8")
        return parse_page(page, self.URL)

    def test_metadata(self, song: ImportedSong) -> None:
        assert (song.title, song.artist) == ("Paper Lanterns", "The Test Signals")

    def test_the_page_says_it_is_a_chord_sheet(self, song: ImportedSong) -> None:
        assert song.tab_type == "Chords"

    def test_no_markup_left(self, song: ImportedSong) -> None:
        assert not re.search(r"\[/?(?:ch|tab)\]", song.content)
        assert "\r" not in song.content

    def test_chords_are_aligned_above_lyrics(self, song: ImportedSong) -> None:
        lines = song.content.splitlines()
        i = lines.index("==VERSE==")
        assert lines[i + 1].startswith("Bm ")
        assert is_chord_line(lines[i + 1])
        assert lines[i + 2].startswith("Paper boats are drifting")
        # Bm/A sits in column 11 of the source: same column after tag removal
        assert lines[i + 1].index("Bm/A") == 11

    def test_transposes_cleanly(self, song: ImportedSong) -> None:
        up = transpose_text(song.content, 2)
        assert transpose_text(up, -2) == song.content


class TestTabType:
    def page(self, tab_type: object) -> str:
        store = {
            "store": {
                "page": {
                    "data": {
                        "tab": {"song_name": "S", "artist_name": "A", "type": tab_type},
                        "tab_view": {"wiki_tab": {"content": "[ch]Am[/ch]"}},
                    }
                }
            }
        }
        attr = html.escape(json.dumps(store), quote=True)
        return f'<div class="js-store" data-content="{attr}"></div>'

    @pytest.mark.parametrize(
        "tab_type", ["Chords", "Tabs", "Ukulele Chords", "Bass Tabs", "Official"]
    )
    def test_type_is_reported_as_the_site_gives_it(self, tab_type: str) -> None:
        assert parse_page(self.page(tab_type), URL).tab_type == tab_type

    @pytest.mark.parametrize("tab_type", [None, 5, ""])
    def test_a_missing_or_odd_type_is_just_unknown(self, tab_type: object) -> None:
        assert parse_page(self.page(tab_type), URL).tab_type == ""
