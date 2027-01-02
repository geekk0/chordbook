"""Pages in the markup of each known site (checked live on 2027-01-02) with an invented song."""

import re

import pytest

from app.importers import generic
from app.importers.base import ImportFailed
from app.importers.sites import SiteImporter, brazilian_to_usual, find_site, parse_page

SONG = [
    ("C                D", "Paper boats are drifting down the river"),
    ("Am            G", "Lanterns burn above the water"),
    ("F          Em7", "Quietly the harbour rocks"),
]
SHEET = "\n".join(f"{chords}\n{words}" for chords, words in SONG)


def _page(title: str, body: str) -> str:
    return f"<html><head><title>{title}</title></head><body><nav>Menu</nav>{body}</body></html>"


def _wrap(chords: str, before: str, after: str) -> str:
    return re.sub(r"\S+", lambda match: f"{before}{match[0]}{after}", chords)


def _parse(html: str, url: str):
    site = find_site(url)
    assert site is not None
    return parse_page(html, url, site)


def test_mychords():
    symbol = '<span class="b-accord__symbol">'
    rows = "".join(
        f'<div class="pline"><div class="c-subline">'
        f'<span class="subline">{_wrap(chords, symbol, "</span>")}</span>'
        f'<span class="subline">{words}</span></div></div>'
        for chords, words in SONG
    )
    html = _page(
        "Тест - Кораблик, аккорды, текст, gtp, видео",
        '<div class="w-words__text"><div class="single-line">| <span>Verse</span> |:</div>'
        f"{rows}<div>&nbsp;</div>{rows}</div><div>Comments</div>",
    )
    song = _parse(html, "https://mychords.net/ru/test/1-korablik.html")
    assert (song.title, song.artist) == ("Кораблик", "Тест")
    assert song.content == f"| Verse |:\n{SHEET}\n\n{SHEET}"


def test_chordie_puts_the_chords_above_the_words():
    def piece(chord: str, words: str) -> str:
        return (
            f'<span class="lyric-piece"><span class="chord">{chord}</span>'
            f'<span class="lyric">{words}</span></span>'
        )

    def line(*parts: str) -> str:
        return f'<div class="sheet-line has-chords">{"".join(parts)}\n</div>'

    html = _page(
        "Paper Boats by The Testers – Guitar Chords and Lyrics · Chordie",
        '<section class="song-sheet">'
        + line('<span class="lyric">Paper </span>', piece("C", "boats"), " are ", piece("D", "off"))
        + line('<span class="lyric">Over the riv</span>', piece("Am", "er"))
        + line(piece("F#m7", "a"), piece("B7", "way"))  # names wider than the words below them
        + line('<span class="lyric">No chords here</span>')
        + line(piece("Em", " "), "[/]", " ", piece("G", "[/]"))  # beats instead of words
        + "</section>",
    )
    song = _parse(html, "https://www.chordie.com/source-songs/1/")
    assert (song.title, song.artist) == ("Paper Boats", "The Testers")
    assert song.content.split("\n") == [
        "      C         D",
        "Paper boats are off",
        "            Am",
        "Over the river",
        "F#m7 B7",
        "a    way",
        "No chords here",
        "Em   G",
    ]


def test_cifraclub_hidden_characters_and_local_chord_names():
    rows = "".join(
        f"<div>\u200b{_wrap(chords, '<b>', '</b>')}\n\u200b{words}\n</div>"
        for chords, words in SONG
    )
    html = _page(
        "Paper Boats (acordes) - The Testers - Cifra Club",
        "<article><pre><div>\u200b[Intro] <b>Em7</b>  <b>A7(4)</b>  <b>G</b>\n</div>"
        f"{rows}</pre></article>",
    )
    song = _parse(html, "https://www.cifraclub.com/the-testers/paper-boats/")
    assert (song.title, song.artist) == ("Paper Boats", "The Testers")
    assert song.content == f"[Intro] Em7  A7sus4 G\n{SHEET}"


def test_guitartabs_title_names_the_artist_first():
    html = _page("The Testers - Paper Boats Chords & Tabs", f"<pre>{SHEET}</pre>")
    song = _parse(html, "https://www.guitartabs.cc/tabs/t/the_testers/paper_boats_crd.html")
    assert (song.title, song.artist, song.content) == ("Paper Boats", "The Testers", SHEET)


def test_5lad_needs_no_rules_of_its_own():
    # Only the root of a chord is inside the tag there: <span>A</span>m
    chords = re.sub(r"([A-G])", r"<span>\1</span>", SHEET.split("\n")[0])
    html = _page(
        "Тест - Кораблик: аккорды для гитары, проверенные подборы - 🎸 5Lad.net",
        f"<td><pre>{chords}\n{SHEET.split(chr(10), 1)[1]}</pre></td>",
    )
    url = "https://top.5lad.net/akkordy/test/korablik"
    assert find_site(url) is None
    song = generic.parse_page(html, url)
    assert (song.title, song.artist, song.content) == ("Кораблик", "Тест", SHEET)


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("A7(4)   G", "A7sus4  G"),  # the next chord stays in its column
        ("A7(4) G", "A7sus4 G"),  # no room to give: at least one space is kept
        ("C7M  D(9)/F#", "Cmaj7 Dadd9/F#"),
        ("Bm7(9)", "Bm9"),
        ("play A7(4) here", "play A7(4) here"),
    ],
)
def test_brazilian_chord_names(written: str, expected: str):
    assert brazilian_to_usual(written) == expected


@pytest.mark.parametrize("host", ["mychords.net", "www.chordie.com"])
def test_a_page_without_a_sheet_is_refused(host: str):
    with pytest.raises(ImportFailed):
        _parse(_page("Just a moment...", "<p>Checking</p>"), f"https://{host}/x")


@pytest.mark.parametrize(
    "url", ["https://notmychords.net/x", "https://mychords.net.example.com/x", "https://amdm.ru/x"]
)
def test_other_hosts_are_not_claimed(url: str):
    async def fetch(_: str) -> str:
        raise AssertionError("fetched")

    assert not SiteImporter(fetch).can_handle(url)
