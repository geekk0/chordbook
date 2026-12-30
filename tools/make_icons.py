"""Generates the PWA icons (a guitar pick on the app's dark background) with the stdlib only.

Run from the repo root: `python tools/make_icons.py`. The PNGs are committed; rerun this only
when the design changes.
"""

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "icons"
BG = (15, 17, 21)
FG = (94, 234, 212)
RADIUS = 0.07  # corner rounding, in icon-size units


def _segment_distance(
    px: float, py: float, a: tuple[float, float], b: tuple[float, float]
) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _inside(px: float, py: float, tri: list[tuple[float, float]]) -> bool:
    signs = []
    for i in range(3):
        (ax, ay), (bx, by) = tri[i], tri[(i + 1) % 3]
        signs.append((bx - ax) * (py - ay) - (by - ay) * (px - ax) >= 0)
    return all(signs) or not any(signs)


def _coverage(px: float, py: float, tri: list[tuple[float, float]], pixel: float) -> float:
    """Anti-aliased coverage of a rounded triangle (inner triangle grown by RADIUS)."""
    dist = min(_segment_distance(px, py, tri[i], tri[(i + 1) % 3]) for i in range(3))
    sdf = (-dist if _inside(px, py, tri) else dist) - RADIUS
    return max(0.0, min(1.0, 0.5 - sdf / pixel))


def render(size: int, scale: float) -> bytes:
    """`scale` < 1 shrinks the pick towards the centre (maskable icons need a safe zone)."""
    cx, cy = 0.5, 0.5
    base = [(0.27, 0.30), (0.73, 0.30), (0.5, 0.70)]
    tri = [(cx + (x - cx) * scale, cy + (y - cy) * scale) for x, y in base]
    pixel = 1.0 / size
    rows = bytearray()
    for j in range(size):
        rows.append(0)  # PNG filter type: none
        for i in range(size):
            a = _coverage((i + 0.5) * pixel, (j + 0.5) * pixel, tri, pixel)
            rows.extend(round(bg + (fg - bg) * a) for bg, fg in zip(BG, FG, strict=True))
    return bytes(rows)


def write_png(path: Path, size: int, scale: float = 1.0) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)  # 8-bit RGB
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
    png += chunk(b"IDAT", zlib.compress(render(size, scale), 9)) + chunk(b"IEND", b"")
    path.write_bytes(png)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    write_png(OUT / "icon-192.png", 192)
    write_png(OUT / "icon-512.png", 512)
    write_png(OUT / "icon-maskable-512.png", 512, scale=0.78)
    write_png(OUT / "apple-touch-icon.png", 180)
    print("icons written to", OUT)
