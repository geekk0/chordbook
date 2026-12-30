import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def make_songs(client: httpx.AsyncClient, *titles: str) -> list[int]:
    ids: list[int] = []
    for title in titles:
        response = await client.post("/api/songs", json={"title": title, "content": "Am  F"})
        ids.append(response.json()["id"])
    return ids


async def make_playlist(client: httpx.AsyncClient, name: str = "Friday") -> int:
    response = await client.post("/api/playlists", json={"name": name})
    assert response.status_code == 201
    return response.json()["id"]


def titles(playlist: dict[str, object]) -> list[str]:
    songs = playlist["songs"]
    assert isinstance(songs, list)
    return [song["title"] for song in songs]


async def test_create_and_get_an_empty_playlist(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/playlists", json={"name": "  Friday gig  "})
    assert response.status_code == 201
    created = response.json()
    assert created["name"] == "Friday gig"
    assert created["songs"] == []
    assert (await client.get(f"/api/playlists/{created['id']}")).json() == created


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
async def test_name_is_validated(client: httpx.AsyncClient, name: str) -> None:
    assert (await client.post("/api/playlists", json={"name": name})).status_code == 422


async def test_list_has_song_counts_sorted_by_name(client: httpx.AsyncClient) -> None:
    a, b, c = await make_songs(client, "A", "B", "C")
    zeta = await make_playlist(client, "Zeta")
    alpha = await make_playlist(client, "Alpha")
    await client.put(f"/api/playlists/{alpha}/songs", json={"song_ids": [a, b, c]})
    await client.put(f"/api/playlists/{zeta}/songs", json={"song_ids": [c]})
    rows = (await client.get("/api/playlists")).json()
    assert [(r["name"], r["song_count"]) for r in rows] == [("Alpha", 3), ("Zeta", 1)]


async def holders(client: httpx.AsyncClient, song_id: int) -> dict[str, bool | None]:
    rows = (await client.get("/api/playlists", params={"song_id": song_id})).json()
    return {row["name"]: row["contains_song"] for row in rows}


async def test_list_can_say_which_playlists_hold_a_song(client: httpx.AsyncClient) -> None:
    a, b = await make_songs(client, "A", "B")
    one = await make_playlist(client, "One")
    two = await make_playlist(client, "Two")
    await make_playlist(client, "Three")  # empty: listed, and never holds a song
    await client.put(f"/api/playlists/{one}/songs", json={"song_ids": [a, b]})
    await client.put(f"/api/playlists/{two}/songs", json={"song_ids": [b]})

    plain = (await client.get("/api/playlists")).json()
    assert all(row["contains_song"] is None for row in plain)
    assert await holders(client, a) == {"One": True, "Three": False, "Two": False}
    assert await holders(client, b) == {"One": True, "Three": False, "Two": True}
    assert set((await holders(client, 9999)).values()) == {False}


async def test_put_sets_the_songs_in_the_given_order(client: httpx.AsyncClient) -> None:
    a, b, c = await make_songs(client, "A", "B", "C")
    playlist = await make_playlist(client)
    response = await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": [c, a, b]})
    assert response.status_code == 200
    assert titles(response.json()) == ["C", "A", "B"]
    assert titles((await client.get(f"/api/playlists/{playlist}")).json()) == ["C", "A", "B"]


async def test_put_reorders_removes_and_adds_in_one_step(client: httpx.AsyncClient) -> None:
    a, b, c, d = await make_songs(client, "A", "B", "C", "D")
    playlist = await make_playlist(client)
    await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": [a, b, c]})
    # reverse, drop B, add D: the rows that stay must not collide with themselves
    response = await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": [d, c, a]})
    assert response.status_code == 200
    assert titles(response.json()) == ["D", "C", "A"]
    await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": []})
    assert (await client.get(f"/api/playlists/{playlist}")).json()["songs"] == []


async def test_put_reverses_a_long_playlist(client: httpx.AsyncClient) -> None:
    ids = await make_songs(client, *[f"S{i}" for i in range(12)])
    playlist = await make_playlist(client)
    await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": ids})
    response = await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": ids[::-1]})
    assert titles(response.json()) == [f"S{i}" for i in reversed(range(12))]


async def test_put_rejects_duplicates_and_unknown_songs_and_changes_nothing(
    client: httpx.AsyncClient,
) -> None:
    a, b = await make_songs(client, "A", "B")
    playlist = await make_playlist(client)
    await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": [a, b]})
    duplicate = await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": [a, a]})
    unknown = await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": [b, 9999]})
    assert duplicate.status_code == 422
    assert unknown.status_code == 404
    assert "9999" in unknown.json()["detail"]
    assert titles((await client.get(f"/api/playlists/{playlist}")).json()) == ["A", "B"]


async def test_post_appends_to_the_end(client: httpx.AsyncClient) -> None:
    a, b, c = await make_songs(client, "A", "B", "C")
    playlist = await make_playlist(client)
    for song in (b, c, a):
        response = await client.post(f"/api/playlists/{playlist}/songs", json={"song_id": song})
        assert response.status_code == 201
    assert titles(response.json()) == ["B", "C", "A"]


async def test_post_rejects_a_duplicate_and_an_unknown_song(client: httpx.AsyncClient) -> None:
    (a,) = await make_songs(client, "A")
    playlist = await make_playlist(client)
    await client.post(f"/api/playlists/{playlist}/songs", json={"song_id": a})
    again = await client.post(f"/api/playlists/{playlist}/songs", json={"song_id": a})
    unknown = await client.post(f"/api/playlists/{playlist}/songs", json={"song_id": 4242})
    assert again.status_code == 409
    assert unknown.status_code == 404


async def test_rename(client: httpx.AsyncClient) -> None:
    playlist = await make_playlist(client, "Old")
    response = await client.patch(f"/api/playlists/{playlist}", json={"name": "New"})
    assert response.status_code == 200
    assert response.json()["name"] == "New"


async def test_the_same_song_can_be_in_several_playlists(client: httpx.AsyncClient) -> None:
    (a,) = await make_songs(client, "A")
    one, two = await make_playlist(client, "One"), await make_playlist(client, "Two")
    for playlist in (one, two):
        await client.post(f"/api/playlists/{playlist}/songs", json={"song_id": a})
    counts = {r["name"]: r["song_count"] for r in (await client.get("/api/playlists")).json()}
    assert counts == {"One": 1, "Two": 1}


async def test_deleting_a_playlist_keeps_its_songs(client: httpx.AsyncClient) -> None:
    (a,) = await make_songs(client, "A")
    playlist = await make_playlist(client)
    await client.post(f"/api/playlists/{playlist}/songs", json={"song_id": a})
    assert (await client.delete(f"/api/playlists/{playlist}")).status_code == 204
    assert (await client.get(f"/api/playlists/{playlist}")).status_code == 404
    assert (await client.get(f"/api/songs/{a}")).status_code == 200


async def test_deleting_a_song_removes_it_from_playlists(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    a, b, c = await make_songs(client, "A", "B", "C")
    playlist = await make_playlist(client)
    await client.put(f"/api/playlists/{playlist}/songs", json={"song_ids": [a, b, c]})
    assert (await client.delete(f"/api/songs/{b}")).status_code == 204
    assert titles((await client.get(f"/api/playlists/{playlist}")).json()) == ["A", "C"]
    # appending after a gap in the positions still lands at the end
    (d,) = await make_songs(client, "D")
    response = await client.post(f"/api/playlists/{playlist}/songs", json={"song_id": d})
    assert titles(response.json()) == ["A", "C", "D"]
    async with engine.begin() as conn:
        left = await conn.scalar(text("SELECT count(*) FROM playlist_items"))
    assert left == 3


async def test_database_enforces_one_entry_per_song(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    (a,) = await make_songs(client, "A")
    playlist = await make_playlist(client)
    await client.post(f"/api/playlists/{playlist}/songs", json={"song_id": a})
    insert = text("INSERT INTO playlist_items (playlist_id, song_id, position) VALUES (:p, :s, 5)")
    with pytest.raises(Exception, match="uq_playlist_items_playlist_id_song_id"):
        async with engine.begin() as conn:
            await conn.execute(insert, {"p": playlist, "s": a})


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/playlists/999"),
        ("patch", "/api/playlists/999"),
        ("delete", "/api/playlists/999"),
    ],
)
async def test_missing_playlist_is_404(client: httpx.AsyncClient, method: str, path: str) -> None:
    response = await client.request(method, path, json={"name": "x"} if method == "patch" else None)
    assert response.status_code == 404


async def test_requires_token(client: httpx.AsyncClient) -> None:
    client.headers.pop("Authorization")
    assert (await client.get("/api/playlists")).status_code == 401
    assert (await client.post("/api/playlists", json={"name": "x"})).status_code == 401
