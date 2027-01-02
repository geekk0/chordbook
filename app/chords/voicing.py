"""Turning a chord symbol into guitar-like notes, so a client can play it.

The notes are MIDI numbers for a strummed, root-position voicing: lowest note is the bass (the
slash bass if there is one, else the root), and the chord tones are stacked upwards, repeating an
octave higher, up to six strings. It is not an exact fingering of the chord shape - it is what
sounds like that chord when strummed on six strings.
"""

import re

from app.chords.notation import parse_chord
from app.chords.pitch import NOTE_INDEX

LOWEST_BASS = 40  # E2, the low E string
MAX_NOTES = 6  # six strings
HIGHEST_NOTE = 79  # G5

_ACCIDENTAL = {"": 0, "#": 1, "+": 1, "b": -1, "-": -1}
_PART_RE = re.compile(r"(sus|add|maj|alt)?([#b+-]?)(\d{1,2})")
# Other ways to write the same chord, rewritten in this order to the ones understood below.
_ALIASES = tuple(
    (re.compile(pattern), replacement)
    for pattern, replacement in (
        (r"^-(?=[679])", "m"),  # C-7
        (r"^(maj|M)$", ""),  # "Cmaj" is plain C major
        (r"sus(?!\d)", "sus4"),
        (r"alt(?!\d)", "#5#9"),
        (r"5-$", "b5"),  # Am7/5-
        (r"5\+$", "#5"),
        (r"7\+$", "maj7"),  # C7+ and Am7+ of Russian sheets
        (r"^(m?)69$", r"\g<1>6add9"),
        (r"/4", "sus4"),  # E7/4
        (r"[/(](?=\d)", "add"),  # 6/9, C(9)
        (r"[/(]", ""),
        (r"[),]", " "),  # keeps the numbers of 7(b9,13) apart
    )
)
# Degrees (as written in chord names) to semitones above the root.
_DEGREE = {2: 2, 4: 5, 5: 7, 6: 9, 7: 10, 9: 14, 11: 17, 13: 21}


def intervals(quality: str) -> list[int]:
    """Semitones above the root of the chord tones, e.g. "m7" -> [0, 3, 7, 10]."""
    for pattern, replacement in _ALIASES:
        quality = pattern.sub(replacement, quality)
    if quality == "5":  # power chord: root and fifth only
        return [0, 7]
    triad = [0, 4, 7]
    major_seventh = False
    minor_seventh = 10
    rest = quality
    for prefix, third, fifth in (
        ("dim", 3, 6),
        ("°", 3, 6),
        ("aug", 4, 8),
        ("+", 4, 8),
        ("ø", 3, 6),
    ):
        if rest.startswith(prefix):
            triad = [0, third, fifth]
            rest = rest[len(prefix) :]
            if prefix in ("dim", "°"):
                minor_seventh = 9  # a fully diminished seventh: Cdim7 is C Eb Gb A
            if prefix == "ø" and not rest.startswith("7"):
                rest = "7" + rest
            break
    else:
        if rest.startswith(("maj", "M")):
            major_seventh = True
            rest = rest[3:] if rest.startswith("maj") else rest[1:]
        elif rest.startswith(("min", "m")):
            triad = [0, 3, 7]
            rest = rest[3:] if rest.startswith("min") else rest[1:]
    if rest.startswith("maj"):  # e.g. "mmaj7"
        major_seventh = True
        rest = rest[3:]

    tones = list(triad)
    for modifier, accidental, number in _PART_RE.findall(rest):
        degree = int(number)
        if degree == 5 and not modifier:
            if accidental:  # b5 / #5 alter the fifth of the triad
                tones[2] = 7 + _ACCIDENTAL[accidental]
            continue
        base = _DEGREE.get(degree)
        if base is None:
            continue
        shift = _ACCIDENTAL[accidental]
        if modifier == "sus":
            tones[1] = base + shift
        elif modifier == "add" or degree in (2, 4, 6):
            tones.append(base + shift)
        else:
            # 7, 9, 11, 13: the chord includes the seventh (major after "maj") and the tension.
            tones.append(11 if major_seventh else minor_seventh)
            if degree > 7:
                tones.append(base + shift)
    if major_seventh and not any(t % 12 in (10, 11) for t in tones[3:]):
        tones.append(11)
    return sorted({t % 12 for t in tones} | {0})


def _bass_note(pitch_class: int) -> int:
    return LOWEST_BASS + (pitch_class - LOWEST_BASS) % 12


def chord_notes(symbol: str) -> list[int]:
    """MIDI notes to strum for a chord symbol (empty for a token that is not a chord)."""
    parsed = parse_chord(symbol)
    if parsed is None:
        return []
    root, quality, bass = parsed
    root_pc = NOTE_INDEX[root]
    bass_pc = NOTE_INDEX[bass] if bass is not None else root_pc
    pitch_classes = {(root_pc + i) % 12 for i in intervals(quality)} | {bass_pc}

    note = _bass_note(bass_pc)
    notes = [note]
    while len(notes) < MAX_NOTES:
        # next chord tone strictly above the previous note
        step = next(s for s in range(1, 13) if (note + s) % 12 in pitch_classes)
        note += step
        if note > HIGHEST_NOTE:
            break
        notes.append(note)
    return notes
