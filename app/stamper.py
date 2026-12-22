"""Generate a printable display-copy PDF styled like Adobe Acrobat's validated signature."""

from __future__ import annotations

import re
from typing import Any

import pymupdf as fitz

ADOBE_GREEN = (0.027, 0.682, 0.243)  # Exact sampled #07AE3E Adobe checkmark green
ADOBE_STROKE = (0.05, 0.10, 0.06)
ADOBE_SHADOW = (0.04, 0.04, 0.04)
AMBER_FILL = (0.918, 0.588, 0.102)
TEXT_DARK = (0.137, 0.122, 0.125)  # #231F20 crisp dark ink matching Adobe Acrobat
GREEN_DARK = (0.086, 0.639, 0.290)
GREEN_BG = (0.941, 0.992, 0.957)


class DisplayCopyError(ValueError):
    """Raised when a verified display copy cannot be generated."""


def _draw_adobe_checkmark(
    page: fitz.Page,
    rect: fitz.Rect,
    fill_color: tuple[float, float, float] = ADOBE_GREEN,
) -> None:
    """Draw Adobe Acrobat's iconic green checkmark matching exact arm taper & 3D drop shadow."""
    size = min(rect.width * 0.58, rect.height * 0.72, 48.0)
    size = max(size, 14.0)

    # Bounding box top-left positioned so top-right tip reaches bottom of "Signature valid"
    # and bottom tip sits just above "IST" (matching Adobe Acrobat / e-Aadhaar layout).
    bx = rect.x0 + rect.width * 0.25
    by = rect.y0 + rect.height * 0.18

    # Normalized [0..1, 0..1] vertices measured directly from Adobe Acrobat's checkmark:
    # slimmer left arm (0.13w) -> sharper V bend -> slightly wider tapered right arm (0.16w).
    norm_pts = [
        (0.00, 0.61),  # left outer tip
        (0.11, 0.52),  # left inner top
        (0.38, 0.79),  # inner V elbow
        (0.87, 0.00),  # top-right inner tip
        (1.00, 0.08),  # top-right outer tip
        (0.39, 1.00),  # sharp bottom tip
    ]

    # 1. Subtle 3D drop shadow shifted +4% down-right (leaves overlaid black text readable)
    shadow_dx = max(0.8, size * 0.042)
    shadow_dy = max(0.8, size * 0.042)
    shadow_pts = [
        fitz.Point(bx + nx * size + shadow_dx, by + ny * size + shadow_dy)
        for nx, ny in norm_pts
    ]
    shadow_shape = page.new_shape()
    shadow_shape.draw_polyline(shadow_pts)
    shadow_shape.finish(
        color=ADOBE_SHADOW,
        fill=ADOBE_SHADOW,
        fill_opacity=0.88,
        stroke_opacity=0.88,
        width=0.35,
        lineJoin=0,
        closePath=True,
    )
    shadow_shape.commit(overlay=True)

    # 2. Bright green foreground with crisp thin dark outline and sharp mitered corners
    fg_pts = [fitz.Point(bx + nx * size, by + ny * size) for nx, ny in norm_pts]
    fg_shape = page.new_shape()
    fg_shape.draw_polyline(fg_pts)
    fg_shape.finish(
        color=ADOBE_STROKE,
        fill=fill_color,
        width=max(0.5, size * 0.018),
        lineJoin=0,
        closePath=True,
    )
    fg_shape.commit(overlay=True)


def _fit_textbox(
    page: fitz.Page,
    rect: fitz.Rect,
    text: str,
    *,
    fontname: str,
    color: tuple[float, float, float],
    max_size: float,
    min_size: float = 3.5,
) -> float:
    """Insert text into `rect`, shrinking font size until it fits without overflowing."""
    size = max_size
    while size >= min_size:
        rc = page.insert_textbox(
            rect,
            text,
            fontsize=size,
            fontname=fontname,
            color=color,
            align=fitz.TEXT_ALIGN_LEFT,
        )
        if rc >= 0:
            return size
        size -= 0.4

    first_line = text.splitlines()[0] if text else ""
    page.insert_text(
        fitz.Point(rect.x0, rect.y0 + min_size + 1.0),
        first_line,
        fontsize=min_size,
        fontname=fontname,
        color=color,
    )
    return min_size


def _find_layered_ap_parts(doc: fitz.Document, widget_xref: int) -> dict[str, int]:
    """Inspect a signature widget's /AP -> /N XObject tree for Adobe /n0../n4 layers."""
    ap_type, ap_val = doc.xref_get_key(widget_xref, "AP/N")
    if ap_type != "xref":
        return {}
    n_xref = int(ap_val.split()[0])

    layers: dict[str, int] = {}

    def scan_xobjects(xo_xref: int, depth: int = 0) -> None:
        if depth > 3:
            return
        keys = doc.xref_get_keys(xo_xref)
        if "Resources" not in keys:
            return
        res_type, res_keys_val = doc.xref_get_key(xo_xref, "Resources/XObject")
        if res_type == "xref":
            xobj_dict_xref = int(res_keys_val.split()[0])
            sub_keys = doc.xref_get_keys(xobj_dict_xref)
            prefix = "Resources/XObject"
        elif res_type == "dict":
            sub_keys = re.findall(r"/([A-Za-z0-9_.-]+)\s+\d+\s+0\s+R", res_keys_val)
            prefix = "Resources/XObject"
        else:
            return

        for name in sub_keys:
            kt, kv = doc.xref_get_key(xo_xref, f"{prefix}/{name}")
            if kt != "xref":
                continue
            child_xref = int(kv.split()[0])
            if name in ("n0", "n1", "n2", "n3", "n4"):
                layers[name] = child_xref
            else:
                scan_xobjects(child_xref, depth + 1)

    scan_xobjects(n_xref)
    return layers


def _n2_contains_unverified_text(doc: fitz.Document, n2_xref: int) -> bool:
    try:
        raw = doc.xref_stream(n2_xref) or b""
        low = raw.decode("latin1", errors="ignore").lower()
        return any(
            phrase in low
            for phrase in ("not verified", "signature unknown", "validity unknown", "invalid")
        )
    except Exception:
        return True


def _draw_adobe_text_overlay(
    page: fitz.Page,
    rect: fitz.Rect,
    sig: dict[str, Any],
    *,
    include_body: bool,
) -> None:
    """Draw Adobe-style 'Signature valid' serif header and optional signer body."""
    is_active = sig.get("status") == "valid"
    title_text = "Signature valid" if is_active else "Signature valid (cert expired)"

    pad_x = min(1.5, rect.width * 0.02)
    pad_y = min(1.2, rect.height * 0.025)

    title_size = max(6.0, min(12.2, rect.height * 0.20))
    title_h = title_size * 1.35
    title_rect = fitz.Rect(
        rect.x0 + pad_x,
        rect.y0 + pad_y,
        rect.x1 - pad_x,
        min(rect.y1, rect.y0 + pad_y + title_h + 2.0),
    )

    _fit_textbox(
        page,
        title_rect,
        title_text,
        fontname="tiro",
        color=TEXT_DARK,
        max_size=title_size,
        min_size=4.5,
    )

    if not include_body:
        return

    signer = sig.get("signer_name") or "Verified Signer"
    when = sig.get("signing_time_ist") or sig.get("signing_time_utc") or ""
    lines = [f"Digitally signed by {signer}"]
    if when:
        lines.append(f"Date: {when}")
    body_text = "\n".join(lines)

    body_rect = fitz.Rect(
        rect.x0 + pad_x,
        title_rect.y1 + 0.5,
        rect.x1 - pad_x,
        rect.y1 - pad_y,
    )
    if body_rect.height >= 8.0 and body_rect.width >= 20.0:
        max_body_size = max(4.2, min(7.0, body_rect.height * 0.22))
        _fit_textbox(
            page,
            body_rect,
            body_text,
            fontname="helv",
            color=TEXT_DARK,
            max_size=max_body_size,
            min_size=3.4,
        )


def _draw_invisible_sig_banner(page: fitz.Page, sig: dict[str, Any], slot_index: int) -> None:
    """Stamp a neat bottom verification strip for PDFs whose signature has no visible box."""
    margin_x = 28.0
    banner_h = 26.0
    bottom_y = page.rect.height - 14.0 - slot_index * (banner_h + 6.0)
    top_y = bottom_y - banner_h
    if top_y < 14.0:
        return

    rect = fitz.Rect(margin_x, top_y, page.rect.width - margin_x, bottom_y)
    is_active = sig.get("status") == "valid"
    fill_col = ADOBE_GREEN if is_active else AMBER_FILL

    shape = page.new_shape()
    shape.draw_rect(rect)
    shape.finish(color=GREEN_DARK, fill=GREEN_BG, width=0.8)
    shape.commit(overlay=True)

    icon_rect = fitz.Rect(rect.x0 + 4.0, rect.y0 + 3.0, rect.x0 + 24.0, rect.y1 - 3.0)
    _draw_adobe_checkmark(page, icon_rect, fill_color=fill_col)

    signer = sig.get("signer_name") or "Verified Signer"
    when = sig.get("signing_time_ist") or sig.get("signing_time_utc") or ""
    root = sig.get("root_name") or "CCA India"
    status_label = "Signature valid" if is_active else "Valid at Signing Time (Cert Expired)"
    summary = f"{status_label}  |  Signer: {signer}"
    if when:
        summary += f"  |  {when}"
    summary += f"  |  Root: {root}"

    text_rect = fitz.Rect(rect.x0 + 28.0, rect.y0 + 6.0, rect.x1 - 8.0, rect.y1 - 4.0)
    _fit_textbox(
        page,
        text_rect,
        summary,
        fontname="helv",
        color=TEXT_DARK,
        max_size=7.4,
        min_size=5.0,
    )


def generate_display_copy(
    pdf_bytes: bytes,
    validation_report: dict[str, Any],
    password: str | None = None,
    max_pages: int = 50,
) -> bytes:
    """Create a flattened, password-free display copy with permanent Adobe-style green ticks."""
    if not validation_report.get("can_generate_display_copy"):
        raise DisplayCopyError(
            "Display copy can only be generated for documents whose signatures pass integrity and CCA trust checks."
        )

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.needs_pass:
            ok = False
            if password is not None:
                ok = bool(doc.authenticate(password))
            if not ok:
                ok = bool(doc.authenticate(""))
            if not ok:
                raise DisplayCopyError("PDF requires a valid password to generate a display copy.")

        if doc.page_count > max_pages:
            raise DisplayCopyError(
                f"Display copies are supported for documents up to {max_pages} pages (this PDF has {doc.page_count})."
            )

        sig_by_name = {
            s.get("field_name"): s
            for s in validation_report.get("signatures", [])
            if s.get("intact") and (s.get("valid") or s.get("valid_at_signing_time"))
        }

        layered_widgets: list[tuple[int, fitz.Rect, dict[str, Any]]] = []
        fallback_widgets: list[tuple[int, fitz.Rect, dict[str, Any]]] = []
        handled_sig_names: set[str] = set()

        for page_idx in range(doc.page_count):
            page = doc[page_idx]
            sig_widgets = [
                w for w in page.widgets() if w.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE
            ]
            for widget in sig_widgets:
                fname = str(widget.field_name or "")
                sig = sig_by_name.get(fname)
                rect = fitz.Rect(widget.rect)
                is_visible = rect.width >= 36.0 and rect.height >= 16.0

                if sig is None or not is_visible:
                    page.delete_widget(widget)
                    continue

                handled_sig_names.add(fname)
                layers = _find_layered_ap_parts(doc, widget.xref)
                n2_xref = layers.get("n2")
                if n2_xref and not _n2_contains_unverified_text(doc, n2_xref):
                    for bad_layer in ("n1", "n3", "n4"):
                        if bad_layer in layers:
                            doc.update_stream(layers[bad_layer], b"")
                    is_active = sig.get("status") == "valid"
                    _draw_adobe_checkmark(
                        page,
                        rect,
                        fill_color=ADOBE_GREEN if is_active else AMBER_FILL,
                    )
                    layered_widgets.append((page_idx, rect, sig))
                else:
                    page.delete_widget(widget)
                    fallback_widgets.append((page_idx, rect, sig))

        if layered_widgets:
            doc.bake(annots=False, widgets=True)
            for page_idx, rect, sig in layered_widgets:
                _draw_adobe_text_overlay(doc[page_idx], rect, sig, include_body=False)

        for page_idx, rect, sig in fallback_widgets:
            is_active = sig.get("status") == "valid"
            _draw_adobe_checkmark(
                doc[page_idx],
                rect,
                fill_color=ADOBE_GREEN if is_active else AMBER_FILL,
            )
            _draw_adobe_text_overlay(doc[page_idx], rect, sig, include_body=True)

        invisible_slot = 0
        for sig in validation_report.get("signatures", []):
            if not (sig.get("intact") and (sig.get("valid") or sig.get("valid_at_signing_time"))):
                continue
            fname = str(sig.get("field_name") or "")
            if fname in handled_sig_names:
                continue
            if doc.page_count > 0:
                _draw_invisible_sig_banner(doc[0], sig, invisible_slot)
                invisible_slot += 1

        return doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()


def render_pdf_page_png(
    pdf_bytes: bytes,
    page_index: int = 0,
    dpi: int = 140,
) -> tuple[bytes, int]:
    """Render a single page of an unencrypted PDF into a crisp PNG preview."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        total = doc.page_count
        if total == 0:
            raise DisplayCopyError("PDF has no pages to preview.")
        safe_idx = max(0, min(page_index, total - 1))
        pix = doc[safe_idx].get_pixmap(dpi=dpi, alpha=False)
        return pix.tobytes("png"), total
    finally:
        doc.close()
