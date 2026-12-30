from collections.abc import Awaitable, Callable
from dataclasses import dataclass

# Downloads a page and returns its HTML/text. Importers take one as a dependency so tests
# never touch the network.
FetchText = Callable[[str], Awaitable[str]]


class ImportFailed(RuntimeError):
    """The page was fetched but no song could be extracted from it."""


@dataclass(frozen=True)
class ImportedSong:
    title: str
    artist: str
    content: str
    source_url: str
    # What the site says the page is ("Chords", "Tabs", "Ukulele Chords"...); empty when unknown.
    tab_type: str = ""
