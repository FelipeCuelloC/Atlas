"""Draw the Atlas mark into a multi-size .ico using only the standard library.

Same geometry as the favicon in frontend/index.html: a dark hexagon with a mint outline and
an arrow-shaped A. Run from the repository root: python packaging/make_icon.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

BACKGROUND = (6, 8, 7)
MINT = (90, 220, 178)
HEXAGON = [(32, 4), (57, 18), (57, 46), (32, 60), (7, 46), (7, 18)]
ARROW = [(32, 13), (43, 47), (32, 40), (21, 47)]
SIZES = (16, 24, 32, 48, 64, 128, 256)
SUPERSAMPLE = 4


def _inside(polygon: list[tuple[float, float]], x: float, y: float) -> bool:
    inside = False
    previous = polygon[-1]
    for current in polygon:
        (x1, y1), (x2, y2) = previous, current
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
        previous = current
    return inside


def _distance(polygon: list[tuple[float, float]], x: float, y: float) -> float:
    best = float("inf")
    previous = polygon[-1]
    for current in polygon:
        (x1, y1), (x2, y2) = previous, current
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
        best = min(best, ((x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2) ** 0.5)
        previous = current
    return best


def _sample(x: float, y: float) -> tuple[int, int, int, int]:
    if _distance(ARROW, x, y) <= 1.5 or (_distance(HEXAGON, x, y) <= 2.0):
        return (*MINT, 255)
    if _inside(HEXAGON, x, y):
        return (*BACKGROUND, 255)
    return (0, 0, 0, 0)


def render(size: int) -> bytes:
    """Return RGBA rows for one icon size, antialiased by supersampling."""
    rows = bytearray()
    step = 64.0 / (size * SUPERSAMPLE)
    count = SUPERSAMPLE * SUPERSAMPLE
    for py in range(size):
        rows.append(0)  # PNG filter type: none
        for px in range(size):
            red = green = blue = alpha = 0
            for sy in range(SUPERSAMPLE):
                for sx in range(SUPERSAMPLE):
                    r, g, b, a = _sample(
                        (px * SUPERSAMPLE + sx + 0.5) * step,
                        (py * SUPERSAMPLE + sy + 0.5) * step,
                    )
                    red += r * a
                    green += g * a
                    blue += b * a
                    alpha += a
            if alpha:
                rows.extend((red // alpha, green // alpha, blue // alpha, alpha // count))
            else:
                rows.extend((0, 0, 0, 0))
    return bytes(rows)


def _chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def png(size: int) -> bytes:
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(render(size), 9))
        + _chunk(b"IEND", b"")
    )


def build_icon(path: Path) -> None:
    images = [png(size) for size in SIZES]
    offset = 6 + 16 * len(images)
    directory = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    for size, image in zip(SIZES, images, strict=True):
        dimension = 0 if size == 256 else size
        directory += struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    path.write_bytes(bytes(directory) + b"".join(images))


if __name__ == "__main__":
    target = Path(__file__).with_name("atlas.ico")
    build_icon(target)
    print(f"wrote {target} ({target.stat().st_size} bytes)")
