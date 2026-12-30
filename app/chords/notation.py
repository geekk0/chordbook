"""Chord token and chord-line recognition for plain-text chord sheets."""

import re

# Possessive quantifiers (3.11+) keep matching linear on junk input such as a
# long run of digits - nested optional groups would otherwise backtrack
# exponentially on a token the regex cannot match.
_QUALITY = r"(?:maj|min|dim|aug|m|M|\+|°|ø)?\d{0,2}+(?:(?:sus|add|maj|alt)?[#b+-]?\d{1,2}+)*+"
_CHORD_RE = re.compile(rf"^(?P<root>[A-G][#b]?)(?P<quality>{_QUALITY})(?:/(?P<bass>[A-G][#b]?))?$")
_FILLER_RE = re.compile(r"^(?:[|/%\-]+|x\d+|N\.?C\.?)$")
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


def is_chord_line(line: str) -> bool:
    """True when every token is a chord or a chart marker (|, x2, N.C.) and at least one is a chord.

    Requiring *all* tokens to qualify is what keeps lyrics like "A" or "Am I
    the only one" from being mistaken for chords.
    """
    tokens = line.split()
    if not tokens:
        return False
    has_chord = False
    for token in tokens:
        if is_chord_token(token):
            has_chord = True
        elif not _FILLER_RE.match(token):
            return False
    return has_chord
