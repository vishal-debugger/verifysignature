"""Discover and download official CCA India root and intermediate certificates."""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

BASE_URL = "https://www.cca.gov.in/"
CERTS_DIR = Path(__file__).resolve().parent.parent / "app" / "certs"


def _try_parse_der_or_pkcs7(raw: bytes) -> list[x509.Certificate]:
    try:
        return [x509.load_der_x509_certificate(raw)]
    except Exception:
        pass
    try:
        from cryptography.hazmat.primitives.serialization import pkcs7

        p7_certs = pkcs7.load_der_pkcs7_certificates(raw)
        if p7_certs:
            return p7_certs
    except Exception:
        pass
    return []


def load_cert_flexible(data: bytes) -> list[x509.Certificate]:
    """Parse PEM, raw Base64 DER, binary DER, or PKCS#7 certificate(s) from bytes."""
    certs: list[x509.Certificate] = []
    # Handle UTF-8/UTF-16 BOMs gracefully
    text = data.decode("utf-8-sig", errors="ignore").strip()
    if "\x00" in text:
        try:
            text = data.decode("utf-16", errors="ignore").strip()
        except Exception:
            pass

    if "-----BEGIN CERTIFICATE-----" in text:
        pem_blocks = re.findall(
            r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----",
            text,
            flags=re.S,
        )
        for inner in pem_blocks:
            b64_inner = re.sub(r"\s+", "", inner)
            if b64_inner:
                certs.extend(_try_parse_der_or_pkcs7(base64.b64decode(b64_inner)))
        if certs:
            return certs

    # Try raw DER / PKCS#7 DER
    certs = _try_parse_der_or_pkcs7(data)
    if certs:
        return certs

    # Try raw Base64-encoded DER without PEM armor (common for Windows .cer exports)
    b64_clean = re.sub(r"\s+", "", text)
    if b64_clean and re.fullmatch(r"[A-Za-z0-9+/=]+", b64_clean):
        try:
            decoded = base64.b64decode(b64_clean, validate=True)
            certs = _try_parse_der_or_pkcs7(decoded)
            if certs:
                return certs
        except Exception:
            pass

    # Try PEM PKCS#7
    try:
        from cryptography.hazmat.primitives.serialization import pkcs7

        p7_certs = pkcs7.load_pem_pkcs7_certificates(data)
        if p7_certs:
            return p7_certs
    except Exception:
        pass

    return certs


def is_self_signed(cert: x509.Certificate) -> bool:
    return cert.subject == cert.issuer


def sanitize_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


def main() -> None:
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    roots_dir = CERTS_DIR / "roots"
    intermediates_dir = CERTS_DIR / "intermediates"
    roots_dir.mkdir(exist_ok=True)
    intermediates_dir.mkdir(exist_ok=True)

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) VerifySignatureCertFetcher/1.0"
    }

    with httpx.Client(headers=headers, follow_redirects=True, timeout=25.0, verify=True) as client:
        resp = client.get(BASE_URL)
        resp.raise_for_status()
        home_html = resp.text

        # Find repository / root / CA pages linked from cca.gov.in
        candidate_pages = {str(resp.url)}
        for href in re.findall(r'href=["\']([^"\']+)["\']', home_html, flags=re.I):
            full = urljoin(str(resp.url), href)
            parsed = urlparse(full)
            if "cca.gov.in" in parsed.netloc and any(
                k in full.lower()
                for k in ("root", "rcai", "ca_cert", "cacert", "cert", "repo", "licensed")
            ):
                if not any(full.lower().endswith(ext) for ext in (".pdf", ".jpg", ".png", ".css", ".js")):
                    candidate_pages.add(full)

        print(f"Scanning {len(candidate_pages)} CCA pages...")
        cert_urls: set[str] = set()
        extra_pages: set[str] = set()

        for page_url in sorted(candidate_pages):
            try:
                r = client.get(page_url)
                if r.status_code != 200:
                    continue
                ctype = r.headers.get("content-type", "").lower()
                if "html" not in ctype and any(
                    page_url.lower().endswith(ext) for ext in (".cer", ".crt", ".pem", ".der", ".p7b", ".p7c")
                ):
                    cert_urls.add(page_url)
                    continue

                for href in re.findall(r'href=["\']([^"\']+)["\']', r.text, flags=re.I):
                    full = urljoin(str(r.url), href)
                    low = full.lower()
                    if any(low.endswith(ext) for ext in (".cer", ".crt", ".pem", ".der", ".p7b", ".p7c")):
                        cert_urls.add(full)
                    elif "cca.gov.in" in urlparse(full).netloc and any(
                        k in low for k in ("rcai", "root", "ca", "download", "cert")
                    ) and not any(low.endswith(ext) for ext in (".pdf", ".jpg", ".png", ".css", ".js", ".crl")):
                        extra_pages.add(full)
            except Exception as exc:
                print(f"Warn: failed to read {page_url}: {exc}")

        for page_url in sorted(extra_pages - candidate_pages):
            try:
                r = client.get(page_url)
                if r.status_code != 200:
                    continue
                for href in re.findall(r'href=["\']([^"\']+)["\']', r.text, flags=re.I):
                    full = urljoin(str(r.url), href)
                    low = full.lower()
                    if any(low.endswith(ext) for ext in (".cer", ".crt", ".pem", ".der", ".p7b", ".p7c")):
                        cert_urls.add(full)
            except Exception as exc:
                print(f"Warn: failed to read extra {page_url}: {exc}")

        print(f"Found {len(cert_urls)} certificate URLs:")
        for u in sorted(cert_urls):
            print("  ", u)

        seen_fingerprints: set[str] = set()
        saved_roots = 0
        saved_inter = 0

        for url in sorted(cert_urls):
            try:
                r = client.get(url)
                if r.status_code != 200:
                    print(f"Skip {url}: HTTP {r.status_code}")
                    continue
                certs = load_cert_flexible(r.content)
                if not certs:
                    print(f"Skip {url}: could not parse as X.509")
                    continue
                for idx, cert in enumerate(certs):
                    fp = cert.fingerprint(hashes.SHA256()).hex()
                    if fp in seen_fingerprints:
                        continue
                    seen_fingerprints.add(fp)
                    cn_attrs = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
                    cn = cn_attrs[0].value if cn_attrs else Path(urlparse(url).path).stem
                    suffix = f"_{idx}" if len(certs) > 1 else ""
                    fname = f"{sanitize_filename(cn)}_{fp[:8]}{suffix}.pem"
                    pem_bytes = cert.public_bytes(serialization.Encoding.PEM)
                    target_dir = roots_dir if is_self_signed(cert) else intermediates_dir
                    (target_dir / fname).write_bytes(pem_bytes)
                    kind = "ROOT" if is_self_signed(cert) else "INTERMEDIATE"
                    if is_self_signed(cert):
                        saved_roots += 1
                    else:
                        saved_inter += 1
                    print(
                        f"[{kind}] {cn} | valid {cert.not_valid_before_utc.date()}..{cert.not_valid_after_utc.date()} | sha256={fp[:16]}..."
                    )
            except Exception as exc:
                print(f"Error fetching {url}: {exc}")

        print(f"\nDone! Saved {saved_roots} roots and {saved_inter} intermediates in {CERTS_DIR}")


if __name__ == "__main__":
    main()
