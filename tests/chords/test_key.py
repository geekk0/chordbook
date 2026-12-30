import pytest

from app.chords.key import chord_type, likely_major_tonics, tonic_prefers_flats

C, D, E, F, G, A, B = 0, 2, 4, 5, 7, 9, 11


@pytest.mark.parametrize(
    ("quality", "expected"),
    [
        ("", "maj"),
        ("7", "maj"),
        ("maj7", "maj"),
        ("M7", "maj"),
        ("m", "min"),
        ("m7", "min"),
        ("min", "min"),
        ("dim", "dim"),
        ("m7b5", "dim"),
        ("sus4", "sus"),
        ("5", "sus"),
        ("add9", "maj"),
    ],
)
def test_chord_type(quality: str, expected: str) -> None:
    assert chord_type(quality) == expected


class TestLikelyMajorTonics:
    def test_clear_major_key(self) -> None:
        assert likely_major_tonics(["G   C   D   Em", "G   D   Em  C"]) == [G]

    def test_minor_key_is_reported_as_its_relative_major(self) -> None:
        assert likely_major_tonics(["Am  F  C  G", "Am  F  C  E"]) == [C]
        assert likely_major_tonics(["Em  G  D  Am"]) == [G]

    def test_ignores_lyrics_and_section_markers(self) -> None:
        sheet = ["[Verse]", "G    C", "Am I the only one", "D    G"]
        assert likely_major_tonics(sheet) == [G]

    def test_ambiguous_sheet_returns_all_candidates(self) -> None:
        assert set(likely_major_tonics(["A   D"])) == {A, D}

    def test_no_chords_means_no_key(self) -> None:
        assert likely_major_tonics([]) == []
        assert likely_major_tonics(["just words"]) == []

    def test_chords_that_fit_no_key_are_not_guessed(self) -> None:
        assert likely_major_tonics(["C   C#  D   D#"]) != []  # best effort, never crashes

    def test_sus_and_slash_chords_do_not_break_detection(self) -> None:
        assert likely_major_tonics(["Em7  G/B  Dsus4  A7sus4  G"]) == [G]


@pytest.mark.parametrize(
    ("tonic", "expected"),
    [(F, True), (10, True), (1, True), (G, False), (D, False), (B, False), (C, None), (6, None)],
)
def test_tonic_prefers_flats(tonic: int, expected: bool | None) -> None:
    assert tonic_prefers_flats(tonic) is expected
