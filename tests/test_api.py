import httpx

from app.main import app


async def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_health() -> None:
    async with await _client() as client:
        response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_transpose_endpoint() -> None:
    async with await _client() as client:
        response = await client.post("/api/transpose", json={"text": "Am   F\nla la", "steps": 2})
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "Bm   G\nla la"
    assert body["chord_lines"] == [0]
    assert [(c["line"], c["start"], c["end"]) for c in body["chords"]] == [(0, 0, 2), (0, 5, 6)]


async def test_transpose_rejects_out_of_range_steps() -> None:
    async with await _client() as client:
        response = await client.post("/api/transpose", json={"text": "Am", "steps": 40})
    assert response.status_code == 422


async def test_transpose_marks_chord_lines_not_lyrics() -> None:
    text = "[Verse]\nAm I the only one\nAm   F\nla la\n\nC  G"
    async with await _client() as client:
        response = await client.post("/api/transpose", json={"text": text, "steps": 0})
    assert response.json()["chord_lines"] == [2, 5]


async def test_ui_is_served_with_strict_headers() -> None:
    async with await _client() as client:
        response = await client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    csp = response.headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_api_routes_are_not_shadowed_by_static_mount() -> None:
    async with await _client() as client:
        assert (await client.get("/health")).json() == {"status": "ok"}
        assert (await client.get("/api/songs")).status_code == 401
        assert (await client.get("/no-such-file.js")).status_code == 404


async def test_ui_modules_are_served_as_javascript() -> None:
    # <script type="module"> is refused by browsers unless the MIME type is a JS one.
    async with await _client() as client:
        response = await client.get("/js/main.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]


async def test_transpose_spelling_option() -> None:
    async with await _client() as client:
        body = {"text": "Am  G  C  F", "steps": 3}
        default = await client.post("/api/transpose", json=body)
        flats = await client.post("/api/transpose", json={**body, "spelling": "flats"})
        bad = await client.post("/api/transpose", json={**body, "spelling": "bogus"})
    assert default.json()["text"] == "Cm  A# D# G#"
    assert flats.json()["text"] == "Cm  Bb Eb Ab"
    assert bad.status_code == 422


async def test_transpose_returns_chords_at_their_positions_with_one_shape_each() -> None:
    text = "[Verse]\nAm I the only one\n  C    G/B  x2  |  C\nla"
    async with await _client() as client:
        response = await client.post("/api/transpose", json={"text": text, "steps": 0})
    body = response.json()
    lines = text.split("\n")
    # only chords of chord lines; markers (x2, |) and lyrics are not tokens
    assert [lines[c["line"]][c["start"] : c["end"]] for c in body["chords"]] == ["C", "G/B", "C"]
    assert [c["name"] for c in body["chords"]] == ["C", "G/B", "C"]
    # one shape per distinct chord, with a fingering and the notes it sounds
    assert set(body["shapes"]) == {"C", "G/B"}
    c_shape = body["shapes"]["C"]
    assert c_shape["frets"] == [None, 3, 2, 0, 1, 0]
    assert c_shape["notes"] == [48, 52, 55, 60, 64]
    assert c_shape["barre"] is None
    assert body["shapes"]["G/B"]["notes"][0] == 47  # B2, the slash bass


async def test_transposed_chords_get_shapes_for_the_new_names() -> None:
    async with await _client() as client:
        response = await client.post("/api/transpose", json={"text": "F#m  C#\nla", "steps": 0})
        shapes = response.json()["shapes"]
    assert shapes["F#m"]["barre"] == {"fret": 2, "first_string": 0, "last_string": 5}
    assert shapes["F#m"]["frets"] == [2, 4, 4, 2, 2, 2]
