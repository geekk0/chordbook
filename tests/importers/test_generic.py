import pytest

from app.chords.notation import is_chord_line
from app.chords.transpose import transpose_text
from app.importers.base import ImportFailed
from app.importers.generic import (
    GenericImporter,
    extract_sheet,
    guess_title_and_artist,
    parse_page,
)

SHEET = (
    "Am        F\nCount the lanterns one by one\n"
    "C         G\nSet them on the water now\n"
    "Am        F\nEvery window keeps a small light\n"
    "C         G\nFollow them along the shoreline\n"
)
NAV = "<ul><li>Home</li><li>Popular tabs</li><li>Forum</li><li>Login</li></ul>"
SIDEBAR = (
    "<div>" + "".join(f"<p>Related song number {i} by someone</p>" for i in range(20)) + "</div>"
)


def page(body: str, title: str = "Song Chords by Artist - Site") -> str:
    return f"<html><head><title>{title}</title></head><body>{body}</body></html>"


def test_finds_pre_block_and_keeps_columns() -> None:
    text, _ = extract_sheet(page(f"{NAV}<pre>{SHEET}</pre>{SIDEBAR}"))
    assert text == SHEET.strip()


def test_pre_beats_noisy_wrapper() -> None:
    html = page(f"<div id=wrap>{NAV}{SIDEBAR}<div><pre>{SHEET}</pre></div>{SIDEBAR}</div>")
    text, _ = extract_sheet(html)
    assert text == SHEET.strip()


def test_div_per_line_with_nbsp_alignment() -> None:
    lines = SHEET.strip().split("\n")
    divs = "".join(f"<div>{line.replace(' ', '&nbsp;')}</div>" for line in lines)
    text, _ = extract_sheet(page(f"<div class=sheet>\n  {divs}\n</div>{NAV}"))
    assert text == SHEET.strip()


def test_br_separated_lines_in_a_div() -> None:
    lines = [line.replace(" ", "&nbsp;") for line in SHEET.strip().split("\n")]
    html = page("<div>" + "<br>".join(lines) + "</div>")
    assert extract_sheet(html)[0] == SHEET.strip()


def test_inline_white_space_pre_style_keeps_spaces() -> None:
    html = page(f'<div style="font: 12px mono; white-space: pre">{SHEET}</div>')
    assert extract_sheet(html)[0] == SHEET.strip()


def test_pretty_printed_html_does_not_add_blank_lines_or_indent() -> None:
    lines = SHEET.strip().split("\n")
    divs = "\n      ".join(f"<div>{line}</div>" for line in lines)
    # normal spaces collapse in non-pre blocks, like in a browser, but line structure survives
    text, _ = extract_sheet(page(f"<main>\n    {divs}\n</main>"))
    assert len(text.splitlines()) == len(lines)
    assert text.splitlines()[0].split() == ["Am", "F"]


def test_chord_spans_inside_pre() -> None:
    html = page("<pre><span class=c>Am</span>   <span class=c>F</span>\nla la\n" * 4 + "</pre>")
    text, _ = extract_sheet(html)
    assert text.splitlines()[0] == "Am   F"


def test_scripts_and_styles_are_ignored() -> None:
    noise = "<script>var s = 'Am F\\nC G';</script><style>.x{}</style>"
    text, _ = extract_sheet(page(f"{noise}<pre>{SHEET}</pre>"))
    assert "var" not in text


def test_unclosed_paragraphs_do_not_break_parsing() -> None:
    lines = SHEET.strip().split("\n")
    html = page("<div>" + "".join(f"<p>{line}" for line in lines) + "</div>")
    assert extract_sheet(html)[0].splitlines()[1] == "Count the lanterns one by one"


def test_lyrics_that_look_like_chords_do_not_count() -> None:
    lyrics = "Am I the only one\nA man and a woman\nI am what I am\nA\n"
    with pytest.raises(ImportFailed):
        extract_sheet(page(f"<pre>{lyrics}</pre>"))


@pytest.mark.parametrize(
    "html",
    [page(NAV), page("<pre>Am F</pre>"), page(""), "", "<pre>Am\nF\n"],
)
def test_pages_without_a_sheet_fail(html: str) -> None:
    with pytest.raises(ImportFailed):
        extract_sheet(html)


def test_oversized_blocks_are_skipped() -> None:
    with pytest.raises(ImportFailed):
        extract_sheet(page(f"<pre>{SHEET * 2000}</pre>"))


@pytest.mark.parametrize(
    ("page_title", "expected"),
    [
        ("Wonderwall Chords by Oasis - Ultimate Guitar", ("Wonderwall", "Oasis")),
        ("Wonderwall chords by Oasis | Site", ("Wonderwall", "Oasis")),
        ("Hotel California Chords", ("Hotel California", "")),
        ("Yesterday - The Beatles - Tabs", ("Yesterday", "")),
        ("", ("Untitled", "")),
        ("Song Tabs & Lyrics by Some Band", ("Song", "Some Band")),
    ],
)
def test_guess_title_and_artist(page_title: str, expected: tuple[str, str]) -> None:
    assert guess_title_and_artist(page_title) == expected


def test_parse_page_and_importer() -> None:
    song = parse_page(page(f"<pre>{SHEET}</pre>"), "https://example.com/s")
    assert (song.title, song.artist, song.source_url) == (
        "Song",
        "Artist",
        "https://example.com/s",
    )


async def test_importer_accepts_any_site_and_uses_injected_fetch() -> None:
    async def fetch(url: str) -> str:
        return page(f"<pre>{SHEET}</pre>")

    importer = GenericImporter(fetch)
    assert importer.can_handle("https://anything.example/x")
    assert (await importer.import_song("https://anything.example/x")).content == SHEET.strip()


def chord_div(name: str) -> str:
    return f'<div class="podbor__chord" data-chord="{name}"><span>{name}</span></div>'


class TestChordsAsInlineDivsInPre:
    """amdm.ru: every chord is a <div> inside <pre> that the site's CSS shows inline, over the
    line of words; the spaces between the divs are the chord line."""

    def sheet(self) -> str:
        return (
            '<pre itemprop="chordsBlock"><div class="podbor__keyword">[Verse]:</div>'
            f"{chord_div('Cm')}        {chord_div('Bb')}\n"
            "Pull the ticket from the pile\n"
            f"{chord_div('Ab')}\n"
            "Smoke the carriage out\n"
            f"          {chord_div('Fm')}               {chord_div('G')}\n"
            "Only to find the road to you\n"
            f"{chord_div('Cm')}           {chord_div('Bb')}\n"
            "And when it is over\n</pre>"
        )

    def test_chords_stay_above_their_words_with_the_spaces_between_them(self) -> None:
        text, _ = extract_sheet(page(self.sheet()))
        assert text.splitlines() == [
            "[Verse]:",
            "Cm        Bb",
            "Pull the ticket from the pile",
            "Ab",
            "Smoke the carriage out",
            "          Fm               G",
            "Only to find the road to you",
            "Cm           Bb",
            "And when it is over",
        ]

    def test_a_section_name_div_is_still_a_block_and_not_glued_to_the_chords(self) -> None:
        text, _ = extract_sheet(page(self.sheet()))
        assert text.splitlines()[0] == "[Verse]:"

    def test_the_result_is_a_sheet_the_transposer_understands(self) -> None:
        text, _ = extract_sheet(page(self.sheet()))
        assert is_chord_line(text.splitlines()[1])
        assert transpose_text(text, 2).splitlines()[1] == "Dm        C"


class TestPreWithADivPerLine:
    def test_every_div_stays_a_line_of_its_own(self) -> None:
        lines = SHEET.strip().split("\n")
        pre = "<pre>" + "".join(f"<div>{line}</div>" for line in lines) + "</pre>"
        text, _ = extract_sheet(page(pre))
        assert text == SHEET.strip()

    def test_a_pre_without_divs_is_read_as_it_is(self) -> None:
        assert extract_sheet(page(f"<pre>{SHEET}</pre>"))[0] == SHEET.strip()


@pytest.mark.parametrize(
    ("page_title", "expected"),
    [
        ("Женя Трофимов - Поезда (аккорды для гитары)", ("Поезда", "Женя Трофимов")),
        ("Ария - Улица роз, аккорды песни для гитары", ("Улица роз", "Ария")),
        ("Петр Налич - Никогда, аккорды песни для гитары", ("Никогда", "Петр Налич")),
        ("Аккорды без исполнителя", ("Аккорды без исполнителя", "")),
    ],
)
def test_russian_titles_are_artist_then_song(page_title: str, expected: tuple[str, str]) -> None:
    assert guess_title_and_artist(page_title) == expected
