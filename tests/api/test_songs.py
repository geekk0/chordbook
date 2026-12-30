import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import settings

SONG = {"title": "Wonderwall", "artist": "Oasis", "content": "Em7   G\nToday is gonna be"}


async def test_create_and_get(client: httpx.AsyncClient) -> None:
    created = await client.post(
        "/api/songs", json={**SONG, "source_urls": ["https://tabs.example.com/w"]}
    )
    assert created.status_code == 201
    body = created.json()
    assert body["title"] == "Wonderwall"
    assert body["capo"] == 0
    assert [s["url"] for s in body["sources"]] == ["https://tabs.example.com/w"]

    fetched = await client.get(f"/api/songs/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == body


async def test_list_has_no_content_and_is_sorted(client: httpx.AsyncClient) -> None:
    await client.post("/api/songs", json={**SONG, "title": "B", "artist": "Z"})
    await client.post("/api/songs", json={**SONG, "title": "A", "artist": "Z"})
    await client.post("/api/songs", json={**SONG, "title": "C", "artist": "Y"})
    response = await client.get("/api/songs")
    assert response.status_code == 200
    rows = response.json()
    assert [r["title"] for r in rows] == ["C", "A", "B"]
    assert all("content" not in r for r in rows)


async def test_list_pagination(client: httpx.AsyncClient) -> None:
    for i in range(3):
        await client.post("/api/songs", json={**SONG, "title": f"S{i}"})
    response = await client.get("/api/songs", params={"limit": 1, "offset": 1})
    assert [r["title"] for r in response.json()] == ["S1"]


async def test_patch_changes_only_sent_fields(client: httpx.AsyncClient) -> None:
    song_id = (await client.post("/api/songs", json=SONG)).json()["id"]
    response = await client.patch(f"/api/songs/{song_id}", json={"capo": 2})
    assert response.status_code == 200
    body = response.json()
    assert body["capo"] == 2
    assert body["title"] == "Wonderwall"
    assert body["content"] == SONG["content"]


async def test_patch_rejects_null_for_required_field(client: httpx.AsyncClient) -> None:
    song_id = (await client.post("/api/songs", json=SONG)).json()["id"]
    response = await client.patch(f"/api/songs/{song_id}", json={"title": None})
    assert response.status_code == 422


async def test_delete_cascades_sources(client: httpx.AsyncClient) -> None:
    song_id = (
        await client.post("/api/songs", json={**SONG, "source_urls": ["https://example.com/x"]})
    ).json()["id"]
    assert (await client.delete(f"/api/songs/{song_id}")).status_code == 204
    assert (await client.get(f"/api/songs/{song_id}")).status_code == 404


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
async def test_missing_song_is_404(client: httpx.AsyncClient, method: str) -> None:
    response = await client.request(
        method, "/api/songs/999", json={} if method == "patch" else None
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {**SONG, "title": ""},
        {**SONG, "capo": 13},
        {**SONG, "source_urls": ["javascript:alert(1)"]},
        {**SONG, "content": "x" * 50_001},
    ],
)
async def test_create_validation(client: httpx.AsyncClient, payload: dict[str, object]) -> None:
    assert (await client.post("/api/songs", json=payload)).status_code == 422


async def test_requires_token(client: httpx.AsyncClient) -> None:
    for headers in ({"Authorization": "Bearer wrong"}, {"Authorization": ""}):
        response = await client.get("/api/songs", headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"


async def test_no_header_is_401(client: httpx.AsyncClient) -> None:
    client.headers.pop("Authorization")
    assert (await client.get("/api/songs")).status_code == 401


async def test_fails_closed_when_token_not_configured(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "api_token", "")
    assert (await client.get("/api/songs", headers={"Authorization": "Bearer "})).status_code == 401
    assert (await client.get("/api/songs")).status_code == 401


async def test_health_and_transpose_stay_public(client: httpx.AsyncClient) -> None:
    client.headers.pop("Authorization")
    assert (await client.get("/health")).status_code == 200
    assert (await client.post("/api/transpose", json={"text": "Am", "steps": 0})).status_code == 200


async def test_db_enforces_cascade_delete(client: httpx.AsyncClient, engine: AsyncEngine) -> None:
    """ON DELETE CASCADE must work in the database itself, not only through the ORM."""
    song_id = (
        await client.post("/api/songs", json={**SONG, "source_urls": ["https://example.com/x"]})
    ).json()["id"]
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM songs WHERE id = :id"), {"id": song_id})
        left = await conn.scalar(text("SELECT count(*) FROM sources"))
    assert left == 0
