import json
import re
import struct

import httpx
import pytest

from app.main import STATIC_DIR, app

PRECACHE_RE = re.compile(r"const PRECACHE = \[(.*?)\];", re.DOTALL)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _precache_list() -> list[str]:
    match = PRECACHE_RE.search((STATIC_DIR / "sw.js").read_text(encoding="utf-8"))
    assert match is not None
    return re.findall(r"'([^']+)'", match.group(1))


def test_precache_list_matches_the_files_we_ship() -> None:
    """A file missing from the list breaks offline start; a stale entry breaks the install."""
    shipped = {
        "/" + path.relative_to(STATIC_DIR).as_posix()
        for path in STATIC_DIR.rglob("*")
        if path.is_file()
        and path.name not in {"sw.js", "index.html"}
        and "samples" not in path.relative_to(STATIC_DIR).parts  # fetched on demand, own cache
    }
    listed = set(_precache_list()) - {"/"}
    assert listed == shipped


def test_precache_list_is_sorted_and_has_no_duplicates() -> None:
    entries = _precache_list()
    assert len(entries) == len(set(entries))
    assert entries[0] == "/"
    assert entries[1:] == sorted(entries[1:])


async def test_manifest_is_valid_and_its_icons_exist() -> None:
    async with _client() as client:
        response = await client.get("/manifest.webmanifest")
        manifest = response.json()
        assert response.status_code == 200
        assert manifest["display"] == "standalone"
        assert manifest["start_url"] == "/"
        purposes = {icon.get("purpose", "any") for icon in manifest["icons"]}
        assert {"any", "maskable"} <= purposes
        for icon in manifest["icons"]:
            image = await client.get(icon["src"])
            assert image.status_code == 200
            assert image.headers["content-type"] == "image/png"


@pytest.mark.parametrize(
    ("name", "size"),
    [
        ("icon-192.png", 192),
        ("icon-512.png", 512),
        ("icon-maskable-512.png", 512),
        ("apple-touch-icon.png", 180),
    ],
)
def test_icons_are_pngs_of_the_declared_size(name: str, size: int) -> None:
    data = (STATIC_DIR / "icons" / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (size, size)


def test_manifest_icon_sizes_match_the_files() -> None:
    manifest = json.loads((STATIC_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))
    for icon in manifest["icons"]:
        data = (STATIC_DIR / icon["src"].lstrip("/")).read_bytes()
        width, height = struct.unpack(">II", data[16:24])
        assert icon["sizes"] == f"{width}x{height}"


async def test_service_worker_is_served_from_the_root_as_javascript() -> None:
    async with _client() as client:
        response = await client.get("/sw.js")
    assert response.status_code == 200
    assert "javascript" in response.headers["content-type"]
    # the worker's scope is its directory: it must live at "/" to control the whole app
    assert response.headers["cache-control"] == "no-cache"


async def test_static_files_are_revalidated_but_api_responses_are_untouched() -> None:
    async with _client() as client:
        assert (await client.get("/")).headers["cache-control"] == "no-cache"
        assert "cache-control" not in (await client.get("/api/songs")).headers


SAMPLES = STATIC_DIR / "samples" / "steel"


def test_guitar_samples_match_their_manifest_and_are_mp3() -> None:
    manifest = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    notes = {int(midi): name for midi, name in manifest["notes"].items()}
    # every note the fingering search can produce on six standard strings is covered
    assert min(notes) <= 40 and max(notes) >= 79
    assert sorted(notes) == list(range(min(notes), max(notes) + 1))
    for name in notes.values():
        data = (SAMPLES / name).read_bytes()
        assert data[:2] in {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"} or data[:3] == b"ID3", name
        assert 5_000 < len(data) < 100_000, name


def test_samples_carry_their_license() -> None:
    text = (SAMPLES / "LICENSE.txt").read_text(encoding="utf-8")
    assert "CC BY 3.0" in text
    assert "FluidR3_GM" in text


async def test_samples_are_served_as_audio() -> None:
    async with _client() as client:
        mp3 = await client.get("/samples/steel/40.mp3")
        manifest = await client.get("/samples/steel/manifest.json")
    assert mp3.status_code == 200
    assert mp3.headers["content-type"] == "audio/mpeg"
    assert manifest.status_code == 200
