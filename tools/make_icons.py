#!/usr/bin/env python3
"""Regenerate the logo PNG, extension icons and Windows .ico.

Pure standard library, so the GitHub repo only needs text files and
the build can recreate every image. Run: python tools/make_icons.py
"""
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def png_bytes(size: int) -> bytes:
    rows = []
    radius = size * 0.2
    for y in range(size):
        row = bytearray()
        t = y / max(1, size - 1)
        base = (int(11 + 3 * t), int(42 + 82 * t), int(74 + 49 * t))
        for x in range(size):
            # Rounded corners
            cx = min(max(x, radius), size - radius)
            cy = min(max(y, radius), size - radius)
            if (x - cx) ** 2 + (y - cy) ** 2 > radius ** 2:
                row += b"\x00\x00\x00\x00"
                continue
            u, v = x / size, y / size
            colour = base
            # Gold nest arc near the bottom
            dist = ((u - 0.5) ** 2 + (v - 0.62) ** 2) ** 0.5
            if v > 0.68 and 0.27 < dist < 0.34:
                colour = (244, 185, 66)
            # White download arrow: shaft plus head
            in_shaft = 0.44 < u < 0.56 and 0.18 < v < 0.52
            in_head = 0.38 < v < 0.64 and abs(u - 0.5) < (0.64 - v) * 0.85
            if in_shaft or in_head:
                colour = (255, 255, 255)
            row += bytes((*colour, 255))
        rows.append(b"\x00" + bytes(row))
    raw = b"".join(rows)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico_bytes(png128: bytes) -> bytes:
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 128, 128, 0, 0, 1, 32,
                        len(png128), len(header) + 16)
    return header + entry + png128


def main() -> None:
    targets = {
        ROOT / "assets" / "logo.png": 512,
        ROOT / "browser-extension" / "icons" / "icon128.png": 128,
        ROOT / "browser-extension" / "icons" / "icon48.png": 48,
        ROOT / "browser-extension" / "icons" / "icon32.png": 32,
        ROOT / "browser-extension" / "icons" / "icon16.png": 16,
    }
    cache = {}
    for path, size in targets.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        cache.setdefault(size, png_bytes(size))
        path.write_bytes(cache[size])
        print("wrote", path.relative_to(ROOT))
    ico = ROOT / "assets" / "ntemfetch.ico"
    ico.write_bytes(ico_bytes(cache[128]))
    print("wrote", ico.relative_to(ROOT))


if __name__ == "__main__":
    main()
