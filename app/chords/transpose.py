"""Transposition of chord sheets written as chords above lyrics."""

import re
from collections.abc import Callable
from typing import Literal

from app.chords.key import likely_major_tonics, tonic_prefers_flats
from app.chords.notation import find_chords, is_chord_line, parse_chord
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
        for start, end in find_chords(line):
            parsed = parse_chord(line[start:end])
            if parsed is None:
                continue
            root, _, bass = parsed
            if root.endswith("b") or (bass is not None and bass.endswith("b")):
                return True
    return False


def _rewrite_chords(line: str, rename: Callable[[str], str]) -> str:
    """Rename the chords of a chord line while keeping each one in its original column.

    A chord that gets longer (A -> A#) must not shift the chords after it
    relative to the lyric line below, so the line is rebuilt column by column
    and a separating space is inserted only when two chords would touch.
    """
    chords = find_chords(line)
    out = ""
    for match in re.finditer(r"\S+", line):
        new, done = "", match.start()
        for start, end in chords:
            if match.start() <= start < match.end():  # the rest of the token (|, arrows) stays
                new += line[done:start] + rename(line[start:end])
                done = end
        new += line[done : match.end()]
        if out and len(out) >= match.start():
            out += " "
        else:
            out += " " * (match.start() - len(out))
        out += new
    return out


def transpose_line(line: str, steps: int, *, flats: bool = False) -> str:
    """Transpose a chord line, columns kept; a line that is not one is returned unchanged."""
    if not is_chord_line(line):
        return line
    return _rewrite_chords(line, lambda chord: transpose_chord(chord, steps, flats=flats))


_H_NAMES = {"H": "B", "B": "Bb"}


def _from_h(chord: str) -> str:
    parsed = parse_chord(chord)
    if parsed is None:
        return chord
    root, quality, bass = parsed
    name = _H_NAMES.get(root, root) + quality
    return name if bass is None else f"{name}/{_H_NAMES.get(bass, bass)}"


def english_names(lines: list[str]) -> list[str]:
    """Sheets in the German and Russian notation call B "H", and there a plain "B" is B flat."""
    names = (parse_chord(line[a:b]) for line in lines for a, b in find_chords(line))
    if not any(n and "H" in (n[0], n[2]) for n in names):
        return lines
    return [_rewrite_chords(line, _from_h) if is_chord_line(line) else line for line in lines]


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
    is, spelling included, except that H becomes B.
    """
    lines = english_names(text.split("\n"))
    if steps % 12 == 0:
        return "\n".join(lines)
    chord_lines = [line for line in lines if is_chord_line(line)]
    flats = _choose_flats(chord_lines, steps) if spelling == "auto" else spelling == "flats"
    return "\n".join(
        transpose_line(line, steps, flats=flats) if is_chord_line(line) else line for line in lines
    )
