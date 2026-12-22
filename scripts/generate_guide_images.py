"""Generate crisp, high-DPI step-by-step guide screenshots matching VerifySignature's live UI."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymupdf as fitz

from app.stamper import _draw_adobe_checkmark, _draw_adobe_text_overlay

OUT_DIR = Path(__file__).resolve().parent.parent / "app" / "static" / "images"

BG = (0.973, 0.980, 0.988)        # #F8FAFC
WHITE = (1.0, 1.0, 1.0)
SOFT = (0.945, 0.961, 0.976)      # #F1F5F9
BORDER = (0.886, 0.910, 0.941)    # #E2E8F0
NAVY = (0.118, 0.227, 0.541)      # #1E3A8A
NAVY_SOFT = (0.937, 0.965, 1.0)   # #EFF6FF
EMERALD = (0.020, 0.588, 0.412)   # #059669
EMERALD_SOFT = (0.925, 0.992, 0.961)
AMBER = (0.851, 0.467, 0.024)     # #D97706
AMBER_BG = (1.0, 0.984, 0.922)
AMBER_BORDER = (0.992, 0.902, 0.541)
TEXT = (0.059, 0.090, 0.165)      # #0F172A
MUTED = (0.278, 0.333, 0.412)     # #475569


def _new_canvas(w: int = 540, h: int = 290):
    doc = fitz.open()
    page = doc.new_page(width=w, height=h)
    s = page.new_shape()
    s.draw_rect(fitz.Rect(0, 0, w, h))
    s.finish(fill=BG, color=BG)
    s.commit()

    # Clean focused UI card without repeating the full page header
    card = fitz.Rect(14, 14, w - 14, h - 14)
    cs = page.new_shape()
    cs.draw_rect(card)
    cs.finish(fill=WHITE, color=BORDER, width=1.1)
    cs.commit()
    return doc, page, card


def _save_png(doc: fitz.Document, name: str) -> None:
    pix = doc[0].get_pixmap(dpi=190)
    pix.save(str(OUT_DIR / name))
    doc.close()


def make_step1_upload() -> None:
    doc, page, card = _new_canvas()
    drop = fitz.Rect(card.x0 + 24, card.y0 + 22, card.x1 - 24, card.y1 - 22)
    s = page.new_shape()
    s.draw_rect(drop)
    s.finish(fill=BG, color=(0.75, 0.82, 0.91), width=1.4, dashes="[5 4]")

    badge = fitz.Rect(246, drop.y0 + 22, 294, drop.y0 + 70)
    s.draw_rect(badge)
    s.finish(fill=WHITE, color=BORDER, width=1.0)
    s.commit()
    page.insert_text((258, drop.y0 + 51), "PDF", fontsize=12, fontname="hebo", color=NAVY)

    page.insert_textbox(
        fitz.Rect(drop.x0 + 20, drop.y0 + 82, drop.x1 - 20, drop.y0 + 110),
        "Drop your signed PDF here",
        fontsize=14,
        fontname="hebo",
        color=TEXT,
        align=fitz.TEXT_ALIGN_CENTER,
    )
    page.insert_textbox(
        fitz.Rect(drop.x0 + 20, drop.y0 + 108, drop.x1 - 20, drop.y0 + 128),
        "e-Aadhaar, e-PAN, GST, DigiLocker & e-District certificates (up to 25 MB)",
        fontsize=9,
        fontname="helv",
        color=MUTED,
        align=fitz.TEXT_ALIGN_CENTER,
    )

    btn = fitz.Rect(202, drop.y0 + 140, 338, drop.y0 + 176)
    bs = page.new_shape()
    bs.draw_rect(btn)
    bs.finish(fill=NAVY, color=NAVY)
    bs.commit()
    page.insert_textbox(
        fitz.Rect(btn.x0, btn.y0 + 10, btn.x1, btn.y1),
        "Select PDF File",
        fontsize=10.5,
        fontname="hebo",
        color=WHITE,
        align=fitz.TEXT_ALIGN_CENTER,
    )
    _save_png(doc, "step-1-upload.png")


def make_step2_unlock() -> None:
    doc, page, card = _new_canvas()
    pill = fitz.Rect(card.x0 + 24, card.y0 + 20, card.x1 - 24, card.y0 + 54)
    s = page.new_shape()
    s.draw_rect(pill)
    s.finish(fill=NAVY_SOFT, color=NAVY, width=1.0)
    s.commit()
    page.insert_text((pill.x0 + 14, pill.y0 + 21), "eAadhaar_Sample.pdf  (1.2 MB)", fontsize=10, fontname="hebo", color=TEXT)
    page.insert_text((pill.x1 - 95, pill.y0 + 21), "Password Locked", fontsize=8.5, fontname="hebo", color=AMBER)

    box = fitz.Rect(card.x0 + 24, card.y0 + 70, card.x1 - 24, card.y1 - 24)
    bs = page.new_shape()
    bs.draw_rect(box)
    bs.finish(fill=AMBER_BG, color=AMBER_BORDER, width=1.1)
    bs.commit()

    page.insert_text((box.x0 + 18, box.y0 + 28), "Password Required to Unlock PDF", fontsize=12, fontname="hebo", color=AMBER)
    page.insert_textbox(
        fitz.Rect(box.x0 + 18, box.y0 + 38, box.x1 - 18, box.y0 + 76),
        "For e-Aadhaar, enter the first 4 letters of your name in CAPITALS + birth year (e.g. RAVI1995). Processed strictly in memory.",
        fontsize=9.2,
        fontname="helv",
        color=MUTED,
    )

    inp = fitz.Rect(box.x0 + 18, box.y0 + 88, box.x1 - 160, box.y0 + 122)
    btn = fitz.Rect(box.x1 - 150, box.y0 + 88, box.x1 - 18, box.y0 + 122)
    fs = page.new_shape()
    fs.draw_rect(inp)
    fs.finish(fill=WHITE, color=BORDER, width=1.0)
    fs.draw_rect(btn)
    fs.finish(fill=NAVY, color=NAVY)
    fs.commit()
    page.insert_text((inp.x0 + 12, inp.y0 + 22), "••••••••", fontsize=13, fontname="helv", color=TEXT)
    page.insert_textbox(
        fitz.Rect(btn.x0, btn.y0 + 10, btn.x1, btn.y1),
        "Unlock & Verify",
        fontsize=10,
        fontname="hebo",
        color=WHITE,
        align=fitz.TEXT_ALIGN_CENTER,
    )
    _save_png(doc, "step-2-unlock.png")


def make_step3_verifying() -> None:
    doc, page, card = _new_canvas()
    page.insert_text((card.x0 + 24, card.y0 + 32), "Verifying Document...", fontsize=12.5, fontname="hebo", color=TEXT)
    page.insert_text((card.x1 - 98, card.y0 + 32), "80%  (~10s)", fontsize=10.5, fontname="hebo", color=NAVY)

    track = fitz.Rect(card.x0 + 24, card.y0 + 44, card.x1 - 24, card.y0 + 53)
    fill = fitz.Rect(track.x0, track.y0, track.x0 + track.width * 0.80, track.y1)
    ps = page.new_shape()
    ps.draw_rect(track)
    ps.finish(fill=SOFT, color=SOFT)
    ps.draw_rect(fill)
    ps.finish(fill=NAVY, color=NAVY)
    ps.commit()

    steps = [
        ("1", "Reading PDF structure & lock status", True),
        ("2", "Checking embedded digital signature", True),
        ("3", "Running anti-tamper integrity check", True),
        ("4", "Matching India CCA trust hierarchy", True),
        ("5", "Preparing validated printable PDF", False),
    ]
    y = card.y0 + 68
    for num, label, done in steps:
        row = fitz.Rect(card.x0 + 24, y, card.x1 - 24, y + 30)
        rs = page.new_shape()
        rs.draw_rect(row)
        rs.finish(fill=BG, color=BORDER, width=0.8)
        cx, cy = row.x0 + 18, row.y0 + 15
        rs.draw_circle(fitz.Point(cx, cy), 8.5)
        if done:
            rs.finish(fill=EMERALD, color=EMERALD)
            rs.draw_polyline([
                fitz.Point(cx - 3.6, cy + 0.3),
                fitz.Point(cx - 0.9, cy + 3.0),
                fitz.Point(cx + 3.8, cy - 2.6),
            ])
            rs.finish(color=WHITE, width=1.6, lineCap=1, lineJoin=1, closePath=False)
            rs.commit()
        else:
            rs.finish(fill=NAVY_SOFT, color=NAVY, width=1.4)
            rs.draw_circle(fitz.Point(cx, cy), 2.3)
            rs.finish(fill=NAVY, color=NAVY)
            rs.commit()
        page.insert_text(
            (row.x0 + 36, row.y0 + 19),
            label,
            fontsize=9.5,
            fontname="hebo" if not done else "helv",
            color=NAVY if not done else TEXT,
        )
        page.insert_text(
            (row.x1 - 66, row.y0 + 18.5),
            "Done" if done else "Checking...",
            fontsize=8.5,
            fontname="helv",
            color=EMERALD if done else NAVY,
        )
        y += 36
    _save_png(doc, "step-3-verifying.png")


def make_step4_before_after() -> None:
    doc, page, card = _new_canvas()
    left = fitz.Rect(card.x0 + 20, card.y0 + 20, 262, card.y1 - 20)
    right = fitz.Rect(278, card.y0 + 20, card.x1 - 20, card.y1 - 20)

    s = page.new_shape()
    s.draw_rect(left)
    s.finish(fill=AMBER_BG, color=AMBER_BORDER, width=1.0)
    s.draw_rect(right)
    s.finish(fill=EMERALD_SOFT, color=(0.65, 0.95, 0.82), width=1.0)
    s.commit()

    page.insert_text((left.x0 + 14, left.y0 + 22), "BEFORE (Default Viewer)", fontsize=9, fontname="hebo", color=AMBER)
    page.insert_text((right.x0 + 14, right.y0 + 22), "AFTER (VerifySignature Copy)", fontsize=9, fontname="hebo", color=EMERALD)

    # Left simulated unverified signature box
    lbox = fitz.Rect(left.x0 + 16, left.y0 + 38, left.x1 - 16, left.y0 + 132)
    ls = page.new_shape()
    ls.draw_rect(lbox)
    ls.finish(fill=WHITE, color=BORDER, width=0.8)
    # Yellow question mark shape
    qcx, qcy = lbox.x0 + lbox.width * 0.45, lbox.y0 + lbox.height * 0.56
    ls.draw_circle(fitz.Point(qcx, qcy), 20)
    ls.finish(fill=(0.98, 0.78, 0.18), color=(0.75, 0.52, 0.05), width=1.0)
    ls.commit()
    page.insert_text((qcx - 6, qcy + 8), "?", fontsize=24, fontname="hebo", color=WHITE)
    page.insert_text((lbox.x0 + 8, lbox.y0 + 18), "Validity unknown", fontsize=11, fontname="tiro", color=TEXT)
    page.insert_text((lbox.x0 + 8, lbox.y0 + 36), "Digitally signed by UIDAI", fontsize=7.5, fontname="helv", color=TEXT)
    page.insert_text((lbox.x0 + 8, lbox.y0 + 48), "Date: 2026.12.21 12:23:32 IST", fontsize=7.5, fontname="helv", color=TEXT)
    page.insert_textbox(
        fitz.Rect(left.x0 + 14, lbox.y1 + 12, left.x1 - 14, left.y1 - 10),
        "Shows yellow '?' on mobile, Chrome, and computers without CCA roots.",
        fontsize=8.2,
        fontname="helv",
        color=MUTED,
    )

    # Right REAL rendered VerifySignature signature box using our actual stamper functions!
    rbox = fitz.Rect(right.x0 + 16, right.y0 + 38, right.x1 - 16, right.y0 + 132)
    rs = page.new_shape()
    rs.draw_rect(rbox)
    rs.finish(fill=WHITE, color=BORDER, width=0.8)
    rs.commit()
    _draw_adobe_checkmark(page, rbox)
    _draw_adobe_text_overlay(
        page,
        rbox,
        {
            "status": "valid",
            "signer_name": "DS Unique Identification Authority of India 06",
            "signing_time_ist": "2026.12.21 12:23:32 IST",
        },
        include_body=True,
    )
    page.insert_textbox(
        fitz.Rect(right.x0 + 14, rbox.y1 + 12, right.x1 - 14, right.y1 - 10),
        "Permanent verified copy visible on every viewer and printout.",
        fontsize=8.2,
        fontname="helv",
        color=MUTED,
    )
    _save_png(doc, "step-4-before-after.png")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    make_step1_upload()
    make_step2_unlock()
    make_step3_verifying()
    make_step4_before_after()
    print("Generated 4 guide images in", OUT_DIR)


if __name__ == "__main__":
    main()
