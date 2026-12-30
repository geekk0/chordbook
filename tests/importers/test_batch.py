import pytest

from app.importers.batch import classify_url, normalize_url, parse_bookmarks

UG = "https://tabs.ultimate-guitar.com/tab"


class TestNormalizeUrl:
    @pytest.mark.parametrize(
        "raw",
        ["", "not a url", "javascript:alert(1)", "ftp://x.org/a", "file:///etc/passwd", "http://"],
    )
    def test_rejects_what_is_not_an_http_url(self, raw: str) -> None:
        assert normalize_url(raw) is None

    def test_trims_lowercases_the_host_and_drops_the_fragment(self) -> None:
        assert normalize_url("  HTTPS://Example.COM/Song#top  ") == "https://example.com/Song"

    def test_keeps_the_query_of_ordinary_sites(self) -> None:
        assert normalize_url("https://example.com/s?id=7&x=1") == "https://example.com/s?id=7&x=1"

    def test_drops_the_tracking_query_of_ultimate_guitar(self) -> None:
        url = f"{UG}/the-test-signals/paper-lanterns-chords-1000001?utm_source=x#c"
        assert normalize_url(url) == f"{UG}/the-test-signals/paper-lanterns-chords-1000001"


class TestClassifyUrl:
    @pytest.mark.parametrize(
        "url",
        [
            f"{UG}/the-test-signals/paper-lanterns-chords-1000001",
            f"{UG}/oasis/wonderwall-chords-39080?utm_medium=x",
            "https://www.ultimate-guitar.com/tab/the-beatles/let-it-be-chords-1",
        ],
    )
    def test_ultimate_guitar_chord_pages(self, url: str) -> None:
        assert classify_url(url) == "ug-chords"

    @pytest.mark.parametrize(
        "url",
        [
            f"{UG}/oasis/wonderwall-tabs-12",
            f"{UG}/oasis/wonderwall-ukulele-12",
            f"{UG}/oasis/wonderwall-bass-12",
            f"{UG}/oasis/wonderwall-pro-12",
            f"{UG}/oasis/wonderwall-official-12",
            f"{UG}/oasis/wonderwall-power-12",
            "https://www.ultimate-guitar.com/explore",
            "https://www.ultimate-guitar.com/artist/oasis_1",
            f"{UG}/oasis/wonderwall-chords",
        ],
    )
    def test_other_ultimate_guitar_pages_are_not_chord_sheets(self, url: str) -> None:
        assert classify_url(url) == "ug-other"

    @pytest.mark.parametrize(
        "url",
        [f"{UG}/2407583", f"{UG}/5023789?utm_source=x", "https://www.ultimate-guitar.com/tab/12"],
    )
    def test_the_short_form_is_a_candidate_whose_type_the_page_tells(self, url: str) -> None:
        # /tab/<number> is how many non-Latin titles are addressed; they must not be skipped as
        # "not a chord page" just because the type is not in the address
        assert classify_url(url) == "ug-chords"

    @pytest.mark.parametrize("url", [f"{UG}/", f"{UG}/abc", f"{UG}/12/34"])
    def test_other_short_looking_paths_are_not(self, url: str) -> None:
        assert classify_url(url) == "ug-other"

    @pytest.mark.parametrize(
        "url",
        [
            "https://chordify.net/chords/rhys-lewis-waking-up-without-you-acoustic-rhyslewisvevo",
            "https://www.chordify.net/chords/x",
            "https://guitartuna.com/chords/californication-red-hot-chili-peppers-60dec6b8",
            "https://app.guitartuna.com/chords/x",
        ],
    )
    def test_sites_that_cannot_give_a_chord_sheet_are_unsupported(self, url: str) -> None:
        assert classify_url(url) == "unsupported"

    def test_lookalikes_of_unsupported_sites_are_just_other_sites(self) -> None:
        assert classify_url("https://notchordify.net/x") == "other"
        assert classify_url("https://chordify.net.evil.com/x") == "other"

    def test_other_sites(self) -> None:
        assert classify_url("https://e-chords.com/chords/oasis/wonderwall") == "other"

    def test_lookalike_hosts_are_not_ultimate_guitar(self) -> None:
        assert classify_url("https://evil-ultimate-guitar.com/tab/a/b-chords-1") == "other"
        assert classify_url("https://ultimate-guitar.com.evil.com/tab/a/b-chords-1") == "other"

    @pytest.mark.parametrize("raw", ["", "x", "javascript:1", "ftp://a/b"])
    def test_invalid(self, raw: str) -> None:
        assert classify_url(raw) == "invalid"


BOOKMARKS = """<!DOCTYPE NETSCAPE-Bookmark-file-1>
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE>
<H1>Bookmarks</H1>
<DL><p>
  <DT><H3>Guitar</H3>
  <DL><p>
    <DT><A HREF="https://tabs.ultimate-guitar.com/tab/oasis/wonderwall-chords-39080"
       ADD_DATE="1">Wonderwall
      CHORDS by Oasis</A>
    <DT><A HREF="https://tabs.ultimate-guitar.com/tab/oasis/wonderwall-chords-39080?utm=1">Duplicate</A>
    <DT><A HREF="https://example.com/news">News &amp; more</A>
  </DL><p>
  <DT><A HREF="javascript:void(0)">A bookmarklet</A>
  <DT><A>No href</A>
  <DT><A HREF="chrome://settings">Browser page</A>
</DL><p>
"""


class TestParseBookmarks:
    def test_collects_http_links_once_in_file_order(self) -> None:
        links = parse_bookmarks(BOOKMARKS)
        assert [link.url for link in links] == [
            "https://tabs.ultimate-guitar.com/tab/oasis/wonderwall-chords-39080",
            "https://example.com/news",
        ]

    def test_titles_are_tidied_and_entities_decoded(self) -> None:
        links = parse_bookmarks(BOOKMARKS)
        assert links[0].title == "Wonderwall CHORDS by Oasis"
        assert links[1].title == "News & more"

    def test_skips_bookmarklets_browser_pages_and_links_without_an_address(self) -> None:
        assert all(link.url.startswith("http") for link in parse_bookmarks(BOOKMARKS))

    def test_empty_and_garbage_input(self) -> None:
        assert parse_bookmarks("") == []
        assert parse_bookmarks("<<<not html >>>") == []
        assert parse_bookmarks("<a href='https://x.org/a'>unclosed") == []

    def test_a_huge_file_is_capped(self) -> None:
        html = "".join(f'<a href="https://x.org/{i}">{i}</a>' for i in range(5200))
        assert len(parse_bookmarks(html)) == 5000
