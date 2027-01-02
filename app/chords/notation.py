"""Chord token and chord-line recognition for plain-text chord sheets."""

import re

# Possessive quantifiers (3.11+) keep matching linear on junk input such as a
# long run of digits - nested optional groups would otherwise backtrack
# exponentially on a token the regex cannot match.
_EXTENSION = r"(?:sus|add|maj|alt)?[#b+-]?\d{1,2}+"
_QUALITY = (
    r"(?:maj|min|dim|aug|m|M|\+|°|ø)?\d{0,2}+"
    # sus4, (add9), (b9,13), 6/9, a bare sus or alt; then 7+ or 7/5-
    rf"(?:{_EXTENSION}|\({_EXTENSION}(?:[,/]?{_EXTENSION})*+\)|/{_EXTENSION}|sus|alt)*+"
    r"(?:(?<=\d)[+-])?"
)
_NOTE = r"(?:[A-G][#b]?|H)"
_CHORD_RE = re.compile(rf"^(?P<root>{_NOTE})(?P<quality>{_QUALITY})(?:/(?P<bass>{_NOTE}))?$")
_FILLER_RE = re.compile(r"^(?:[|/%\-]+|\(?(?:x\d+|\d+x)\)?|N\.?C\.?)$")
_MAX_TOKEN_LEN = 16


def parse_chord(token: str) -> tuple[str, str, str | None] | None:
    """Split a chord into (root, quality, bass), or None if it is not a chord."""
    if len(token) > _MAX_TOKEN_LEN:
        return None
    match = _CHORD_RE.match(token)
    if match is None:
        return None
    return match["root"], match["quality"], match["bass"]


def is_chord_token(token: str) -> bool:
    return parse_chord(token) is not None


# What stands between the chords of one token: bars, strumming arrows, "let it ring" stars,
# commas, and dashes that lead to another chord (Am-F, Am->F).
_MARKS_RE = re.compile(r"(?:[|↓↑⬇⬆⇓⇑→*,\[\]]|->|[-–—](?=[A-H]))+")


def _token_chords(token: str) -> list[tuple[int, int]] | None:
    """Where the chords of a token are ("F#m↓↑" has one, "|Am|F|" two), or None for a word."""
    if _FILLER_RE.match(token):
        return []
    found: list[tuple[int, int]] = []
    start = 0
    for mark in [*_MARKS_RE.finditer(token), None]:
        first, last = start, mark.start() if mark else len(token)
        start = mark.end() if mark else last
        # Brackets around a chord, or around several: "(Am F)".
        if token[first:last].startswith("("):
            first += 1
        piece = token[first:last]
        if piece.endswith(")") and piece.count(")") > piece.count("("):
            last -= 1
        piece = token[first:last]
        if is_chord_token(piece):
            found.append((first, last))
        elif piece and not _FILLER_RE.match(piece):
            return None
    return found


# "E|-------|" is a string of a tablature: its letter names the string and must not be transposed.
_TAB_RE = re.compile(r"^\s*[A-Ha-h][#b]?\s?[|:]+-{3}")


def find_chords(line: str) -> list[tuple[int, int]]:
    """(start, end) of every chord of a chord line; empty when it is not one.

    Every token has to be a chord or a chart marker (|, x2, N.C., strumming arrows). Requiring
    *all* tokens to qualify is what keeps lyrics like "A" or "Am I the only one" from being
    mistaken for chords.
    """
    if _TAB_RE.match(line):
        return []
    found: list[tuple[int, int]] = []
    for token in re.finditer(r"\S+", line):
        chords = _token_chords(token.group())
        if chords is None:
            return []
        found.extend((token.start() + first, token.start() + last) for first, last in chords)
    return found


def is_chord_line(line: str) -> bool:
    return bool(find_chords(line))
