from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, HttpUrl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_token
from app.db import get_session
from app.models import Song, Source

router = APIRouter(prefix="/api/songs", tags=["songs"], dependencies=[Depends(require_token)])

Session = Annotated[AsyncSession, Depends(get_session)]


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str


class SongCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    artist: str = Field(default="", max_length=200)
    content: str = Field(max_length=50_000)
    capo: int = Field(default=0, ge=0, le=12)
    source_urls: list[HttpUrl] = Field(default_factory=list[HttpUrl], max_length=5)


class SongUpdate(BaseModel):
    """PATCH body: only the fields that are sent change."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    artist: str | None = Field(default=None, max_length=200)
    content: str | None = Field(default=None, max_length=50_000)
    capo: int | None = Field(default=None, ge=0, le=12)


class SongSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    artist: str
    capo: int


class SongOut(SongSummary):
    content: str
    sources: list[SourceOut]


async def _get_song(session: AsyncSession, song_id: int) -> Song:
    song = await session.get(Song, song_id)
    if song is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Song not found")
    return song


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_song(body: SongCreate, session: Session) -> SongOut:
    song = Song(
        title=body.title,
        artist=body.artist,
        content=body.content,
        capo=body.capo,
        sources=[Source(url=str(url)) for url in body.source_urls],
    )
    session.add(song)
    await session.commit()
    return SongOut.model_validate(song)


@router.get("")
async def list_songs(
    session: Session,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[SongSummary]:
    # No content in the list: the client keeps the whole list for fuzzy search.
    result = await session.scalars(
        select(Song).order_by(Song.artist, Song.title, Song.id).limit(limit).offset(offset)
    )
    return [SongSummary.model_validate(song) for song in result]


@router.get("/{song_id}")
async def get_song(song_id: int, session: Session) -> SongOut:
    return SongOut.model_validate(await _get_song(session, song_id))


@router.patch("/{song_id}")
async def update_song(song_id: int, body: SongUpdate, session: Session) -> SongOut:
    song = await _get_song(session, song_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field} cannot be null")
        setattr(song, field, value)
    await session.commit()
    await session.refresh(song)
    return SongOut.model_validate(song)


@router.delete("/{song_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_song(song_id: int, session: Session) -> Response:
    await session.delete(await _get_song(session, song_id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
