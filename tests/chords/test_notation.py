import pytest

from app.chords.notation import find_chords, is_chord_line, parse_chord
from app.chords.pitch import NOTE_INDEX
from app.chords.transpose import transpose_chord, transpose_text


def names(line: str) -> list[str]:
    return [line[a:b] for a, b in find_chords(line)]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("| F#m | * | F#m↓↑ F#m7↓ |", ["F#m", "F#m", "F#m7"]),
        ("|Am|F|  G*", ["Am", "F", "G"]),
        ("(Am F) x2 [C]", ["Am", "F", "C"]),
        ("Am-F  Am->G  C–D", ["Am", "F", "Am", "G", "C", "D"]),
        ("C(add9) Am(maj7) C6/9 Asus D7/5- E7+", None),
        ("Am, F, G", ["Am", "F", "G"]),
    ],
)
def test_chords_between_marks(line: str, expected: list[str] | None):
    assert names(line) == (line.split() if expected is None else expected)


@pytest.mark.parametrize("line", ["↓ ↓↑ *", "| | x2", "Am I the only one", "Add it", "Hey H", "-"])
def test_not_chord_lines(line: str):
    assert not is_chord_line(line)


@pytest.mark.parametrize("line", ["E|------|", "B|--------", "  G |---|---|", "e:------"])
def test_an_empty_tablature_string_is_not_a_chord(line: str):
    assert not is_chord_line(line)
    assert transpose_text(line, 2) == line


def test_strummed_chords_are_transposed():
    before = "| F#m | * | F#m↓↑ F#m7↓ |\nsome words | F#m↓"
    assert transpose_text(before, 1) == "| Gm  | * | Gm↓↑  Gm7↓  |\nsome words | F#m↓"
    assert transpose_text("|Am|F|", 1) == "|A#m|F#|"


def test_marks_keep_the_columns():
    assert transpose_text("A*   D↓   E", 1) == "A#*  D#↓  F"


def test_h_is_b_and_then_b_is_b_flat():
    assert transpose_text("Hm  B  F#/H\nH words here", 0) == "Bm  Bb F#/B\nH words here"
    assert transpose_text("Hm  G", 2) == "C#m A"
    assert transpose_text("Bm  B", 0) == "Bm  B"


@pytest.mark.parametrize("name", list(NOTE_INDEX))
def test_every_note_name_can_be_transposed(name: str):
    parsed = parse_chord(transpose_chord(f"{name}m/{name}", 3))
    assert parsed is not None
    assert NOTE_INDEX[parsed[0]] == (NOTE_INDEX[name] + 3) % 12
