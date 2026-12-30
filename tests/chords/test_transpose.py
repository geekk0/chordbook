import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.chords.notation import is_chord_line, is_chord_token, parse_chord
from app.chords.pitch import NOTE_INDEX
from app.chords.transpose import Spelling, transpose_chord, transpose_line, transpose_text


class TestChordTokens:
    @pytest.mark.parametrize(
        "token",
        [
            "C",
            "Am",
            "F#m7",
            "Bb",
            "Cmaj7",
            "Dsus4",
            "E7sus4",
            "G/B",
            "Am7/G",
            "C#dim",
            "Gadd9",
            "F#m7b5",
            "C13",
        ],
    )
    def test_recognises_chords(self, token: str) -> None:
        assert is_chord_token(token)

    @pytest.mark.parametrize(
        "token", ["Bad", "Add", "I", "the", "Hello", "H", "A#x", "", "C" + "1" * 40]
    )
    def test_rejects_words_and_junk(self, token: str) -> None:
        assert not is_chord_token(token)


class TestChordLines:
    def test_chord_line_with_markers(self) -> None:
        assert is_chord_line("Am   F  | C   G  x2")

    def test_lyrics_are_not_chord_lines(self) -> None:
        assert not is_chord_line("Am I the only one")
        assert not is_chord_line("")
        assert not is_chord_line("| x2 |")


class TestTransposeChord:
    def test_quality_and_bass_are_preserved(self) -> None:
        assert transpose_chord("Am7/G", 2) == "Bm7/A"

    def test_wraps_around_the_octave(self) -> None:
        assert transpose_chord("B", 1) == "C"
        assert transpose_chord("C", -1) == "B"

    def test_flats_preference(self) -> None:
        assert transpose_chord("C", 1, flats=True) == "Db"
        assert transpose_chord("C", 1, flats=False) == "C#"

    def test_non_chord_is_unchanged(self) -> None:
        assert transpose_chord("hello", 5) == "hello"


class TestTransposeLine:
    def test_keeps_columns_when_chords_keep_their_length(self) -> None:
        assert transpose_line("Am      F", 2) == "Bm      G"

    def test_inserts_space_when_a_chord_grows_into_its_neighbour(self) -> None:
        assert transpose_line("A B", 1) == "A# C"
        assert transpose_line("G A", 1) == "G# A#"

    def test_leading_indent_is_kept(self) -> None:
        assert transpose_line("    Am", 2) == "    Bm"


def auto(text: str, steps: int) -> str:
    return transpose_text(text, steps, spelling="auto")


class TestTransposeText:
    SHEET = "Am       F\nHello darling\nC        G\nAm I the only one"

    def test_only_chord_lines_change(self) -> None:
        assert auto(self.SHEET, 2) == ("Bm       G\nHello darling\nD        A\nAm I the only one")

    def test_sheet_with_flats_stays_in_flats(self) -> None:
        assert auto("Bb  Eb", 3) == "Db  Gb"
        assert auto("Bb  F", 3) == "Db  Ab"

    def test_ambiguous_sheet_follows_the_new_key_when_candidates_agree(self) -> None:
        # A D fits A major and D major; both land in flat keys (Bb / Eb) after +1.
        assert auto("A   D", 3) == "C   F"
        assert auto("A   D", 1) == "Bb  Eb"

    def test_ambiguous_sheet_with_disagreeing_candidates_keeps_the_source_spelling(self) -> None:
        # Db E fits both Db and E major; +6 lands on G (sharps) or Bb (flats): the source decides.
        assert auto("Db  E", 6) == "G   Bb"
        assert auto("C#  E", 6) == "G   A#"

    def test_zero_steps_is_identity(self) -> None:
        assert auto(self.SHEET, 0) == self.SHEET

    @pytest.mark.parametrize("text", ["A#  D#\nla", "Bb  Eb\nla", "Am  F\nla"])
    def test_zero_and_full_octave_keep_the_original_spelling(self, text: str) -> None:
        assert auto(text, 0) == text
        assert auto(text, 12) == text


class TestKeyAwareSpelling:
    """The spelling follows the key signature of the new key, not the source's accidentals."""

    G_MAJOR = "G        C        D        Em\nla la la\nG   D   Em   C\nla la"

    def test_capo_style_downshift_gives_flats(self) -> None:
        # The case that started this: C - 2 in a G major song is Bb, not A#.
        sheet = "C        D        Em7\nBecause maybe\nEm7  G  Dsus4  A7sus4"
        assert auto(sheet, -2).splitlines()[0] == "Bb       C        Dm7"

    def test_g_major_up_one_is_a_flat_key(self) -> None:
        assert auto(self.G_MAJOR, 1).splitlines()[0] == "Ab       Db       Eb       Fm"

    def test_g_major_up_two_is_a_sharp_key(self) -> None:
        assert auto(self.G_MAJOR, 2).splitlines()[0] == "A        D        E        F#m"

    def test_flat_source_moves_to_sharps_in_a_sharp_key(self) -> None:
        # Ab major (4 flats) +8 = E major (4 sharps): no Dbm, it is C#m
        assert auto("Ab  Db  Eb  Fm\nla", 8) == "E   A   B   C#m\nla"

    def test_sharp_source_moves_to_flats_in_a_flat_key(self) -> None:
        # E major (4 sharps) -3 = Db major (5 flats): Gb, not F#
        assert auto("E   A   B   C#m", -3) == "Db  Gb  Ab  Bbm"

    def test_slash_bass_uses_the_same_spelling(self) -> None:
        assert auto("G  D/F#  Em  C", 1) == "Ab Eb/G  Fm  Db"

    def test_minor_key_uses_the_signature_of_its_relative_major(self) -> None:
        # Em G D Am (E minor ~ G major) +1 -> Fm Ab Eb Bbm (F minor ~ Ab major).
        # Columns are kept, so a chord that grew (G -> Ab) eats part of the gap.
        assert auto("Em  G  D  Am", 1) == "Fm  Ab Eb Bbm"

    def test_no_clear_key_keeps_flats_from_the_source(self) -> None:
        assert auto("Bb  Eb", 3) == "Db  Gb"


_SHARP_ROOTS = st.sampled_from(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])
_QUALITIES = st.sampled_from(["", "m", "7", "m7", "maj7", "sus4", "dim"])


@given(root=_SHARP_ROOTS, quality=_QUALITIES, steps=st.integers(min_value=-11, max_value=11))
def test_transpose_round_trip(root: str, quality: str, steps: int) -> None:
    chord = root + quality
    assert transpose_chord(transpose_chord(chord, steps), -steps) == chord


@given(root=_SHARP_ROOTS, quality=_QUALITIES)
def test_full_octave_is_identity(root: str, quality: str) -> None:
    chord = root + quality
    assert transpose_chord(chord, 12) == chord


_CHORDS = st.builds(
    lambda root, quality: root + quality,
    _SHARP_ROOTS,
    st.sampled_from(["", "m", "7", "m7", "sus4"]),
)


@given(
    chords=st.lists(_CHORDS, min_size=1, max_size=12),
    steps=st.integers(min_value=-11, max_value=11),
    spelling=st.sampled_from(["sharps", "flats", "auto"]),
)
def test_spelling_never_changes_the_pitch(
    chords: list[str], steps: int, spelling: Spelling
) -> None:
    """Whatever spelling is chosen, every chord lands on the right pitch class."""
    source = "  ".join(chords)
    result = transpose_text(source, steps, spelling).split()
    assert len(result) == len(chords)
    for before, after in zip(chords, result, strict=True):
        original = parse_chord(before)
        shifted = parse_chord(after)
        assert original is not None
        assert shifted is not None
        assert NOTE_INDEX[shifted[0]] == (NOTE_INDEX[original[0]] + steps) % 12
        assert shifted[1] == original[1]


class TestSpellingModes:
    SHEET = "G        C        D        Em\nla la la"

    def test_sharps_is_the_default_and_matches_ultimate_guitar(self) -> None:
        # UG, +1 on "Am G C F" gives "A#m G# C# F#"; +3 gives "Cm A# D# G#".
        assert transpose_text("Am  G  C  F", 1) == "A#m G# C# F#"
        assert transpose_text("Am  G  C  F", 3) == "Cm  A# D# G#"
        assert transpose_text(self.SHEET, 1).splitlines()[0] == "G#       C#       D#       Fm"

    def test_flats_always_uses_flats(self) -> None:
        assert transpose_text("Am  G  C  F", 3, "flats") == "Cm  Bb Eb Ab"
        assert transpose_text("E   A   B   C#m", 1, "flats") == "F   Bb  C   Dm"

    def test_auto_follows_the_new_key(self) -> None:
        assert (
            transpose_text(self.SHEET, 1, "auto").splitlines()[0] == "Ab       Db       Eb       Fm"
        )
        assert (
            transpose_text(self.SHEET, 2, "auto").splitlines()[0]
            == "A        D        E        F#m"
        )

    def test_sharps_rewrites_flat_chords_of_the_source(self) -> None:
        assert transpose_text("Bb  Eb", 2, "sharps") == "C   F"
        assert transpose_text("Bb  Eb", 1, "sharps") == "B   E"
        assert transpose_text("Ab  Db", 2, "sharps") == "A#  D#"

    @pytest.mark.parametrize("spelling", ["sharps", "flats", "auto"])
    def test_zero_steps_keeps_the_source_in_every_mode(self, spelling: Spelling) -> None:
        assert transpose_text("Bb  F#  Eb", 0, spelling) == "Bb  F#  Eb"
