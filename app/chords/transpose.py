"""Transposition of chord sheets written as chords above lyrics."""

import re
from typing import Literal

from app.chords.key import likely_major_tonics, tonic_prefers_flats
from app.chords.notation import is_chord_line, parse_chord
from app.chords.pitch import FLATS, NOTE_INDEX, SHARPS

Spelling = Literal["sharps", "flats", "auto"]
# Ultimate Guitar always writes sharps when transposing (checked on real pages), so that is what
# a user coming from there expects; "auto" follows the key signature of the new key instead.
DEFAULT_SPELLING: Spelling = "sharps"


def _shift_note(note: str, steps: int, *, flats: bool) -> str:
    scale = FLATS if flats else SHARPS
    return scale[(NOTE_INDEX[note] + steps) % 12]


def transpose_chord(chord: str, steps: int, *, flats: bool = False) -> str:
    """Transpose one chord token; anything that is not a chord is returned unchanged."""
    parsed = parse_chord(chord)
    if parsed is None:
        return chord
    root, quality, bass = parsed
    result = _shift_note(root, steps, flats=flats) + quality
    if bass is not None:
        result += "/" + _shift_note(bass, steps, flats=flats)
    return result


def _uses_flats(lines: list[str]) -> bool:
    for line in lines:
        for token in line.split():
            parsed = parse_chord(token)
            if parsed is None:
                continue
            root, _, bass = parsed
            if root.endswith("b") or (bass is not None and bass.endswith("b")):
                return True
    return False


def transpose_line(line: str, steps: int, *, flats: bool = False) -> str:
    """Transpose a chord line while keeping each chord in its original column.

    A chord that gets longer (A -> A#) must not shift the chords after it
    relative to the lyric line below, so the line is rebuilt column by column
    and a separating space is inserted only when two chords would touch.
    """
    out = ""
    for match in re.finditer(r"\S+", line):
        new = transpose_chord(match.group(), steps, flats=flats)
        if out and len(out) >= match.start():
            out += " "
        else:
            out += " " * (match.start() - len(out))
        out += new
    return out


def _choose_flats(chord_lines: list[str], steps: int) -> bool:
    """Flats or sharps for the transposed sheet.

    Follows the key signature of the *new* key (C - 2 in a G major song is Bb, not A#). When
    the key cannot be told (a few chords that fit several keys, or C / F# with no preference)
    the spelling of the source decides: a sheet that already has a flat chord stays in flats.
    """
    votes = {tonic_prefers_flats((t + steps) % 12) for t in likely_major_tonics(chord_lines)}
    votes.discard(None)
    if len(votes) == 1:
        return votes.pop() is True
    return _uses_flats(chord_lines)


def transpose_text(text: str, steps: int, spelling: Spelling = DEFAULT_SPELLING) -> str:
    """Transpose every chord line of a sheet, leaving lyrics untouched.

    `spelling` picks how black keys are written: "sharps" (A#), "flats" (Bb), or "auto"
    (by the key signature of the new key). Zero (or a whole octave) returns the text as it
    is, spelling included.
    """
    if steps % 12 == 0:
        return text
    lines = text.split("\n")
    chord_lines = [line for line in lines if is_chord_line(line)]
    flats = _choose_flats(chord_lines, steps) if spelling == "auto" else spelling == "flats"
    return "\n".join(
        transpose_line(line, steps, flats=flats) if is_chord_line(line) else line for line in lines
    )
