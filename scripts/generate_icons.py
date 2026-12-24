"""Render VerifySignature Trust Shield SVG to multi-size transparent PNGs and favicon.ico."""

from __future__ import annotations

import struct
from pathlib import Path

import pymupdf as fitz

STATIC_DIR = Path(__file__).resolve().parent.parent / "app" / "static"
IMAGES_DIR = STATIC_DIR / "images"
SVG_PATH = IMAGES_DIR / "favicon.svg"


def _render_svg_png(size: int) -> bytes:
    svg_doc = fitz.open(str(SVG_PATH))
    page = svg_doc[0]
    rect = page.rect
    scale_x = size / rect.width
    scale_y = size / rect.height
    pix = page.get_pixmap(matrix=fitz.Matrix(scale_x, scale_y), alpha=True)
    data = pix.tobytes("png")
    svg_doc.close()
    return data


def _pack_ico(entries: list[tuple[int, bytes]]) -> bytes:
    """Pack PNG-compressed frames into a standard multi-size .ico file."""
    count = len(entries)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + count * 16
    dir_entries: list[bytes] = []
    payloads: list[bytes] = []

    for sz, png_bytes in entries:
        dim = 0 if sz >= 256 else sz
        dir_entries.append(
            struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png_bytes), offset)
        )
        payloads.append(png_bytes)
        offset += len(png_bytes)

    return header + b"".join(dir_entries) + b"".join(payloads)


def main() -> None:
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    ico_frames = [(sz, _render_svg_png(sz)) for sz in (16, 32, 48)]
    (STATIC_DIR / "favicon.ico").write_bytes(_pack_ico(ico_frames))
    (IMAGES_DIR / "apple-touch-icon.png").write_bytes(_render_svg_png(180))
    (IMAGES_DIR / "icon-512.png").write_bytes(_render_svg_png(512))
    print("Generated VerifySignature Shield favicon.ico, apple-touch-icon.png, icon-512.png")


if __name__ == "__main__":
    main()
