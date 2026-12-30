"""Comprehensive tests for CCA trust store, PDF signature validation, tampering, and display copy."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
from pathlib import Path

import pymupdf as fitz
import pytest
from asn1crypto import pem as asn1_pem
from asn1crypto import x509 as asn1_x509
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.pdf_utils.writer import copy_into_new_writer
from pyhanko.sign import fields, signers

import app.main as main_module
from app.issuers import IssuerStatsStore, match_issuer
from app.main import app
from app.stamper import DisplayCopyError, generate_display_copy, render_pdf_page_png
from app.validator import CCATrustStore, validate_pdf


def _build_test_pki(tmp_path: Path):
    """Create a 3-tier Root -> Intermediate -> Leaf PKI and return cert paths + signer."""
    now = dt.datetime.now(dt.timezone.utc)

    def gen_key():
        return rsa.generate_private_key(public_exponent=65537, key_size=2048)

    root_key = gen_key()
    inter_key = gen_key()
    leaf_key = gen_key()

    root_name = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "IN"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test India PKI"),
            x509.NameAttribute(NameOID.COMMON_NAME, "Test CCA India 2022"),
        ]
    )
    root_cert = (
        x509.CertificateBuilder()
        .subject_name(root_name)
        .issuer_name(root_name)
        .public_key(root_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=10))
        .not_valid_after(now + dt.timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(root_key, hashes.SHA256())
    )

    inter_name = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "IN"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "NIC Test"),
            x509.NameAttribute(NameOID.COMMON_NAME, "NIC CA 2022 Test"),
        ]
    )
    inter_cert = (
        x509.CertificateBuilder()
        .subject_name(inter_name)
        .issuer_name(root_name)
        .public_key(inter_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=5))
        .not_valid_after(now + dt.timedelta(days=1800))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(root_key, hashes.SHA256())
    )

    leaf_name = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "IN"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "UIDAI"),
            x509.NameAttribute(NameOID.COMMON_NAME, "DS UNIQUE IDENTIFICATION AUTHORITY OF INDIA"),
        ]
    )
    leaf_cert = (
        x509.CertificateBuilder()
        .subject_name(leaf_name)
        .issuer_name(inter_name)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(inter_key, hashes.SHA256())
    )

    root_pem = tmp_path / "root.pem"
    inter_pem = tmp_path / "inter.pem"
    leaf_pem = tmp_path / "leaf.pem"
    key_pem = tmp_path / "leaf.key"

    root_pem.write_bytes(root_cert.public_bytes(serialization.Encoding.PEM))
    inter_pem.write_bytes(inter_cert.public_bytes(serialization.Encoding.PEM))
    leaf_pem.write_bytes(leaf_cert.public_bytes(serialization.Encoding.PEM))
    key_pem.write_bytes(
        leaf_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )

    signer = signers.SimpleSigner.load(
        str(key_pem),
        str(leaf_pem),
        ca_chain_files=[str(inter_pem)],
    )
    _, _, root_der = asn1_pem.unarmor(root_pem.read_bytes())
    root_asn1 = asn1_x509.Certificate.load(root_der)
    return signer, root_asn1


def _make_blank_pdf(text: str = "Sample Government Certificate") -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((50, 80), text, fontsize=14)
    data = doc.tobytes()
    doc.close()
    return data


def _sign_pdf(
    raw_pdf: bytes,
    signer: signers.SimpleSigner,
    *,
    visible: bool = True,
    password: str | None = None,
) -> bytes:
    out = io.BytesIO()
    w = IncrementalPdfFileWriter(io.BytesIO(raw_pdf))
    if visible:
        fields.append_signature_field(
            w,
            fields.SigFieldSpec(sig_field_name="Signature1", box=(340, 80, 540, 145)),
        )
    else:
        fields.append_signature_field(w, fields.SigFieldSpec(sig_field_name="Signature1"))

    meta = signers.PdfSignatureMetadata(field_name="Signature1", reason="Digitally signed")
    signers.sign_pdf(w, meta, signer=signer, output=out)
    signed_bytes = out.getvalue()

    if password:
        # Encrypt AFTER signing? No—PDF encryption must happen BEFORE signing so the
        # signature covers the encrypted PDF, OR using standard PyMuPDF encrypt before signing.
        pass
    return signed_bytes


def _sign_encrypted_pdf(raw_pdf: bytes, signer: signers.SimpleSigner, password: str) -> bytes:
    w_enc = copy_into_new_writer(PdfFileReader(io.BytesIO(raw_pdf), strict=False))
    w_enc.encrypt(password)
    enc_buf = io.BytesIO()
    w_enc.write(enc_buf)
    enc_buf.seek(0)

    w = IncrementalPdfFileWriter(enc_buf, strict=False)
    w.encrypt(password)
    fields.append_signature_field(
        w,
        fields.SigFieldSpec(sig_field_name="Signature1", box=(340, 80, 540, 145)),
    )
    out = io.BytesIO()
    meta = signers.PdfSignatureMetadata(field_name="Signature1", reason="e-Aadhaar Test")
    signers.sign_pdf(w, meta, signer=signer, output=out)
    return out.getvalue()


def test_cca_trust_store_has_2022_roots():
    store = CCATrustStore()
    cns = {r.common_name for r in store.root_infos}
    assert "CCA India 2022" in cns
    assert "CCA India 2022 SPL" in cns
    assert len(store.intermediates) >= 90


def test_valid_visible_signature_and_display_copy(tmp_path: Path):
    signer, root_asn1 = _build_test_pki(tmp_path)
    signed_pdf = _sign_pdf(_make_blank_pdf(), signer, visible=True)

    # Against real CCA-only store -> must NOT trust our synthetic test root!
    store = CCATrustStore()
    untrusted_report = asyncio.run(validate_pdf(signed_pdf, "test.pdf", trust_store=store))
    assert untrusted_report.status == "invalid"
    assert untrusted_report.signatures[0].intact is True
    assert untrusted_report.signatures[0].trusted is False
    assert untrusted_report.can_generate_display_copy is False

    # With test root included -> valid & display copy generated
    valid_report = asyncio.run(
        validate_pdf(signed_pdf, "test.pdf", trust_store=store, extra_roots=[root_asn1])
    )
    assert valid_report.status == "valid"
    assert valid_report.can_generate_display_copy is True
    assert valid_report.signatures[0].signer_name == "DS UNIQUE IDENTIFICATION AUTHORITY OF INDIA"
    assert valid_report.signatures[0].root_name == "Test CCA India 2022"
    assert len(valid_report.signatures[0].widgets) == 1

    display_bytes = generate_display_copy(signed_pdf, valid_report.to_dict())

    # Confirm display copy has zero interactive signature widgets & contains green-tick label
    doc = fitz.open(stream=display_bytes, filetype="pdf")
    try:
        assert doc.page_count == 1
        sig_widgets = [w for w in doc[0].widgets() if w.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE]
        assert sig_widgets == []
        text = " ".join(doc[0].get_text().split())
        assert "Signature valid" in text
        assert "DS UNIQUE IDENTIFICATION AUTHORITY OF INDIA" in text
    finally:
        doc.close()

    # Confirm pyHanko sees 0 embedded signatures on flattened display copy
    reader = PdfFileReader(io.BytesIO(display_bytes), strict=False)
    assert list(reader.embedded_signatures) == []

    png_bytes, total_pages = render_pdf_page_png(display_bytes, page_index=0, dpi=120)
    assert total_pages == 1
    assert png_bytes.startswith(b"\x89PNG")


def test_invisible_signature_display_copy(tmp_path: Path):
    signer, root_asn1 = _build_test_pki(tmp_path)
    signed_pdf = _sign_pdf(_make_blank_pdf(), signer, visible=False)
    store = CCATrustStore()

    report = asyncio.run(
        validate_pdf(signed_pdf, "invis.pdf", trust_store=store, extra_roots=[root_asn1])
    )
    assert report.status == "valid"
    assert report.signatures[0].widgets == []

    display_bytes = generate_display_copy(signed_pdf, report.to_dict())
    doc = fitz.open(stream=display_bytes, filetype="pdf")
    try:
        assert "Signature valid" in doc[0].get_text()
    finally:
        doc.close()


def test_compact_eaadhaar_box_never_drops_text(tmp_path: Path):
    signer, root_asn1 = _build_test_pki(tmp_path)
    out = io.BytesIO()
    w = IncrementalPdfFileWriter(io.BytesIO(_make_blank_pdf("e-Aadhaar")))
    # Small 105x44pt signature box matching real e-Aadhaar dimensions
    fields.append_signature_field(
        w,
        fields.SigFieldSpec(sig_field_name="Signature1", box=(100, 100, 205, 144)),
    )
    meta = signers.PdfSignatureMetadata(field_name="Signature1", reason="UIDAI")
    signers.sign_pdf(w, meta, signer=signer, output=out)
    signed_pdf = out.getvalue()

    store = CCATrustStore()
    report = asyncio.run(
        validate_pdf(signed_pdf, "compact.pdf", trust_store=store, extra_roots=[root_asn1])
    )
    assert report.status == "valid"

    display_bytes = generate_display_copy(signed_pdf, report.to_dict())
    doc = fitz.open(stream=display_bytes, filetype="pdf")
    try:
        text = " ".join(doc[0].get_text().split())
        assert "Signature valid" in text
        assert "DS UNIQUE IDENTIFICATION" in text
    finally:
        doc.close()


def test_tampered_pdf_is_rejected(tmp_path: Path):
    signer, root_asn1 = _build_test_pki(tmp_path)
    signed_pdf = _sign_pdf(_make_blank_pdf("Amount: Rs. 1000"), signer, visible=True)

    # Tamper with an uncompressed signed PDF dictionary string (keeps PDF structurally valid,
    # while breaking the ByteRange cryptographic hash).
    assert b"Digitally signed" in signed_pdf
    tampered = signed_pdf.replace(b"Digitally signed", b"Digitally forged", 1)

    store = CCATrustStore()
    report = asyncio.run(
        validate_pdf(tampered, "tampered.pdf", trust_store=store, extra_roots=[root_asn1])
    )
    assert report.status == "invalid"
    assert report.can_generate_display_copy is False
    assert report.signatures[0].intact is False
    assert report.signatures[0].status == "tampered"

    with pytest.raises(DisplayCopyError):
        generate_display_copy(tampered, report.to_dict())


def test_password_protected_signed_pdf(tmp_path: Path):
    signer, root_asn1 = _build_test_pki(tmp_path)
    enc_signed = _sign_encrypted_pdf(_make_blank_pdf("e-Aadhaar"), signer, password="TEST1995")
    store = CCATrustStore()

    no_pw = asyncio.run(
        validate_pdf(enc_signed, "eaadhaar.pdf", trust_store=store, extra_roots=[root_asn1])
    )
    assert no_pw.status == "password_required"
    assert no_pw.password_wrong is False

    wrong_pw = asyncio.run(
        validate_pdf(
            enc_signed,
            "eaadhaar.pdf",
            password="WRONG",
            trust_store=store,
            extra_roots=[root_asn1],
        )
    )
    assert wrong_pw.status == "password_required"
    assert wrong_pw.password_wrong is True

    ok_pw = asyncio.run(
        validate_pdf(
            enc_signed,
            "eaadhaar.pdf",
            password="TEST1995",
            trust_store=store,
            extra_roots=[root_asn1],
        )
    )
    assert ok_pw.status == "valid"
    assert ok_pw.can_generate_display_copy is True

    display_bytes = generate_display_copy(enc_signed, ok_pw.to_dict(), password="TEST1995")
    doc = fitz.open(stream=display_bytes, filetype="pdf")
    try:
        # Display copy is decrypted and ready to print/view anywhere
        assert not doc.needs_pass
        assert "Signature valid" in doc[0].get_text()
    finally:
        doc.close()


def test_unsigned_pdf():
    unsigned = _make_blank_pdf("No signature here")
    report = asyncio.run(validate_pdf(unsigned, "plain.pdf"))
    assert report.status == "unsigned"
    assert report.signature_count == 0
    assert report.can_generate_display_copy is False


def test_api_endpoints(tmp_path: Path):
    client = TestClient(app)

    home = client.get("/")
    assert home.status_code == 200
    assert "Verify Signature in PDF Online Free | Aadhaar &amp; CCA Check" in home.text
    assert '<meta property="og:site_name" content="VerifySignature" />' in home.text
    assert "G-DNVR089S15" in home.text
    assert "100md4whjzv" in home.text
    assert 'id="resultStudio" class="result-studio hidden" aria-live="polite" data-clarity-mask="true"' in home.text
    assert 'id="pwModalInput" type="password" class="pw-modal-input" placeholder="Enter PDF password…" autocomplete="off" data-clarity-mask="true"' in home.text

    redir_www = client.get("/", headers={"host": "www.verifysignature.in"}, follow_redirects=False)
    assert redir_www.status_code == 301
    assert redir_www.headers["location"] == "https://verifysignature.in/"

    redir_http = client.get(
        "/blog?src=test",
        headers={"host": "verifysignature.in", "cf-visitor": '{"scheme":"http"}'},
        follow_redirects=False,
    )
    assert redir_http.status_code == 301
    assert redir_http.headers["location"] == "https://verifysignature.in/blog?src=test"

    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["roots_loaded"] >= 2

    roots = client.get("/api/roots").json()
    assert any(r["common_name"] == "CCA India 2022" for r in roots["roots"])

    unsigned = _make_blank_pdf("Plain PDF")
    resp = client.post(
        "/api/validate",
        files={"file": ("plain.pdf", unsigned, "application/pdf")},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "unsigned"

    dl_resp = client.post(
        "/api/display-copy",
        files={"file": ("plain.pdf", unsigned, "application/pdf")},
    )
    assert dl_resp.status_code == 400

    issuers_html = client.get("/issuers")
    assert issuers_html.status_code == 200
    assert '<meta property="og:site_name" content="VerifySignature" />' in issuers_html.text
    assert "100md4whjzv" in issuers_html.text
    assert "Who signs" in issuers_html.text

    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "https://verifysignature.in/sitemap.xml" in robots.text

    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "https://verifysignature.in/" in sitemap.text
    assert "https://verifysignature.in/issuers" in sitemap.text
    for slug in (
        "/validate-aadhaar-signature-online-free",
        "/how-it-works",
        "/cca-roots",
        "/blog",
        "/blog/how-to-verify-signature-in-aadhaar",
        "/blog/how-to-verify-signature-in-pdf",
        "/blog/fix-validity-unknown-adobe-acrobat",
        "/about",
        "/privacy-policy",
        "/terms",
        "/disclaimer",
        "/contact",
    ):
        assert f"https://verifysignature.in{slug}" in sitemap.text
        page_resp = client.get(slug)
        assert page_resp.status_code == 200
        assert f'href="https://verifysignature.in{slug}"' in page_resp.text
        assert '<meta property="og:site_name" content="VerifySignature" />' in page_resp.text
        assert "BreadcrumbList" in page_resp.text
        assert "G-DNVR089S15" in page_resp.text
        assert "100md4whjzv" in page_resp.text
        assert "Privacy Policy" in page_resp.text
        assert "support@verifysignature.in" in page_resp.text

    roots_json = client.get("/api/roots")
    assert roots_json.status_code == 200
    r_data = roots_json.json()
    assert len(r_data["roots"]) >= 7
    assert r_data["intermediates_count"] >= 50
    assert any("2022" in r["common_name"] for r in r_data["roots"])
    assert len(r_data["intermediate_cas"]) >= 5

    aadhaar_resp = client.get("/validate-aadhaar-signature-online-free")
    assert "<title>Validate Aadhaar Signature Online Free - VerifySignature</title>" in aadhaar_resp.text
    assert 'id="resultStudio" class="result-studio hidden" aria-live="polite" data-clarity-mask="true"' in aadhaar_resp.text
    assert 'id="pwModalFilePill" class="pw-file-pill" data-clarity-mask="true"' in aadhaar_resp.text
    assert "FAQPage" in aadhaar_resp.text
    assert "infographic-aadhaar-signature-anatomy.svg" in aadhaar_resp.text

    privacy_resp = client.get("/privacy-policy")
    assert "Google Analytics" in privacy_resp.text
    assert "Microsoft Clarity" in privacy_resp.text
    assert "https://www.microsoft.com/privacy/privacystatement" in privacy_resp.text

    for asset in (
        "/static/images/aadhaar-signature-before-masked.png",
        "/static/images/aadhaar-signature-after-masked.png",
        "/static/images/aadhaar-signature-before-zoom.png",
        "/static/images/aadhaar-signature-after-zoom.png",
        "/static/images/infographic-aadhaar-signature-anatomy.svg",
        "/static/images/infographic-aadhaar-verify-flow.svg",
        "/static/images/infographic-pdf-signature-anatomy.svg",
        "/static/images/infographic-validity-unknown-fix.svg",
        "/static/images/infographic-ram-validation-architecture.svg",
        "/static/images/live-hero-verify.png",
        "/static/images/live-issuers-directory.png",
        "/static/images/live-result-studio.png",
    ):
        assert client.get(asset).status_code == 200

    assert client.get("/favicon.ico").status_code == 200
    assert client.get("/static/images/favicon.svg").status_code == 200

    issuers_json = client.get("/api/issuers")
    assert issuers_json.status_code == 200
    payload = issuers_json.json()
    assert payload["total_issuers"] >= 40
    assert any(i["id"] == "uidai" for i in payload["issuers"])
    assert any(i["id"] == "jk_serviceplus" for i in payload["issuers"])

    # Validate UIDAI-named signed PDF through API -> recognized_issuer matched
    signer, _ = _build_test_pki(tmp_path)
    signed_uidai = _sign_pdf(_make_blank_pdf("Aadhaar"), signer, visible=True)
    val_resp = client.post(
        "/api/validate",
        files={"file": ("aadhaar.pdf", signed_uidai, "application/pdf")},
    )
    assert val_resp.status_code == 200
    assert val_resp.json()["recognized_issuer"]["id"] == "uidai"


def test_issuer_matcher_and_stats(tmp_path: Path):
    assert match_issuer(signer_name="DS UNIQUE IDENTIFICATION AUTHORITY OF INDIA").id == "uidai"
    assert match_issuer(signer_org="Goods and Services Tax Network").id == "gstn"
    assert match_issuer(signer_org="Employees Provident Fund Organisation EPFO").id == "epfo"
    assert match_issuer(signer_org="Jammu and Kashmir ServicePlus").id == "jk_serviceplus"
    assert match_issuer(signer_org="Bihar RTPS ServiceOnline").id == "br_rtps"
    assert match_issuer(signer_name="Some Random Individual") is None

    db_file = tmp_path / "stats.db"
    store = IssuerStatsStore(db_path=db_file)
    store.record("uidai", passed=True)
    store.record("uidai", passed=False)
    stats = store.get_all()
    assert stats["uidai"] == {"checked": 2, "passed": 1}

    # Memory fallback works with db_path=None
    mem_store = IssuerStatsStore(db_path=None)
    mem_store.record("gstn", passed=True)
    assert mem_store.get_all()["gstn"] == {"checked": 1, "passed": 1}


def test_preview_endpoint(tmp_path: Path, monkeypatch):
    client = TestClient(app)
    unsigned = _make_blank_pdf("Unsigned Preview")
    bad_resp = client.post(
        "/api/preview",
        files={"file": ("unsigned.pdf", unsigned, "application/pdf")},
        data={"page": "0"},
    )
    assert bad_resp.status_code == 400

    signer, root_asn1 = _build_test_pki(tmp_path)
    signed_pdf = _sign_pdf(_make_blank_pdf("Trusted Preview"), signer, visible=True)
    monkeypatch.setattr(
        main_module.trust_store,
        "roots",
        [*main_module.trust_store.roots, root_asn1],
    )

    ok_resp = client.post(
        "/api/preview",
        files={"file": ("signed.pdf", signed_pdf, "application/pdf")},
        data={"page": "0"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.headers.get("cache-control") == "no-store"
    payload = ok_resp.json()
    assert payload["page"] == 0
    assert payload["page_count"] == 1
    assert payload["image_data_url"].startswith("data:image/png;base64,")
