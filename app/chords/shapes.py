"""The guitar shapes everybody knows: open chords, the usual slash chords, and movable shapes.

A shape is written like a tab: low E first, x = muted. The tests check every one of them
against the notes of its chord.
"""

from app.chords.notation import parse_chord
from app.chords.pitch import NOTE_INDEX
from app.chords.voicing import intervals

Frets = tuple[int | None, ...]

OPEN = """
C x32010  D xx0232  Eb xx1343  E 022100  G 320003  A x02220
Dm xx0231  Ebm xx1342  Em 022000  Am x02210
C7 x32310  D7 xx0212  Eb7 xx1323  E7 020100  G7 320001  A7 x02020  B7 x21202
Dm7 xx0211  Ebm7 xx1322  Em7 020000  Am7 x02010  Bm7 x20202
Cmaj7 x32000  Dmaj7 xx0222  Ebmaj7 xx1333  Emaj7 021100  Fmaj7 xx3210  Gmaj7 320002  Amaj7 x02120
C6 x32210  D6 xx0202  E6 022120  G6 320000  A6 x02222  Bb6 x10031  B6 x21102
Dm6 xx0201  Em6 022020  Am6 x02212  Bm6 x20102
C9 x32330  E9 020102  G9 320201  A9 x02423
Em9 020002  Am9 x02413
Cmaj9 x32430  Emaj9 021102  Gmaj9 320202
Cadd9 x32030  Dadd9 x54230  Eadd9 024100  Gadd9 320203  Aadd9 x02420
Emadd9 024000  Amadd9 x02410
Csus2 x30033  Dsus2 xx0230  Esus2 024400  Fsus2 xx3011  Gsus2 300033  Asus2 x02200
Csus4 x33011  Dsus4 xx0233  Esus4 022200  Gsus4 330013  Asus4 x02230
D7sus4 xx0213  E7sus4 020200  G7sus4 330011  A7sus4 x02030
Ddim xx0131  Adim x0121x  Ddim7 xx0101  Adim7 x01212
Caug x32110  Daug xx0332  Eaug 032110  Gaug 321003  Aaug x03221  Bbaug x10332  Baug x21003
E7b9 020101  A7b9 x02323
G/B x20003  G/D xx0003  G/F# 220003
C/G 332010  C/E 032010  C/B x22010
D/F# 200232  D/A x00232  D/C x30232
Am/G 302010  Am/E 002210  Am/C x32210  Am/F# 202210
A/C# x42220  A/E 002220  A/G 302220
Em/D xx0000  Em/B x22000
E/G# 422100  E/B x22100
Dm/A x00231  Dm/C x30231  Dm/F xx3231
F/A x03211  Bm/A x04432  Bm/F# 224432
"""

# Frets relative to the root, from the root's string up: E (0), A (1) or D (2). Put where the
# root is, like F = the E shape on the first fret. x = muted.
MOVABLE = """
-       0  0 2 2 1 0 0
-       1  0 2 2 2 0
m       0  0 2 2 0 0 0
m       1  0 2 2 1 0
7       0  0 2 0 1 0 0
7       1  0 2 0 2 0
m7      0  0 2 0 0 0 0
m7      1  0 2 0 1 0
maj7    0  0 2 1 1 0 0
maj7    1  0 2 1 2 0
6       2  0 2 0 2
m6      2  0 2 0 1
9       1  0 -1 0 0 x
m9      0  0 2 0 0 0 2
m9      1  0 -2 0 0 x
maj9    1  0 -1 1 0 x
add9    2  0 -1 -2 0
sus2    1  0 2 2 0 0
sus4    0  0 2 2 2 0 0
sus4    1  0 2 2 3 0
7sus4   0  0 2 0 2 0 0
7sus4   1  0 2 0 3 0
dim     1  0 1 2 1 x
dim     2  0 1 3 1
dim7    1  0 1 -1 1 x
dim7    2  0 1 0 1
m7b5    1  0 1 0 1 x
m7b5    2  0 1 1 1
aug     1  0 -1 -2 -2 x
aug     2  0 -1 -1 -2
7#9     1  0 -1 0 1 x
7b9     1  0 -1 0 -1 x
mmaj7   0  0 2 1 0 0 0
mmaj7   1  0 2 1 1 0
"""
HIGHEST = 11  # further up the neck a movable shape is not the usual choice

_Tones = tuple[int, ...]


def _parse_open() -> dict[tuple[int, _Tones, int], Frets]:
    words = OPEN.split()
    shapes: dict[tuple[int, _Tones, int], Frets] = {}
    for symbol, tab in zip(words[::2], words[1::2], strict=True):
        parsed = parse_chord(symbol)
        if parsed is None:
            raise ValueError(f"not a chord: {symbol}")
        root, quality, bass = parsed
        key = (NOTE_INDEX[root], tuple(intervals(quality)), NOTE_INDEX[bass or root])
        shapes[key] = tuple(None if c == "x" else int(c) for c in tab)
    return shapes


def _parse_movable() -> dict[_Tones, list[tuple[int, Frets]]]:
    shapes: dict[_Tones, list[tuple[int, Frets]]] = {}
    for line in MOVABLE.strip().splitlines():
        quality, string, *offsets = line.split()
        tones = tuple(intervals("" if quality == "-" else quality))
        shape = tuple(None if o == "x" else int(o) for o in offsets)
        shapes.setdefault(tones, []).append((int(string), shape))
    return shapes


_OPEN = _parse_open()
_MOVABLE = _parse_movable()
_ROOT_STRINGS = (4, 9, 2)  # pitch classes of the open E, A and D strings


def usual_shape(root_pc: int, chord_intervals: list[int], bass_pc: int) -> Frets | None:
    """The well-known shape of a chord, or None when it has none."""
    tones = tuple(chord_intervals)
    known = _OPEN.get((root_pc, tones, bass_pc))
    if known is not None or bass_pc != root_pc:
        return known
    fitting: list[tuple[int, Frets]] = []
    for string, offsets in _MOVABLE.get(tones, []):
        fret = (root_pc - _ROOT_STRINGS[string]) % 12
        frets = [None if o is None else fret + o for o in offsets]
        used = [f for f in frets if f is not None]
        if min(used) >= 0 and max(used) <= HIGHEST:
            fitting.append((max(used), (*[None] * string, *frets)))
    return min(fitting, key=lambda item: item[0])[1] if fitting else None
