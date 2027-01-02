# chordbook

Personal songbook for guitar: import a chord sheet by link, read it comfortably on any
device, transpose it, auto-scroll while playing.

![Reader: a transposed sheet with chord diagrams](docs/reader.png)

> Status: working, single user. The Telegram bot is the one part of the
> roadmap not started.

> No songs are included. The app fetches a page only when you give it a link, for your own library;
> chord sheets belong to their authors and sites have their own terms. Songs in the tests and
> screenshots are invented.

## What works today

- **Transposition** of plain-text chord sheets (chords above lyrics): strumming lines
  (`| F#m↓↑ | * |`), H for B in Russian and German sheets, slash chords,
  extended chords, columns kept aligned. Black keys are written as sharps by default, like
  Ultimate Guitar does (checked on real pages); `spelling` can also be `flats`, or `auto`, which
  follows the key signature of the new key (estimated from the chords: C - 2 in a G major song is
  Bb, not A#; when the key is unclear the source's spelling decides).
- **Chord-line detection** that does not mistake lyrics such as "Am I the only one" for chords.
- **SSRF-safe fetcher** for the import by link: scheme/port/credentials checks,
  every redirect hop re-validated, private/loopback/link-local/CGNAT ranges blocked,
  response size and content-type limits.
- **Song storage**: SQLAlchemy 2 (async) + Alembic migrations, Postgres. CRUD at
  `/api/songs` (list returns summaries without text; `PATCH` changes only sent fields).
- **Auth** (single user): `Authorization: Bearer <API_TOKEN>`, constant-time comparison,
  fails closed when `API_TOKEN` is unset. `/health` and `/api/transpose` stay public.
- **Search by title and artist** (`POST /api/import/search`, the "New song" screen): Ultimate Guitar
  first; chordie and guitartabs when it has nothing or the user asks for more. mychords and Google
  open in a new tab: they do not serve search results to the app, but a song link can be imported.
  Results are checked against the request, the chosen one opens in the usual preview. A site that is
  down or has changed its page is reported and skipped.
- **Import by link** (`POST /api/import`, returns a preview, saves nothing): Ultimate Guitar
  importer (`[ch]` markup → plain text, columns kept). Pages are fetched with a Chrome TLS
  fingerprint (curl_cffi) under the same SSRF rules, paced at one request per 2 s.
- **Known sites** (`app/importers/sites.py`): mychords.net, chordie.com, cifraclub.com and
  guitartabs.cc need a little help with their markup, titles or chord names; adding a site is a few
  lines there. 5lad.net and amdm.ru are read by the generic importer as they are.
  cifraclub.com may refuse the app (403); then paste the text.
- **Generic importer** for any other site: no per-site selectors, the page is flattened into
  text blocks and the one with the most chord-only lines wins. Fallback: `POST /api/import/text`
  takes a pasted sheet and returns the same preview.
- **Web UI** (`/`, plain ES modules served by the backend, no build step, mobile-first dark
  theme): song list with client-side fuzzy search and voice search (Web Speech API, EN/RU);
  reader (a lighter column on darker margins; a tap anywhere in the column starts/stops scrolling) with transpose, capo (stored per song), font size, and auto-scroll (speed remembered per
  song; a song without a speed of its own starts at the speed last played, tap to pause, screen wake lock); import by link / pasted text with an editable preview.
  Strict CSP (no inline script/style) and song text is only ever inserted via `textContent`.
- **Chord diagrams and sound**: point at a chord to see how to play it, click it to hear it
  (like Ultimate Guitar). The usual chords have the shapes everybody plays
  (`app/chords/shapes.py`); for any other, the fingering is searched on the fretboard, including
  transposed and slash chords (`app/chords/fingering.py`: bass on the lowest string, essential
  tones present, four-fret span, at most four fingers, barres detected); the notes it sounds are
  played from recorded acoustic guitar notes (E2-G5, `app/static/samples/steel`, ~0.7 MB, cached
  for offline use). If a note has no recording the app falls back to a synthesised string
  (Karplus-Strong with an acoustic-body EQ).
- **Batch import** (`#/import`, from "New song"): paste links or load a browser's bookmarks file,
  and the page fetches them one at a time (Ultimate Guitar: every 4-6 s, 40 pages per run, and it
  stops at the first refusal instead of hammering the site), shows what came back for review (edit
  the title and artist, preview the text, untick what you do not want) and saves the ticked ones.
  Links already in the library are not fetched again; pages that are not chord sheets (tabs,
  ukulele...) are flagged. The list survives a reload.
- **Playlists**: named lists of songs in a chosen order (a setlist, "learning now"). They are
  created and arranged on their own screen (move up/down, remove, add from the library); opened
  from a playlist, the reader shows its songs in a widget in the left margin, the current one
  marked and every one a link (a slim bar with previous/next below 1000px). At the end of a sheet a
  "Next: ..." button opens the next song and starts scrolling it (never automatic: the last line
  shows before the song is over), and any song can be added to a playlist from the reader with a small menu (it shows how many songs each playlist has, marks the ones that already hold the song, and can start a new playlist on the spot; keyboard friendly).
  Deleting a song removes it from every playlist, deleting a playlist keeps the songs.
- **Colour themes**: Night (default), Graphite, Forest, Paper (light), High contrast, and Auto
  (follows the system), chosen from a menu with colour swatches in the library and in the reader,
  remembered per browser. A theme is one block of CSS variables, applied before the first paint
  (no flash); tests check that every theme is complete and readable (WCAG contrast).
- **Installable and offline** (PWA, needs HTTPS or localhost): a service worker caches the app
  shell, the song list, every song you open and every transposition answer (stored under a hash
  of the request, so the chord logic stays on the server). Opening a song warms all 12 keys in
  the background; the list has a "save all for offline" button. Signing out clears the cache.
- **Tuner** (`#/tuner`, 🎸 in the library bar): reference notes for each string, plucked from the same
  recordings as the chords (D2 and E♭2 are the E2 recording slowed down). Standard, Drop D, half and
  full step down, DADGAD and Open G; repeat a note every 2.8 s or play all six. No microphone.
- `POST /api/transpose`, `GET /health`.

## Design notes

- **Deterministic first, no LLM in the core.** Search, ranking and parsing are plain code,
  so results are reproducible and free to run. An LLM may later be added as an optional
  fallback for ambiguous versions or messy pages, behind the same interface.
- **Parsers are plugins.** Ultimate Guitar gets a dedicated importer; every other site goes
  through a generic one that scores page blocks by the share of chord-only lines.
- **Thin clients.** The web UI and the Telegram bot (reduced feature set: search, view,
  transpose) are both clients of the same API, so logic lives in one place.
- **Known limitation:** the fetcher validates DNS answers but does not pin the connection to
  the validated IP, so it is not hardened against DNS rebinding. Fine for a single-user
  deployment; see `app/importers/ssrf.py` before exposing it publicly.

## Development

```bash
uv sync
docker compose --profile test up -d --wait db_test   # throwaway Postgres for the tests
uv run pytest -q          # tests (incl. property-based transposition tests)
uv run ruff check . && uv run ruff format --check .
uv run pyright            # strict type checking
uv run alembic upgrade head            # needs Postgres, see DATABASE_URL in .env.example
uv run alembic revision --autogenerate -m "what changed"   # after editing app/models.py
uv run uvicorn app.main:app --reload
```

API tests run against a real Postgres: the `db_test` service (compose profile `test`, data in
RAM, port 55432) is never started by a plain `docker compose up`. The suite builds the schema from
the Alembic migrations (downgrade to base, upgrade to head) and truncates tables between tests;
it refuses to run against a database whose name doesn't end with `_test`. CI runs the same suite
on a Postgres service and then `alembic check` to make sure models and migrations agree.

Or with Docker: `cp .env.example .env`, put any string into `API_TOKEN` (it is what you sign in with;
while it is empty the API stays closed), then `docker compose up --build` and open
`http://localhost:8000`. Production: see
[`deploy/README.md`](deploy/README.md).

CI runs lint, format check, type check and tests on every push, then builds the image.

## Roadmap

- [x] Song storage (Postgres, SQLAlchemy async, Alembic migrations), token auth
- [x] Ultimate Guitar importer + generic chord-density importer (both tested on
      synthetic pages; the UG one follows the markup of a real page)
- [x] Web UI: mobile-first reader, transpose buttons, auto-scroll with speed control and wake lock
- [x] Client-side fuzzy search + voice search (Web Speech API)
- [ ] Telegram bot (search, view, transpose)
- [x] PWA / offline mode
- [x] Playlists with a defined order
- [x] Deploy behind HTTPS: Caddy + compose, backups, runbook in [`deploy/README.md`](deploy/README.md) (running on an Oracle Cloud Always Free VM)

## How it was built

Written with an AI coding assistant (Claude Code). The idea, the requirements, the design decisions
and checking the result are mine.

## Credits

- Guitar sounds: the *acoustic_guitar_steel* instrument of the **FluidR3_GM** soundfont, via
  [gleitz/midi-js-soundfonts](https://github.com/gleitz/midi-js-soundfonts), licensed
  [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/). The notes E2-G5 were split into
  separate files, otherwise unaltered. See `app/static/samples/steel/LICENSE.txt`.

## License

MIT, see [LICENSE](LICENSE). The guitar samples keep their own license (CC BY 3.0, see Credits).
