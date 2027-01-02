"""Try real links without starting the app: fetch each page and show what the importer makes of it.

uv run python -m tools.check_import https://example.com/song ...

Nothing is saved. Fetchers are the ones the app uses, so an answer here is the answer there.
"""

import asyncio
import sys

import httpx

from app.chords.notation import is_chord_line
from app.importers.base import ImportFailed
from app.importers.browser_fetch import fetch_text_as_browser
from app.importers.generic import GenericImporter
from app.importers.sites import SiteImporter
from app.importers.ssrf import FetchError, UnsafeUrlError, fetch_public_text
from app.importers.ultimate_guitar import UltimateGuitarImporter


async def check(url: str) -> bool:
    importers = (
        UltimateGuitarImporter(fetch_text_as_browser),
        SiteImporter(fetch_public_text),
        GenericImporter(fetch_public_text),
    )
    importer = next(i for i in importers if i.can_handle(url))
    try:
        song = await importer.import_song(url)
    except (FetchError, ImportFailed, UnsafeUrlError, httpx.HTTPError, OSError) as exc:
        print(f"FAIL  {url}\n      {type(exc).__name__}: {exc}")
        return False
    lines = song.content.split("\n")
    chords = sum(is_chord_line(line) for line in lines)
    print(
        f"OK    {url}\n      {song.artist} - {song.title}: {len(lines)} lines, {chords} of chords"
    )
    return True


async def main(urls: list[str]) -> int:
    results = [await check(url) for url in urls]
    return 0 if results and all(results) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
