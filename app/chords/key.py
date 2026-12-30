"""Estimating the key signature of a chord sheet, to spell transposed chords correctly.

Only the *signature* matters for spelling (C/Bb vs A#), and a major key shares it with its
relative minor, so the sheet is matched against the 12 major keys: a chord scores when it is
diatonic to the key (I ii iii IV V vi vii°, plus a major chord on III, the V of vi, as in a
harmonic minor), chords outside the key cost a little, and a sheet that starts or ends on
the tonic (or its relative minor) gets a bonus. Sheets that fit several keys equally well are
reported as such - the caller decides.
"""

from app.chords.notation import is_chord_line, parse_chord
from app.chords.pitch import NOTE_INDEX

# Chord type expected on each scale degree (semitones above the major tonic).
_DIATONIC = {0: "maj", 2: "min", 4: "min", 5: "maj", 7: "maj", 9: "min", 11: "dim"}
_TONIC_BONUS = 2.0
_OUT_OF_KEY_PENALTY = 0.5
_TIE_MARGIN = 1.0
_FLAT_TONICS = frozenset({1, 3, 5, 8, 10})  # Db Eb F Ab Bb
_SHARP_TONICS = frozenset({2, 4, 7, 9, 11})  # D E G A B


def chord_type(quality: str) -> str:
    """Rough chord type: 'maj', 'min', 'dim' or 'sus' (no third, fits major and minor)."""
    if quality.startswith(("dim", "°", "ø")) or (quality.startswith("m") and "b5" in quality):
        return "dim"
    if quality.startswith(("maj", "M")):
        return "maj"
    if quality.startswith("m"):
        return "min"
    if quality.startswith(("sus", "5")):
        return "sus"
    return "maj"


def _chords(lines: list[str]) -> list[tuple[int, str]]:
    result: list[tuple[int, str]] = []
    for line in lines:
        if not is_chord_line(line):
            continue
        for token in line.split():
            parsed = parse_chord(token)
            if parsed is not None:
                result.append((NOTE_INDEX[parsed[0]], chord_type(parsed[1])))
    return result


def _score(tonic: int, chords: list[tuple[int, str]]) -> float:
    total = 0.0
    for root, kind in chords:
        degree = (root - tonic) % 12
        expected = _DIATONIC.get(degree)
        if expected is not None and kind == "sus":
            total += 0.5
        elif expected == kind:
            total += 1.0
        elif degree == 4 and kind == "maj":  # V of the relative minor (E in Am)
            total += 0.5
        else:
            total -= _OUT_OF_KEY_PENALTY
    tonics = {(tonic, "maj"), ((tonic + 9) % 12, "min")}
    for root, kind in (chords[0], chords[-1]):
        if (root, kind) in tonics or (kind == "sus" and root in {t for t, _ in tonics}):
            total += _TONIC_BONUS
    return total


def likely_major_tonics(lines: list[str]) -> list[int]:
    """Major tonics (pitch classes) that fit the sheet best; several when it is ambiguous."""
    chords = _chords(lines)
    if not chords:
        return []
    scores = {tonic: _score(tonic, chords) for tonic in range(12)}
    best = max(scores.values())
    if best <= 0:
        return []
    return [tonic for tonic, score in scores.items() if score >= best - _TIE_MARGIN]


def tonic_prefers_flats(tonic: int) -> bool | None:
    """Spelling of a major key: True = flats, False = sharps, None = C or F#/Gb (no preference)."""
    if tonic in _FLAT_TONICS:
        return True
    if tonic in _SHARP_TONICS:
        return False
    return None
