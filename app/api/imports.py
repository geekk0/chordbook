from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_token
from app.db import get_session
from app.importers.base import FetchText, ImportFailed
from app.importers.batch import LinkKind, classify_url, normalize_url, parse_bookmarks
from app.importers.browser_fetch import fetch_text_as_browser
from app.importers.generic import GenericImporter
from app.importers.search import search_song
from app.importers.sites import SiteImporter
from app.importers.ssrf import FetchError, UnsafeUrlError, fetch_public_text
from app.importers.text import normalize_sheet_text
from app.importers.ultimate_guitar import UltimateGuitarImporter
from app.models import Source

router = APIRouter(prefix="/api/import", tags=["import"], dependencies=[Depends(require_token)])


class ImportRequest(BaseModel):
    url: HttpUrl


class ImportPreview(BaseModel):
    """Not saved: the client shows it for manual editing, then POSTs /api/songs."""

    title: str
    artist: str
    content: str
    source_url: str
    # "Chords" for a normal chord sheet; anything else ("Tabs"...) is worth a second look.
    tab_type: str = ""


class TextImportRequest(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)
    title: str = Field(default="", max_length=200)
    artist: str = Field(default="", max_length=200)


def get_fetcher() -> FetchText:
    """Fetcher for sites behind bot protection (Ultimate Guitar)."""
    return fetch_text_as_browser


def get_plain_fetcher() -> FetchText:
    """Fetcher for everything else: plain httpx, no browser impersonation."""
    return fetch_public_text


def _fetch_error_status(exc: FetchError) -> int:
    """What the client should hear when a page could not be fetched. A site that refuses us
    (403/429/503, usually bot protection) is told apart from a page that is gone (404/410), because
    a batch must stop at the first and may simply go on after the second."""
    if exc.status in {403, 429, 503}:
        return status.HTTP_429_TOO_MANY_REQUESTS
    if exc.status in {404, 410}:
        return status.HTTP_404_NOT_FOUND
    return status.HTTP_502_BAD_GATEWAY


@router.post("")
async def import_by_link(
    body: ImportRequest,
    browser_fetch: Annotated[FetchText, Depends(get_fetcher)],
    plain_fetch: Annotated[FetchText, Depends(get_plain_fetcher)],
) -> ImportPreview:
    url = str(body.url)
    ug = UltimateGuitarImporter(browser_fetch)
    known = SiteImporter(plain_fetch)
    importer = next((i for i in (ug, known) if i.can_handle(url)), GenericImporter(plain_fetch))
    try:
        song = await importer.import_song(url)
    except UnsafeUrlError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except FetchError as exc:
        raise HTTPException(_fetch_error_status(exc), str(exc)) from exc
    except ImportFailed as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return ImportPreview(
        title=song.title,
        artist=song.artist,
        content=song.content,
        source_url=song.source_url,
        tab_type=song.tab_type,
    )


class SearchRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    artist: str = Field(default="", max_length=200)
    # Ask every site even if Ultimate Guitar has the song.
    everywhere: bool = False


class SearchItem(BaseModel):
    title: str
    artist: str
    url: str
    site: str
    votes: int
    rating: float


class SearchResponse(BaseModel):
    songs: list[SearchItem]
    failed: list[str]
    complete: bool


@router.post("/search")
async def search_sites(
    body: SearchRequest,
    browser_fetch: Annotated[FetchText, Depends(get_fetcher)],
    plain_fetch: Annotated[FetchText, Depends(get_plain_fetcher)],
) -> SearchResponse:
    """Find a song on the web by title and, optionally, artist. The chosen one is then imported
    by its link like any other. POST, because a search must not be answered from a cache."""
    title, artist = body.title.strip(), body.artist.strip()
    if not title:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "title is empty")
    found = await search_song(
        title,
        artist,
        browser_fetch=browser_fetch,
        plain_fetch=plain_fetch,
        everywhere=body.everywhere,
    )
    return SearchResponse(
        songs=[SearchItem(**vars(song)) for song in found.songs],
        failed=found.failed,
        complete=found.complete,
    )


@router.post("/text")
async def import_pasted_text(body: TextImportRequest) -> ImportPreview:
    """Fallback when a site cannot be imported: paste the sheet, get the same preview."""
    return ImportPreview(
        title=body.title.strip() or "Untitled",
        artist=body.artist.strip(),
        content=normalize_sheet_text(body.text),
        source_url="",
    )


MAX_PLAN_URLS = 500
MAX_BOOKMARKS_BYTES = 3_000_000


class PlanRequest(BaseModel):
    urls: list[str] = Field(max_length=MAX_PLAN_URLS)


class BookmarksRequest(BaseModel):
    html: str = Field(max_length=MAX_BOOKMARKS_BYTES)


class PlannedLink(BaseModel):
    url: str
    title: str = ""
    kind: LinkKind
    # The song this link was already imported as, if any: it is not fetched again.
    known_song_id: int | None = None


class Plan(BaseModel):
    items: list[PlannedLink]


Session = Annotated[AsyncSession, Depends(get_session)]


async def _plan(session: AsyncSession, links: list[tuple[str, str]]) -> Plan:
    """Classify links (url, title) and mark those already saved as the source of a song."""
    cleaned: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw, title in links:
        url = normalize_url(raw)
        if url is not None and url not in seen:
            seen.add(url)
            cleaned.append((url, title))
    known: dict[str, int] = {}
    if cleaned:
        rows = await session.execute(
            select(Source.url, Source.song_id).where(Source.url.in_([url for url, _ in cleaned]))
        )
        known = {url: song_id for url, song_id in rows}
    return Plan(
        items=[
            PlannedLink(url=url, title=title, kind=classify_url(url), known_song_id=known.get(url))
            for url, title in cleaned
        ]
    )


@router.post("/plan")
async def plan_links(body: PlanRequest, session: Session) -> Plan:
    """Before a batch: which of these links can be imported, and which are already in the library.
    Nothing is fetched."""
    return await _plan(session, [(url, "") for url in body.urls])


@router.post("/bookmarks")
async def plan_bookmarks(body: BookmarksRequest, session: Session) -> Plan:
    """The links of a bookmarks file exported from a browser, classified like /plan."""
    return await _plan(session, [(link.url, link.title) for link in parse_bookmarks(body.html)])
