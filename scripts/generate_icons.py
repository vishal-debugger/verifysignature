"""Render Option 1 Validated PDF Seal PNGs (16, 32, 48, 180, 512) and pack multi-size favicon.ico."""

from __future__ import annotations

import struct
from pathlib import Path

import pymupdf as fitz

STATIC_DIR = Path(__file__).resolve().parent.parent / "app" / "static"
IMAGES_DIR = STATIC_DIR / "images"

NAVY_DARK = (0.059, 0.090, 0.165)  # #0F172A
NAVY = (0.118, 0.227, 0.541)       # #1E3A8A
COBALT = (0.231, 0.510, 0.965)     # #3B82F6
WHITE = (1.0, 1.0, 1.0)
SIG_GREEN = (0.027, 0.682, 0.243)  # #07AE3E
SIG_STROKE = (0.04, 0.10, 0.05)
SIG_SHADOW = (0.04, 0.04, 0.04)


def _draw_option1_to_png(size: int) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=size, height=size)
    sh = page.new_shape()

    s = float(size)
    pad = s * 0.03
    sh.draw_rect(fitz.Rect(pad, pad, s - pad, s - pad), radius=0.22)
    sh.finish(fill=NAVY, color=NAVY_DARK, width=max(0.5, s * 0.02))

    px0, py0 = s * 0.22, s * 0.14
    px1, py1 = s * 0.78, s * 0.86
    fold = s * 0.16
    sh.draw_polyline([
        fitz.Point(px0, py0),
        fitz.Point(px1 - fold, py0),
        fitz.Point(px1, py0 + fold),
        fitz.Point(px1, py1),
        fitz.Point(px0, py1),
    ])
    sh.finish(fill=WHITE, color=WHITE, closePath=True)

    sh.draw_polyline([
        fitz.Point(px1 - fold, py0),
        fitz.Point(px1 - fold, py0 + fold),
        fitz.Point(px1, py0 + fold),
    ])
    sh.finish(fill=COBALT, color=COBALT, closePath=True)

    if size >= 32:
        sh.draw_line(fitz.Point(px0 + s * 0.08, py0 + s * 0.20), fitz.Point(px0 + s * 0.28, py0 + s * 0.20))
        sh.finish(color=(0.80, 0.84, 0.90), width=max(0.8, s * 0.04))
        sh.draw_line(fitz.Point(px0 + s * 0.08, py0 + s * 0.30), fitz.Point(px0 + s * 0.36, py0 + s * 0.30))
        sh.finish(color=(0.85, 0.88, 0.93), width=max(0.7, s * 0.032))

    norm_pts = [
        (0.00, 0.61),
        (0.11, 0.52),
        (0.38, 0.79),
        (0.87, 0.00),
        (1.00, 0.08),
        (0.39, 1.00),
    ]
    bx, by, csize = s * 0.28, s * 0.34, s * 0.46
    dx, dy = max(0.7, csize * 0.055), max(0.7, csize * 0.055)

    sh.draw_polyline([fitz.Point(bx + nx * csize + dx, by + ny * csize + dy) for nx, ny in norm_pts])
    sh.finish(color=SIG_SHADOW, fill=SIG_SHADOW, width=max(0.3, csize * 0.015), lineJoin=0, closePath=True)

    sh.draw_polyline([fitz.Point(bx + nx * csize, by + ny * csize) for nx, ny in norm_pts])
    sh.finish(color=SIG_STROKE, fill=SIG_GREEN, width=max(0.45, csize * 0.022), lineJoin=0, closePath=True)

    sh.commit()
    pix = page.get_pixmap(alpha=True)
    data = pix.tobytes("png")
    doc.close()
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
    ico_frames = [(sz, _draw_option1_to_png(sz)) for sz in (16, 32, 48)]
    (STATIC_DIR / "favicon.ico").write_bytes(_pack_ico(ico_frames))
    (IMAGES_DIR / "apple-touch-icon.png").write_bytes(_draw_option1_to_png(180))
    (IMAGES_DIR / "icon-512.png").write_bytes(_draw_option1_to_png(512))
    print("Generated favicon.ico, apple-touch-icon.png, icon-512.png")


if __name__ == "__main__":
    main()
