from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.songs import SongSummary
from app.auth import require_token
from app.db import get_session
from app.models import Playlist, PlaylistItem, Song

router = APIRouter(
    prefix="/api/playlists", tags=["playlists"], dependencies=[Depends(require_token)]
)

Session = Annotated[AsyncSession, Depends(get_session)]


class PlaylistName(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class PlaylistSummary(BaseModel):
    id: int
    name: str
    song_count: int
    # Only when the list was asked about a song (?song_id=): is that song in this playlist?
    contains_song: bool | None = None


class PlaylistOut(BaseModel):
    id: int
    name: str
    songs: list[SongSummary]  # in playlist order


class SongIds(BaseModel):
    song_ids: list[int] = Field(max_length=500)


class AddSong(BaseModel):
    song_id: int


def _out(playlist: Playlist) -> PlaylistOut:
    songs = [SongSummary.model_validate(item.song) for item in playlist.items]
    return PlaylistOut(id=playlist.id, name=playlist.name, songs=songs)


async def _get_playlist(session: AsyncSession, playlist_id: int) -> Playlist:
    playlist = await session.get(Playlist, playlist_id)
    if playlist is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Playlist not found")
    return playlist


async def _reload(session: AsyncSession, playlist_id: int) -> Playlist:
    """The playlist as stored now, with its items and their songs loaded (no lazy loading, which
    an async session cannot do)."""
    result = await session.execute(
        select(Playlist).where(Playlist.id == playlist_id).execution_options(populate_existing=True)
    )
    return result.scalar_one()


async def _existing_song_ids(session: AsyncSession, song_ids: list[int]) -> set[int]:
    if not song_ids:
        return set()
    return set(await session.scalars(select(Song.id).where(Song.id.in_(song_ids))))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_playlist(body: PlaylistName, session: Session) -> PlaylistOut:
    playlist = Playlist(name=body.name)
    session.add(playlist)
    await session.commit()
    return _out(await _reload(session, playlist.id))


@router.get("")
async def list_playlists(session: Session, song_id: int | None = None) -> list[PlaylistSummary]:
    """All playlists with their song counts. With `song_id`, each also says whether it holds
    that song (for an "add to playlist" menu that marks the playlists a song is already in)."""
    count = func.count(PlaylistItem.id)
    contains = func.coalesce(func.bool_or(PlaylistItem.song_id == song_id), False)
    rows = await session.execute(
        select(Playlist.id, Playlist.name, count, contains)
        .join(PlaylistItem, isouter=True)
        .group_by(Playlist.id)
        .order_by(Playlist.name, Playlist.id)
    )
    return [
        PlaylistSummary(
            id=i, name=name, song_count=n, contains_song=has if song_id is not None else None
        )
        for i, name, n, has in rows
    ]


@router.get("/{playlist_id}")
async def get_playlist(playlist_id: int, session: Session) -> PlaylistOut:
    return _out(await _get_playlist(session, playlist_id))


@router.patch("/{playlist_id}")
async def rename_playlist(playlist_id: int, body: PlaylistName, session: Session) -> PlaylistOut:
    playlist = await _get_playlist(session, playlist_id)
    playlist.name = body.name
    await session.commit()
    return _out(await _reload(session, playlist_id))


@router.delete("/{playlist_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_playlist(playlist_id: int, session: Session) -> Response:
    await session.delete(await _get_playlist(session, playlist_id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{playlist_id}/songs")
async def set_playlist_songs(playlist_id: int, body: SongIds, session: Session) -> PlaylistOut:
    """Replace the songs of a playlist and their order in one step (add, remove and reorder)."""
    playlist = await _get_playlist(session, playlist_id)
    wanted = body.song_ids
    if len(set(wanted)) != len(wanted):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A song can be listed once")
    missing = sorted(set(wanted) - await _existing_song_ids(session, wanted))
    if missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Songs not found: {missing}")

    # Update the rows that stay instead of recreating them, so the unique (playlist, song) pair is
    # never inserted twice while its old row is still there.
    by_song = {item.song_id: item for item in playlist.items}
    for item in list(playlist.items):  # a copy: items are removed while looping
        if item.song_id not in wanted:
            playlist.items.remove(item)
    for position, song_id in enumerate(wanted):
        item = by_song.get(song_id)
        if item is None:
            playlist.items.append(PlaylistItem(song_id=song_id, position=position))
        else:
            item.position = position
    await session.commit()
    return _out(await _reload(session, playlist_id))


@router.post("/{playlist_id}/songs", status_code=status.HTTP_201_CREATED)
async def add_song(playlist_id: int, body: AddSong, session: Session) -> PlaylistOut:
    """Append a song to the end of a playlist."""
    playlist = await _get_playlist(session, playlist_id)
    if not await _existing_song_ids(session, [body.song_id]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Song not found")
    if any(item.song_id == body.song_id for item in playlist.items):
        raise HTTPException(status.HTTP_409_CONFLICT, "The song is already in the playlist")
    position = max((item.position for item in playlist.items), default=-1) + 1
    playlist.items.append(PlaylistItem(song_id=body.song_id, position=position))
    await session.commit()
    return _out(await _reload(session, playlist_id))
