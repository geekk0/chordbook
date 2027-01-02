"""Finding a playable guitar fingering for a chord symbol (standard tuning, no capo).

The usual chords have the shapes everybody plays, listed in shapes.py. For the rest a search over
the fretboard picks the most comfortable shape: the lowest sounded string carries the bass (the
root, or the slash bass), the essential chord tones are all present, the fretted notes fit in four
frets, at most four fingers are needed (a barre counts as one), and strings are only muted at the
ends. Candidates are ranked by how many strings sound, how low on the neck they are, open strings,
and finger count.
"""

from dataclasses import dataclass
from functools import lru_cache

from app.chords.notation import parse_chord
from app.chords.pitch import NOTE_INDEX
from app.chords.shapes import usual_shape
from app.chords.voicing import intervals

OPEN_STRINGS = (40, 45, 50, 55, 59, 64)  # E2 A2 D3 G3 B3 E4, low to high
MAX_FRET = 14
MAX_SPAN = 3  # fretted notes within four frets
MAX_FINGERS = 4
WIDE_BARRE_BONUS = 1.5  # a barre over 4+ strings is the normal way to play such chords
SPAN_FREE = 2  # a hand covers three frets comfortably; every fret beyond that costs
OPEN_NEAR_NUT = (
    3  # open strings belong to shapes at the nut; above this a shape is fretted all over
)
OPEN_FAR_PENALTY = 1.5
HIGH_FRET = 5  # shapes reaching beyond this are penalised: nobody reads a 7th-fret open-string mix
_BASS_STRINGS = range(4)  # the bass sits on the E, A, D or G string
_POWER_CHORD_BASS_STRINGS = range(2)  # a root-and-fifth chord is played on the low strings


@dataclass(frozen=True)
class Barre:
    fret: int
    first_string: int  # indexes into the six strings, low E = 0
    last_string: int


@dataclass(frozen=True)
class Fingering:
    frets: tuple[int | None, ...]  # per string, low E first; None = muted, 0 = open
    barre: Barre | None

    @property
    def notes(self) -> list[int]:
        """MIDI numbers of the sounded strings, lowest first."""
        return [OPEN_STRINGS[s] + f for s, f in enumerate(self.frets) if f is not None]


def _barre(frets: tuple[int | None, ...]) -> Barre | None:
    """The barre of a shape: one finger laid across the lowest fretted fret.

    It counts when it reaches over four or more strings (Bm as x24432, F as 133211), or when it
    flattens a run of three neighbouring strings (A as x02220). Two fingers that happen to sit on
    the same fret with a string between them (D as xx0232) are not a barre.
    """
    fretted = [f for f in frets if f]
    if not fretted:
        return None
    lowest = min(fretted)
    at_lowest = [s for s, f in enumerate(frets) if f == lowest]
    if len(at_lowest) < 2:
        return None
    first, last = at_lowest[0], at_lowest[-1]
    if any(f is None or f < lowest for f in frets[first : last + 1]):
        return None  # a muted or open string under the bar: it cannot be a barre
    wide = last - first >= 3
    flat_run = last - first == len(at_lowest) - 1 and len(at_lowest) >= 3
    return Barre(lowest, first, last) if wide or flat_run else None


def _fingers(frets: tuple[int | None, ...], barre: Barre | None) -> int:
    fretted = [f for f in frets if f]
    if barre is None:
        return len(fretted)
    return 1 + sum(1 for f in fretted if f > barre.fret)


def _same_finger_twice(frets: tuple[int | None, ...], barre: Barre | None) -> bool:
    """Four fretted notes, two of them on the lowest fret with an open or muted string between
    them (F as 10321x): the pinky would have to sit on the lowest fret. With fewer notes it is
    just two fingers on one fret (A7 as x02020), and when the strings between them are fretted
    higher it is also fine (D as xx0232)."""
    if barre is not None:
        return False
    fretted = [(s, f) for s, f in enumerate(frets) if f]
    if len(fretted) < MAX_FINGERS:
        return False
    lowest = min(f for _, f in fretted)
    strings = [s for s, f in fretted if f == lowest]
    return any(
        any(not frets[between] for between in range(a + 1, b))
        for a, b in zip(strings, strings[1:], strict=False)
    )


def _score(frets: tuple[int | None, ...], barre: Barre | None) -> float:
    sounded = [f for f in frets if f is not None]
    fretted = [f for f in sounded if f]
    return (
        1.2 * (6 - len(sounded))
        + 0.2 * (min(fretted) if fretted else 0)
        + 0.5 * (max(fretted) if fretted else 0)
        + 0.6 * max(0, (max(fretted) if fretted else 0) - HIGH_FRET)  # far up the neck
        + 1.0 * max(0, ((max(fretted) - min(fretted)) if fretted else 0) - SPAN_FREE)  # stretch
        + 0.25 * _fingers(frets, barre)
        - (WIDE_BARRE_BONUS if barre and barre.last_string - barre.first_string >= 3 else 0.0)
        + (3.0 if _same_finger_twice(frets, barre) else 0.0)
        - 0.4 * sum(1 for f in sounded if f == 0)
        + (
            OPEN_FAR_PENALTY * sum(1 for f in sounded if f == 0)
            if fretted and min(fretted) > OPEN_NEAR_NUT
            else 0.0
        )
    )


def _is_power_chord_shape(sounded: list[tuple[int, int]]) -> bool:
    """Root, fifth (and octave): three or four strings, and an open string only as the bass."""
    if len(sounded) > 4:
        return False
    return all(fret != 0 for _, fret in sounded[1:])


def _search(tones: frozenset[int], required: frozenset[int], bass_pc: int) -> Fingering | None:
    min_strings = 3 if len(tones) <= 2 else 4
    best: tuple[float, tuple[int, ...], Fingering] | None = None

    def consider(frets: tuple[int | None, ...]) -> None:
        nonlocal best
        sounded = [(s, f) for s, f in enumerate(frets) if f is not None]
        if len(sounded) < min_strings:
            return
        if len(tones) <= 2 and not _is_power_chord_shape(sounded):
            return
        if not required <= {(OPEN_STRINGS[s] + f) % 12 for s, f in sounded}:
            return
        barre = _barre(frets)
        if _fingers(frets, barre) > MAX_FINGERS:
            return
        key = (_score(frets, barre), tuple(-1 if f is None else f for f in frets))
        if best is None or key < (best[0], best[1]):
            best = (key[0], key[1], Fingering(frets, barre))

    def extend(frets: list[int | None], string: int, low: int, high: int) -> None:
        """Choose the frets of strings `string`..5; `low`/`high` bound the fretted notes so far."""
        if string == 6:
            consider(tuple(frets))
            return
        # a muted string is only allowed at the end: everything above it stays muted
        consider(tuple(frets + [None] * (6 - string)))
        for fret in range(MAX_FRET + 1):
            if (OPEN_STRINGS[string] + fret) % 12 not in tones:
                continue
            new_low, new_high = low, high
            if fret:
                new_low, new_high = min(low, fret), max(high, fret)
                if new_high - new_low > MAX_SPAN:
                    continue
            extend([*frets, fret], string + 1, new_low, new_high)

    for bass_string in _POWER_CHORD_BASS_STRINGS if len(tones) <= 2 else _BASS_STRINGS:
        first = (bass_pc - OPEN_STRINGS[bass_string]) % 12
        for bass_fret in (first, first + 12):
            if bass_fret > MAX_FRET:
                continue
            start = [None] * bass_string + [bass_fret]
            low, high = (bass_fret, bass_fret) if bass_fret else (99, 0)
            extend(start, bass_string + 1, low, high)
    return None if best is None else best[2]


@lru_cache(maxsize=4096)
def find_fingering(root_pc: int, quality: str, bass_pc: int) -> Fingering | None:
    chord_intervals = intervals(quality)
    usual = usual_shape(root_pc, chord_intervals, bass_pc)
    if usual is not None:
        return Fingering(usual, _barre(usual))
    tones = frozenset({(root_pc + i) % 12 for i in chord_intervals} | {bass_pc})
    fifth = (root_pc + 7) % 12
    # Most complete first (every tone), then without the fifth (the usual one to leave out), then
    # only the tones that give the chord its identity.
    full = frozenset(tones)
    strict = frozenset(tones - {fifth} | {root_pc, bass_pc})
    core_intervals = (
        {0, 3, 4, 5, 6, 8, 10, 11} if len(chord_intervals) > 4 else set(chord_intervals)
    )
    core = frozenset({(root_pc + i) % 12 for i in core_intervals} - {fifth} | {root_pc, bass_pc})
    for required in (full, strict, core):
        found = _search(tones, required, bass_pc)
        if found is not None:
            return found
    return None


def chord_fingering(symbol: str) -> Fingering | None:
    parsed = parse_chord(symbol)
    if parsed is None:
        return None
    root, quality, bass = parsed
    root_pc = NOTE_INDEX[root]
    return find_fingering(root_pc, quality, NOTE_INDEX[bass] if bass else root_pc)
