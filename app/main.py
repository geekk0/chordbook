import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.api import imports, playlists, songs
from app.chords.fingering import chord_fingering
from app.chords.notation import is_chord_line, parse_chord
from app.chords.transpose import DEFAULT_SPELLING, Spelling, transpose_text
from app.chords.voicing import chord_notes

STATIC_DIR = Path(__file__).parent / "static"

# The UI is plain files from our own origin, so the policy can be strict: no inline script or
# style, no third-party origins. Song text comes from untrusted sites and is only ever put into
# the page with textContent. Swagger UI (/docs) needs a CDN and inline script, so it is exempt.
_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)
_DOCS_PATHS = ("/docs", "/redoc", "/openapi.json")

app = FastAPI(title="chordbook")


@app.middleware("http")
async def security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    path = request.url.path
    if not path.startswith(_DOCS_PATHS):
        response.headers["Content-Security-Policy"] = _CSP
    if not path.startswith("/api/"):
        # Static files are revalidated on every load (cheap, they carry an ETag), so a deploy
        # is picked up at once; the service worker, not the HTTP cache, provides offline use.
        response.headers["Cache-Control"] = "no-cache"
    return response


app.include_router(songs.router)
app.include_router(imports.router)
app.include_router(playlists.router)


class TransposeRequest(BaseModel):
    text: str = Field(max_length=50_000)
    steps: int = Field(ge=-11, le=11)
    spelling: Spelling = DEFAULT_SPELLING


class ChordToken(BaseModel):
    """One chord in the text: where it is, so a client can make it tappable."""

    line: int
    start: int
    end: int
    name: str


class BarreShape(BaseModel):
    fret: int
    first_string: int  # 0 = low E
    last_string: int


class ChordShape(BaseModel):
    """How a chord is played: a fingering for the diagram and the notes to sound."""

    frets: list[int | None] | None  # low E first; None = muted, 0 = open; null = no fingering found
    barre: BarreShape | None
    notes: list[int]  # MIDI numbers of the strings that sound, lowest first


class TransposeResponse(BaseModel):
    text: str
    # 0-based indexes of lines that are chord lines, so clients can style them without
    # re-implementing chord recognition.
    chord_lines: list[int]
    chords: list[ChordToken]
    shapes: dict[str, ChordShape]  # by chord name; every name in `chords` has one


def _shape(name: str) -> ChordShape:
    fingering = chord_fingering(name)
    if fingering is None:  # exotic chord: no diagram, but still something to hear
        return ChordShape(frets=None, barre=None, notes=chord_notes(name))
    barre = fingering.barre
    return ChordShape(
        frets=list(fingering.frets),
        barre=None
        if barre is None
        else BarreShape(
            fret=barre.fret, first_string=barre.first_string, last_string=barre.last_string
        ),
        notes=fingering.notes,
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/transpose")
async def transpose(body: TransposeRequest) -> TransposeResponse:
    text = transpose_text(body.text, body.steps, body.spelling)
    chord_lines: list[int] = []
    chords: list[ChordToken] = []
    for i, line in enumerate(text.split("\n")):
        if not is_chord_line(line):
            continue
        chord_lines.append(i)
        for match in re.finditer(r"\S+", line):
            if parse_chord(match.group()) is not None:
                chords.append(
                    ChordToken(line=i, start=match.start(), end=match.end(), name=match.group())
                )
    shapes = {name: _shape(name) for name in dict.fromkeys(c.name for c in chords)}
    return TransposeResponse(text=text, chord_lines=chord_lines, chords=chords, shapes=shapes)


# Must stay last: a mount at "/" would shadow routes registered after it.
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="ui")
