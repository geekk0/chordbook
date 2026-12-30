import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.chords.fingering import (
    MAX_FINGERS,
    MAX_SPAN,
    OPEN_STRINGS,
    Fingering,
    chord_fingering,
)
from app.chords.notation import parse_chord
from app.chords.pitch import NOTE_INDEX
from app.chords.voicing import intervals


def shape(symbol: str) -> str:
    """Fingering as the usual tab string: x32010."""
    fingering = chord_fingering(symbol)
    assert fingering is not None, symbol
    return "".join("x" if f is None else (str(f) if f < 10 else f"({f})") for f in fingering.frets)


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [
        ("C", "x32010"),
        ("G", "320003"),
        ("Am", "x02210"),
        ("Em", "022000"),
        ("D", "xx0232"),
        ("E", "022100"),
        ("A", "x02220"),
        ("F", "133211"),
        ("Dm", "xx0231"),
        ("G7", "320001"),
        ("E7", "020100"),
        ("Am7", "x02010"),
        ("Em7", "020000"),
        ("Cmaj7", "x32000"),
        ("F#m", "244222"),
        ("Bm", "x24432"),
        ("B", "x24442"),
        ("Bm7", "x20202"),
        ("A7", "x02020"),
        ("Bb", "x13331"),
        ("G#", "466544"),
        ("Ab", "466544"),
        ("G#m", "466444"),
        ("G#7", "464544"),
        ("G#m7", "464444"),
        ("G#maj7", "465544"),
        ("D#", "xx1343"),
        ("C#", "x46664"),
        ("F#", "244322"),
        ("G/B", "x20003"),
        ("Am/G", "302010"),
    ],
)
def test_common_chords_get_their_usual_shape(symbol: str, expected: str) -> None:
    assert shape(symbol) == expected


def test_barre_chords_report_their_barre() -> None:
    f_major = chord_fingering("F")
    assert f_major is not None
    assert f_major.barre is not None
    assert (f_major.barre.fret, f_major.barre.first_string, f_major.barre.last_string) == (1, 0, 5)
    assert chord_fingering("C") is not None
    assert chord_fingering("C").barre is None  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("symbol", "fret", "first", "last"),
    [("Bm", 2, 1, 5), ("B", 2, 1, 5), ("F", 1, 0, 5), ("F#m", 2, 0, 5), ("Bb", 1, 1, 5)],
)
def test_barre_chords_show_where_the_barre_is(
    symbol: str, fret: int, first: int, last: int
) -> None:
    """Bm must be drawn with its barre across the second fret, not as a single pressed note."""
    fingering = chord_fingering(symbol)
    assert fingering is not None
    assert fingering.barre is not None
    assert (fingering.barre.fret, fingering.barre.first_string, fingering.barre.last_string) == (
        fret,
        first,
        last,
    )


@pytest.mark.parametrize("symbol", ["C", "G", "Am", "Em", "D", "E", "Dm", "G7", "A7", "Cmaj7"])
def test_open_position_chords_are_not_drawn_as_barres(symbol: str) -> None:
    fingering = chord_fingering(symbol)
    assert fingering is not None
    assert fingering.barre is None


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [("E5", "022xxx"), ("A5", "x022xx"), ("G#5", "466xxx"), ("C5", "x355xx"), ("D5", "x577xx")],
)
def test_power_chords_are_played_on_the_low_strings(symbol: str, expected: str) -> None:
    assert shape(symbol) == expected


def test_notes_follow_the_fingering() -> None:
    c_major = chord_fingering("C")
    assert c_major is not None
    # x32010: C3 E3 G3 C4 E4
    assert c_major.notes == [48, 52, 55, 60, 64]


def test_non_chords_have_no_fingering() -> None:
    assert chord_fingering("hello") is None
    assert chord_fingering("") is None


def _fingers(fingering: Fingering) -> int:
    fretted = [f for f in fingering.frets if f]
    if fingering.barre is None:
        return len(fretted)
    return 1 + sum(1 for f in fretted if f > fingering.barre.fret)


@settings(max_examples=300, deadline=None)
@given(
    root=st.sampled_from(list(NOTE_INDEX)),
    quality=st.sampled_from(
        ["", "m", "7", "m7", "maj7", "sus4", "sus2", "dim", "aug", "9", "add9", "5", "6", "m7b5"]
    ),
    bass=st.one_of(st.none(), st.sampled_from(list(NOTE_INDEX))),
)
def test_every_fingering_is_a_playable_correct_chord(
    root: str, quality: str, bass: str | None
) -> None:
    symbol = root + quality + (f"/{bass}" if bass else "")
    assert parse_chord(symbol) is not None
    fingering = chord_fingering(symbol)
    if fingering is None:
        return  # allowed for exotic chords; the API falls back to a plain voicing
    frets = fingering.frets
    sounded = [(s, f) for s, f in enumerate(frets) if f is not None]
    indexes = [s for s, _ in sounded]

    # strings are muted only at the ends: the sounded strings are contiguous
    assert indexes == list(range(indexes[0], indexes[-1] + 1))
    assert len(sounded) >= 3

    # every sounded note belongs to the chord, and the lowest one is the bass
    chord_tones = {(NOTE_INDEX[root] + i) % 12 for i in intervals(quality)}
    bass_pc = NOTE_INDEX[bass or root]
    pitch_classes = [(OPEN_STRINGS[s] + f) % 12 for s, f in sounded]
    assert set(pitch_classes) <= chord_tones | {bass_pc}
    assert pitch_classes[0] == bass_pc
    assert NOTE_INDEX[root] in pitch_classes

    # it fits a hand
    fretted = [f for _, f in sounded if f]
    if fretted:
        assert max(fretted) - min(fretted) <= MAX_SPAN
    assert _fingers(fingering) <= MAX_FINGERS


def test_a_whole_song_of_chords_is_found_quickly() -> None:
    import time

    names = [f"{r}{q}" for r in NOTE_INDEX for q in ("", "m", "7", "m7", "maj7", "sus4")]
    start = time.perf_counter()
    for name in names:
        chord_fingering(name)
    assert time.perf_counter() - start < 2.0
