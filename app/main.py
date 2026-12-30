"""FastAPI application for in-memory Indian CCA PDF signature validation."""

from __future__ import annotations

import base64
import os
import re
from collections import Counter
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from app.issuers import ISSUERS, IssuerStatsStore, match_issuer
from app.stamper import DisplayCopyError, generate_display_copy, render_pdf_page_png
from app.validator import CCATrustStore, _cert_org, validate_pdf

MAX_FILE_BYTES = int(os.getenv("MAX_FILE_BYTES", str(25 * 1024 * 1024)))
MAX_DISPLAY_PAGES = int(os.getenv("MAX_DISPLAY_PAGES", "50"))
SITE_URL = os.getenv("SITE_URL", "https://verifysignature.in").rstrip("/")

STATIC_DIR = Path(__file__).resolve().parent / "static"

trust_store = CCATrustStore()
issuer_stats = IssuerStatsStore()

app = FastAPI(
    title="VerifySignature India",
    description="Validate Indian government PDF digital signatures against CCA India trust hierarchy.",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


STATIC_PAGES = {
    "/": "index.html",
    "/validate-aadhaar-signature-online-free": "validate-aadhaar-signature-online-free.html",
    "/how-it-works": "how-it-works.html",
    "/cca-roots": "cca-roots.html",
    "/issuers": "issuers.html",
    "/blog": "blog/index.html",
    "/blog/how-to-verify-signature-in-aadhaar": "blog/how-to-verify-signature-in-aadhaar.html",
    "/blog/how-to-verify-signature-in-pdf": "blog/how-to-verify-signature-in-pdf.html",
    "/blog/fix-validity-unknown-adobe-acrobat": "blog/fix-validity-unknown-adobe-acrobat.html",
    "/about": "about.html",
    "/privacy-policy": "privacy-policy.html",
    "/terms": "terms.html",
    "/disclaimer": "disclaimer.html",
    "/contact": "contact.html",
}


@app.middleware("http")
async def add_cache_revalidation_headers(request: Request, call_next):
    path = request.url.path
    host = (request.headers.get("host") or "").split(":")[0].lower()
    cf_visitor = (request.headers.get("cf-visitor") or "").lower()
    xf_proto = (request.headers.get("x-forwarded-proto") or "").lower()
    is_http = '"http"' in cf_visitor or xf_proto == "http"

    if (
        request.method in {"GET", "HEAD"}
        and path != "/api/health"
        and host in {"verifysignature.in", "www.verifysignature.in"}
        and (host == "www.verifysignature.in" or is_http)
    ):
        qs = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(url=f"{SITE_URL}{path}{qs}", status_code=301)

    response = await call_next(request)
    if path in STATIC_PAGES or path == "/favicon.ico" or path.endswith((".js", ".css", ".svg", ".ico", ".png")):
        response.headers.setdefault(
            "Cache-Control", "public, max-age=0, must-revalidate"
        )
    if host == "verifysignature.in" and not is_http:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


def _safe_download_name(original_name: str) -> str:
    stem = Path(original_name or "document").stem
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", stem).strip(" ._") or "document"
    return f"{cleaned}_verified.pdf"


async def _read_upload_checked(file: UploadFile) -> tuple[str, bytes]:
    filename = file.filename or "document.pdf"
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit.",
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    return filename, data


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/validate-aadhaar-signature-online-free", include_in_schema=False)
async def validate_aadhaar_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "validate-aadhaar-signature-online-free.html")


@app.get("/how-it-works", include_in_schema=False)
async def how_it_works_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "how-it-works.html")


@app.get("/cca-roots", include_in_schema=False)
async def cca_roots_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "cca-roots.html")


@app.get("/issuers", include_in_schema=False)
async def issuers_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "issuers.html")


@app.get("/blog", include_in_schema=False)
async def blog_index_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "blog" / "index.html")


@app.get("/blog/how-to-verify-signature-in-aadhaar", include_in_schema=False)
async def blog_aadhaar_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "blog" / "how-to-verify-signature-in-aadhaar.html")


@app.get("/blog/how-to-verify-signature-in-pdf", include_in_schema=False)
async def blog_pdf_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "blog" / "how-to-verify-signature-in-pdf.html")


@app.get("/blog/fix-validity-unknown-adobe-acrobat", include_in_schema=False)
async def blog_validity_unknown_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "blog" / "fix-validity-unknown-adobe-acrobat.html")


@app.get("/about", include_in_schema=False)
async def about_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "about.html")


@app.get("/privacy-policy", include_in_schema=False)
async def privacy_policy_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "privacy-policy.html")


@app.get("/terms", include_in_schema=False)
async def terms_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "terms.html")


@app.get("/disclaimer", include_in_schema=False)
async def disclaimer_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "disclaimer.html")


@app.get("/contact", include_in_schema=False)
async def contact_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "contact.html")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon_ico() -> FileResponse:
    return FileResponse(STATIC_DIR / "favicon.ico", media_type="image/x-icon")


@app.get("/robots.txt", include_in_schema=False)
async def robots_txt() -> PlainTextResponse:
    body = f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n"
    return PlainTextResponse(body)


@app.get("/sitemap.xml", include_in_schema=False)
async def sitemap_xml() -> Response:
    lastmod = "2026-12-29"
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{SITE_URL}/</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>{SITE_URL}/validate-aadhaar-signature-online-free</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.95</priority>
  </url>
  <url>
    <loc>{SITE_URL}/how-it-works</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.85</priority>
  </url>
  <url>
    <loc>{SITE_URL}/cca-roots</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.85</priority>
  </url>
  <url>
    <loc>{SITE_URL}/issuers</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.9</priority>
  </url>
  <url>
    <loc>{SITE_URL}/blog</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.9</priority>
  </url>
  <url>
    <loc>{SITE_URL}/blog/how-to-verify-signature-in-aadhaar</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.9</priority>
  </url>
  <url>
    <loc>{SITE_URL}/blog/how-to-verify-signature-in-pdf</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.9</priority>
  </url>
  <url>
    <loc>{SITE_URL}/blog/fix-validity-unknown-adobe-acrobat</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.9</priority>
  </url>
  <url>
    <loc>{SITE_URL}/about</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>{SITE_URL}/privacy-policy</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.5</priority>
  </url>
  <url>
    <loc>{SITE_URL}/terms</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.5</priority>
  </url>
  <url>
    <loc>{SITE_URL}/disclaimer</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.5</priority>
  </url>
  <url>
    <loc>{SITE_URL}/contact</loc>
    <lastmod>{lastmod}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.5</priority>
  </url>
</urlset>
"""
    return Response(content=xml, media_type="application/xml")


@app.get("/api/issuers")
async def list_issuers() -> JSONResponse:
    stats = issuer_stats.get_all()
    items = [entry.to_dict(stats.get(entry.id)) for entry in ISSUERS]
    total_checked = sum(s.get("checked", 0) for s in stats.values())
    return JSONResponse(
        {
            "issuers": items,
            "total_issuers": len(items),
            "total_checked": total_checked,
        }
    )


@app.get("/api/health")
async def health() -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "roots_loaded": len(trust_store.roots),
            "intermediates_loaded": len(trust_store.intermediates),
            "max_file_mb": MAX_FILE_BYTES // (1024 * 1024),
            "max_display_pages": MAX_DISPLAY_PAGES,
        }
    )


@app.get("/api/roots")
async def list_roots() -> JSONResponse:
    ordered_roots = sorted(
        trust_store.root_infos,
        key=lambda r: (not r.is_active_2022, r.valid_to),
        reverse=False,
    )
    # Show active 2022 roots first, then newest legacy roots first
    active = sorted([r for r in ordered_roots if r.is_active_2022], key=lambda r: r.common_name)
    legacy = sorted([r for r in ordered_roots if not r.is_active_2022], key=lambda r: r.valid_to, reverse=True)
    ca_counts = Counter((_cert_org(c) or "Licensed Sub-CA (India PKI)") for c in trust_store.intermediates)
    intermediate_cas = [
        {"name": name, "count": count}
        for name, count in ca_counts.most_common()
    ]
    return JSONResponse(
        {
            "roots": [
                {
                    "common_name": r.common_name,
                    "organization": r.organization,
                    "valid_from": r.valid_from,
                    "valid_to": r.valid_to,
                    "sha256": r.sha256,
                    "is_active_2022": r.is_active_2022,
                }
                for r in [*active, *legacy]
            ],
            "intermediates_count": len(trust_store.intermediates),
            "intermediate_cas": intermediate_cas,
            "official_source": "https://www.cca.gov.in/",
        }
    )


@app.post("/api/validate")
async def validate_endpoint(
    file: UploadFile = File(...),
    password: str | None = Form(None),
) -> JSONResponse:
    filename, pdf_bytes = await _read_upload_checked(file)
    pw = password if password != "" else None
    report = await validate_pdf(
        pdf_bytes=pdf_bytes,
        filename=filename,
        password=pw,
        trust_store=trust_store,
    )
    report_dict = report.to_dict()

    matched_issuer = None
    for sig in report.signatures:
        m = match_issuer(sig.signer_name, sig.signer_org, sig.issuer_name)
        if m is not None:
            issuer_stats.record(
                m.id,
                passed=bool(sig.intact and (sig.valid or sig.valid_at_signing_time)),
            )
            if matched_issuer is None:
                matched_issuer = {
                    "id": m.id,
                    "short_name": m.short_name,
                    "official_domain": m.official_domain,
                    "official_url": m.official_url,
                }

    report_dict["recognized_issuer"] = matched_issuer
    return JSONResponse(report_dict)


@app.post("/api/display-copy")
async def display_copy_endpoint(
    file: UploadFile = File(...),
    password: str | None = Form(None),
) -> Response:
    filename, pdf_bytes = await _read_upload_checked(file)
    pw = password if password != "" else None
    report = await validate_pdf(
        pdf_bytes=pdf_bytes,
        filename=filename,
        password=pw,
        trust_store=trust_store,
    )
    report_dict = report.to_dict()

    if report.status == "password_required":
        raise HTTPException(status_code=422, detail=report.message)
    if not report.can_generate_display_copy:
        raise HTTPException(status_code=400, detail=report.message)

    try:
        output_bytes = generate_display_copy(
            pdf_bytes=pdf_bytes,
            validation_report=report_dict,
            password=pw,
            max_pages=MAX_DISPLAY_PAGES,
        )
    except DisplayCopyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    out_name = _safe_download_name(filename)
    return Response(
        content=output_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"attachment; filename=\"{out_name}\"; filename*=UTF-8''{quote(out_name)}",
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/preview")
async def preview_endpoint(
    file: UploadFile = File(...),
    password: str | None = Form(None),
    page: int = Form(0),
) -> JSONResponse:
    filename, pdf_bytes = await _read_upload_checked(file)
    pw = password if password != "" else None
    report = await validate_pdf(
        pdf_bytes=pdf_bytes,
        filename=filename,
        password=pw,
        trust_store=trust_store,
    )
    report_dict = report.to_dict()

    if report.status == "password_required":
        raise HTTPException(status_code=422, detail=report.message)
    if not report.can_generate_display_copy:
        raise HTTPException(status_code=400, detail=report.message)

    try:
        output_bytes = generate_display_copy(
            pdf_bytes=pdf_bytes,
            validation_report=report_dict,
            password=pw,
            max_pages=MAX_DISPLAY_PAGES,
        )
        png_bytes, page_count = render_pdf_page_png(output_bytes, page_index=page, dpi=140)
    except DisplayCopyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    b64 = base64.b64encode(png_bytes).decode("ascii")
    return JSONResponse(
        {
            "page": max(0, min(page, page_count - 1)),
            "page_count": page_count,
            "image_data_url": f"data:image/png;base64,{b64}",
        },
        headers={"Cache-Control": "no-store"},
    )
