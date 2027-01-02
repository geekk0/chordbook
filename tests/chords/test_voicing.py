import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.chords.notation import parse_chord
from app.chords.pitch import NOTE_INDEX
from app.chords.voicing import (
    HIGHEST_NOTE,
    LOWEST_BASS,
    MAX_NOTES,
    chord_notes,
    intervals,
)


def pitch_classes(symbol: str) -> set[int]:
    return {note % 12 for note in chord_notes(symbol)}


C, D, E, F, G, A, B = 0, 2, 4, 5, 7, 9, 11
BB = 10


class TestIntervals:
    @pytest.mark.parametrize(
        ("quality", "expected"),
        [
            ("", [0, 4, 7]),
            ("m", [0, 3, 7]),
            ("7", [0, 4, 7, 10]),
            ("m7", [0, 3, 7, 10]),
            ("maj7", [0, 4, 7, 11]),
            ("M7", [0, 4, 7, 11]),
            ("dim", [0, 3, 6]),
            ("m7b5", [0, 3, 6, 10]),
            ("aug", [0, 4, 8]),
            ("sus4", [0, 5, 7]),
            ("sus2", [0, 2, 7]),
            ("7sus4", [0, 5, 7, 10]),
            ("5", [0, 7]),
            ("6", [0, 4, 7, 9]),
            ("add9", [0, 2, 4, 7]),
            ("9", [0, 2, 4, 7, 10]),
            ("maj9", [0, 2, 4, 7, 11]),
            ("m9", [0, 2, 3, 7, 10]),
            ("7b9", [0, 1, 4, 7, 10]),
            ("7#9", [0, 3, 4, 7, 10]),
            ("min7", [0, 3, 7, 10]),
            ("-7", [0, 3, 7, 10]),
            ("dim7", [0, 3, 6, 9]),
            ("°7", [0, 3, 6, 9]),
            ("ø7", [0, 3, 6, 10]),
            ("maj", [0, 4, 7]),
            ("M", [0, 4, 7]),
            ("sus", [0, 5, 7]),
            ("7sus", [0, 5, 7, 10]),
            ("6/9", [0, 2, 4, 7, 9]),
            ("69", [0, 2, 4, 7, 9]),
            ("(add9)", [0, 2, 4, 7]),
            ("7(#9)", [0, 3, 4, 7, 10]),
            ("7(b9,13)", [0, 1, 4, 7, 9, 10]),
            ("m(maj7)", [0, 3, 7, 11]),
            ("m7/5-", [0, 3, 6, 10]),
            ("7+", [0, 4, 7, 11]),
            ("m7+", [0, 3, 7, 11]),
            ("7/4", [0, 5, 7, 10]),
        ],
    )
    def test_chord_tones(self, quality: str, expected: list[int]) -> None:
        assert intervals(quality) == expected

    def test_every_recognised_quality_has_a_root(self) -> None:
        for quality in ["", "m", "13", "m11", "7alt", "mmaj7", "add11", "sus", "7sus2", "ø7", "°7"]:
            assert 0 in intervals(quality)


class TestChordNotes:
    @pytest.mark.parametrize(
        ("symbol", "expected"),
        [
            ("C", [48, 52, 55, 60, 64, 67]),
            ("Am", [45, 48, 52, 57, 60, 64]),
            ("E", [40, 44, 47, 52, 56, 59]),
            ("G/B", [47, 50, 55, 59, 62, 67]),
            ("C5", [48, 55, 60, 67, 72, 79]),
        ],
    )
    def test_known_voicings(self, symbol: str, expected: list[int]) -> None:
        assert chord_notes(symbol) == expected

    def test_slash_chord_puts_the_bass_lowest(self) -> None:
        assert chord_notes("Am/G")[0] % 12 == G
        assert chord_notes("D/F#")[0] % 12 == 6

    def test_flats_and_sharps_sound_the_same(self) -> None:
        assert chord_notes("Bb") == chord_notes("A#")
        assert chord_notes("Dbm7") == chord_notes("C#m7")

    def test_chord_tones_are_all_present(self) -> None:
        assert pitch_classes("Cmaj7") == {C, E, G, B}
        assert pitch_classes("Dm7") == {D, F, A, C}
        assert pitch_classes("Bm7b5") == {B, D, F, A}
        assert pitch_classes("Bb") == {BB, D, F}

    @pytest.mark.parametrize("token", ["hello", "", "|", "x2", "N.C.", "Hey"])
    def test_non_chords_have_no_notes(self, token: str) -> None:
        assert chord_notes(token) == []


@given(
    root=st.sampled_from(list(NOTE_INDEX)),
    quality=st.sampled_from(
        ["", "m", "7", "m7", "maj7", "sus4", "sus2", "dim", "aug", "9", "add9", "5"]
    ),
    bass=st.one_of(st.none(), st.sampled_from(list(NOTE_INDEX))),
)
def test_voicing_is_playable_and_correct(root: str, quality: str, bass: str | None) -> None:
    symbol = root + quality + (f"/{bass}" if bass else "")
    parsed = parse_chord(symbol)
    assert parsed is not None
    notes = chord_notes(symbol)
    assert 3 <= len(notes) <= MAX_NOTES or quality == "5"
    assert notes == sorted(notes)
    assert LOWEST_BASS <= notes[0] < LOWEST_BASS + 12
    assert notes[-1] <= HIGHEST_NOTE
    assert notes[0] % 12 == NOTE_INDEX[bass or root]
    allowed = {(NOTE_INDEX[root] + i) % 12 for i in intervals(quality)} | {NOTE_INDEX[bass or root]}
    assert {n % 12 for n in notes} <= allowed
