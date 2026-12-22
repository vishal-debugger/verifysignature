"""Cryptographic PDF digital signature validator backed by India's CCA trust hierarchy."""

from __future__ import annotations

import hashlib
import io
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pymupdf as fitz
from asn1crypto import x509 as asn1_x509
from cryptography import x509 as crypto_x509
from pyhanko.keys import load_cert_from_pemder
from pyhanko.pdf_utils.crypt.api import AuthStatus
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import async_validate_pdf_signature
from pyhanko.sign.validation.settings import KeyUsageConstraints
from pyhanko_certvalidator import ValidationContext

logger = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_CERTS_DIR = Path(__file__).resolve().parent / "certs"


@dataclass
class RootCertInfo:
    common_name: str
    organization: str
    valid_from: str
    valid_to: str
    sha256: str
    is_active_2022: bool


@dataclass
class ChainCertInfo:
    common_name: str
    organization: str
    valid_from: str
    valid_to: str


@dataclass
class SignatureWidgetRect:
    page_index: int
    rect: list[float]  # [x0, y0, x1, y1] in PyMuPDF coordinates (top-left origin)


@dataclass
class SignatureDetail:
    field_name: str
    status: str  # "valid" | "valid_at_signing_time" | "tampered" | "untrusted" | "invalid"
    intact: bool
    trusted: bool
    valid: bool
    valid_at_signing_time: bool
    coverage: str | None
    modification_level: str | None
    docmdp_ok: bool | None
    signer_name: str
    signer_org: str | None
    signer_serial: str | None
    issuer_name: str
    root_name: str | None
    cert_valid_from: str | None
    cert_valid_to: str | None
    cert_sha256: str | None
    signing_time_utc: str | None
    signing_time_ist: str | None
    timestamp_valid: bool | None
    hash_algorithm: str | None
    signature_mechanism: str | None
    trust_problem: str | None
    summary_message: str
    chain: list[ChainCertInfo] = field(default_factory=list)
    widgets: list[SignatureWidgetRect] = field(default_factory=list)


@dataclass
class ValidationReport:
    filename: str
    status: str  # "valid" | "valid_expired_cert" | "invalid" | "unsigned" | "password_required" | "error"
    message: str
    page_count: int = 0
    encrypted: bool = False
    password_wrong: bool = False
    signature_count: int = 0
    can_generate_display_copy: bool = False
    roots_checked: list[str] = field(default_factory=list)
    signatures: list[SignatureDetail] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _format_name_attr(name_obj: asn1_x509.Name, key: str) -> str | None:
    native = name_obj.native
    val = native.get(key)
    if isinstance(val, list):
        return ", ".join(str(v) for v in val if v) or None
    return str(val) if val else None


def _cert_cn(cert: asn1_x509.Certificate) -> str:
    return (
        _format_name_attr(cert.subject, "common_name")
        or _format_name_attr(cert.subject, "organization_name")
        or cert.subject.human_friendly
    )


def _cert_org(cert: asn1_x509.Certificate) -> str | None:
    return _format_name_attr(cert.subject, "organization_name")


def _to_ist_string(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime("%d %b %Y, %I:%M:%S %p IST")


class CCATrustStore:
    """Loads and caches India CCA root and intermediate certificates."""

    def __init__(self, certs_dir: Path | None = None) -> None:
        self.certs_dir = certs_dir or DEFAULT_CERTS_DIR
        self.roots: list[asn1_x509.Certificate] = []
        self.intermediates: list[asn1_x509.Certificate] = []
        self.root_infos: list[RootCertInfo] = []
        self.reload()

    def reload(self) -> None:
        self.roots = []
        self.intermediates = []
        self.root_infos = []

        roots_dir = self.certs_dir / "roots"
        inter_dir = self.certs_dir / "intermediates"

        if roots_dir.exists():
            for pem_path in sorted(roots_dir.glob("*.pem")):
                try:
                    asn1_cert = load_cert_from_pemder(str(pem_path))
                    crypto_cert = crypto_x509.load_pem_x509_certificate(pem_path.read_bytes())
                    self.roots.append(asn1_cert)
                    cn = _cert_cn(asn1_cert)
                    self.root_infos.append(
                        RootCertInfo(
                            common_name=cn,
                            organization=_cert_org(asn1_cert) or "India PKI",
                            valid_from=crypto_cert.not_valid_before_utc.date().isoformat(),
                            valid_to=crypto_cert.not_valid_after_utc.date().isoformat(),
                            sha256=hashlib.sha256(asn1_cert.dump()).hexdigest().upper(),
                            is_active_2022="2022" in cn,
                        )
                    )
                except Exception as exc:
                    logger.warning("Failed to load root cert %s: %s", pem_path, exc)

        if inter_dir.exists():
            for pem_path in sorted(inter_dir.glob("*.pem")):
                try:
                    self.intermediates.append(load_cert_from_pemder(str(pem_path)))
                except Exception as exc:
                    logger.warning("Failed to load intermediate cert %s: %s", pem_path, exc)

    def build_context(
        self,
        *,
        moment: datetime | None = None,
        extra_roots: list[asn1_x509.Certificate] | None = None,
        extra_intermediates: list[asn1_x509.Certificate] | None = None,
    ) -> ValidationContext:
        roots = list(self.roots)
        if extra_roots:
            roots.extend(extra_roots)
        others = list(self.intermediates)
        if extra_intermediates:
            others.extend(extra_intermediates)
        return ValidationContext(
            trust_roots=roots,
            other_certs=others,
            moment=moment,
            allow_fetching=False,
            revocation_mode="soft-fail",
        )


def _extract_signature_widgets(
    pdf_bytes: bytes, password: str | None = None
) -> tuple[int, dict[str, list[SignatureWidgetRect]]]:
    """Return page count and signature field widget rectangles using PyMuPDF."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if doc.needs_pass:
            ok = False
            if password is not None:
                ok = bool(doc.authenticate(password))
            if not ok:
                ok = bool(doc.authenticate(""))
            if not ok:
                return 0, {}

        page_count = doc.page_count
        widgets_by_name: dict[str, list[SignatureWidgetRect]] = {}
        for page_idx in range(page_count):
            page = doc[page_idx]
            for widget in page.widgets():
                if widget.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE:
                    fname = widget.field_name or ""
                    r = widget.rect
                    if r.width <= 1.0 or r.height <= 1.0:
                        continue
                    widgets_by_name.setdefault(fname, []).append(
                        SignatureWidgetRect(
                            page_index=page_idx,
                            rect=[float(r.x0), float(r.y0), float(r.x1), float(r.y1)],
                        )
                    )
        return page_count, widgets_by_name
    finally:
        doc.close()


def _extract_chain(validation_path: Any) -> tuple[list[ChainCertInfo], str | None]:
    if validation_path is None:
        return [], None
    chain_items: list[ChainCertInfo] = []
    root_cn: str | None = None
    try:
        # ValidationPath iterates from trust anchor -> intermediates -> leaf or vice versa;
        # use pkix_path or iterate and preserve leaf -> root order.
        certs = list(validation_path)
        for c in certs:
            if isinstance(c, asn1_x509.Certificate):
                tbs = c["tbs_certificate"]
                validity = tbs["validity"]
                nb = validity["not_before"].native
                na = validity["not_after"].native
                chain_items.append(
                    ChainCertInfo(
                        common_name=_cert_cn(c),
                        organization=_cert_org(c) or "",
                        valid_from=nb.date().isoformat() if hasattr(nb, "date") else str(nb),
                        valid_to=na.date().isoformat() if hasattr(na, "date") else str(na),
                    )
                )
        if chain_items:
            # In pyhanko ValidationPath, index 0 is trust anchor (root)
            root_cn = chain_items[0].common_name
            chain_items.reverse()  # present leaf -> intermediate -> root
    except Exception as exc:
        logger.debug("Could not extract validation_path: %s", exc)
    return chain_items, root_cn


def _humanize_trust_problem(problem: Any) -> str | None:
    if problem is None:
        return None
    text = str(problem)
    low = text.lower()
    if "expired" in low or "not_yet_valid" in low or "validity" in low:
        return f"Certificate validity period issue ({text})"
    if "unable to build" in low or "trust" in low or "self-signed" in low or "path" in low:
        return f"Signer certificate does not chain to a trusted CCA India root ({text})"
    return text


async def validate_pdf(
    pdf_bytes: bytes,
    filename: str,
    password: str | None = None,
    trust_store: CCATrustStore | None = None,
    extra_roots: list[asn1_x509.Certificate] | None = None,
) -> ValidationReport:
    """Validate all embedded PDF digital signatures against the CCA India trust store."""
    store = trust_store or CCATrustStore()
    roots_checked = [r.common_name for r in store.root_infos if r.is_active_2022] or [
        r.common_name for r in store.root_infos
    ]

    if not pdf_bytes.lstrip().startswith(b"%PDF"):
        return ValidationReport(
            filename=filename,
            status="error",
            message="The uploaded file does not appear to be a valid PDF document.",
            roots_checked=roots_checked,
        )

    stream = io.BytesIO(pdf_bytes)
    try:
        reader = PdfFileReader(stream, strict=False)
    except Exception as exc:
        return ValidationReport(
            filename=filename,
            status="error",
            message=f"Unable to read PDF structure: {exc}",
            roots_checked=roots_checked,
        )

    encrypted = bool(getattr(reader, "encrypted", False) or getattr(reader, "security_handler", None))
    if encrypted:
        auth_ok = False
        if password is not None:
            res = reader.decrypt(password)
            auth_ok = res.status != AuthStatus.FAILED
            if not auth_ok:
                return ValidationReport(
                    filename=filename,
                    status="password_required",
                    message="Incorrect password for this protected PDF. Please try again.",
                    encrypted=True,
                    password_wrong=True,
                    roots_checked=roots_checked,
                )
        else:
            # Some government PDFs only have an owner password and open with empty user password
            res = reader.decrypt("")
            auth_ok = res.status != AuthStatus.FAILED
            if not auth_ok:
                return ValidationReport(
                    filename=filename,
                    status="password_required",
                    message="This PDF is password-protected (e.g., e-Aadhaar). Enter the password to validate.",
                    encrypted=True,
                    password_wrong=False,
                    roots_checked=roots_checked,
                )

    page_count, widgets_by_name = _extract_signature_widgets(pdf_bytes, password=password)

    try:
        embedded_sigs = list(reader.embedded_signatures)
    except Exception as exc:
        return ValidationReport(
            filename=filename,
            status="error",
            message=f"Failed to inspect PDF signature fields: {exc}",
            page_count=page_count,
            encrypted=encrypted,
            roots_checked=roots_checked,
        )

    if not embedded_sigs:
        return ValidationReport(
            filename=filename,
            status="unsigned",
            message="No digital signatures were found in this PDF.",
            page_count=page_count,
            encrypted=encrypted,
            signature_count=0,
            roots_checked=roots_checked,
        )

    # Allow digital_signature and/or non_repudiation; do not require EKU since many
    # Indian DSCs omit Extended Key Usage or use standard document-signing/empty EKU.
    ku_constraints = KeyUsageConstraints(
        key_usage={"digital_signature", "non_repudiation"},
        explicit_extd_key_usage_required=False,
    )

    sig_details: list[SignatureDetail] = []
    for emb_sig in embedded_sigs:
        fname = str(emb_sig.field_name or "Signature")
        vc = store.build_context(extra_roots=extra_roots)
        try:
            status = await async_validate_pdf_signature(
                emb_sig,
                signer_validation_context=vc,
                key_usage_settings=ku_constraints,
            )
        except Exception as exc:
            signer_cert = getattr(emb_sig, "signer_cert", None)
            sig_details.append(
                SignatureDetail(
                    field_name=fname,
                    status="tampered",
                    intact=False,
                    trusted=False,
                    valid=False,
                    valid_at_signing_time=False,
                    coverage=None,
                    modification_level=None,
                    docmdp_ok=False,
                    signer_name=_cert_cn(signer_cert) if signer_cert else "Unknown Signer",
                    signer_org=_cert_org(signer_cert) if signer_cert else None,
                    signer_serial=format(signer_cert.serial_number, "X") if signer_cert else None,
                    issuer_name=(
                        _format_name_attr(signer_cert.issuer, "common_name")
                        or signer_cert.issuer.human_friendly
                        if signer_cert
                        else "Unknown Issuer"
                    ),
                    root_name=None,
                    cert_valid_from=None,
                    cert_valid_to=None,
                    cert_sha256=(
                        hashlib.sha256(signer_cert.dump()).hexdigest().upper()
                        if signer_cert
                        else None
                    ),
                    signing_time_utc=None,
                    signing_time_ist=None,
                    timestamp_valid=None,
                    hash_algorithm=None,
                    signature_mechanism=None,
                    trust_problem=str(exc),
                    summary_message=f"Signature payload is corrupted or tampered: {exc}",
                    chain=[],
                    widgets=widgets_by_name.get(fname, []),
                )
            )
            continue

        signer_cert: asn1_x509.Certificate | None = status.signing_cert
        signer_name = _cert_cn(signer_cert) if signer_cert else "Unknown Signer"
        signer_org = _cert_org(signer_cert) if signer_cert else None
        signer_serial = (
            format(signer_cert.serial_number, "X") if signer_cert else None
        )
        issuer_name = (
            _format_name_attr(signer_cert.issuer, "common_name")
            or signer_cert.issuer.human_friendly
            if signer_cert
            else "Unknown Issuer"
        )
        cert_sha256 = (
            hashlib.sha256(signer_cert.dump()).hexdigest().upper() if signer_cert else None
        )

        cert_valid_from: str | None = None
        cert_valid_to: str | None = None
        if signer_cert is not None:
            val = signer_cert["tbs_certificate"]["validity"]
            nb = val["not_before"].native
            na = val["not_after"].native
            cert_valid_from = nb.date().isoformat() if hasattr(nb, "date") else str(nb)
            cert_valid_to = na.date().isoformat() if hasattr(na, "date") else str(na)

        signing_dt: datetime | None = status.signer_reported_dt
        if signing_dt is None and status.timestamp_validity is not None:
            signing_dt = getattr(status.timestamp_validity, "timestamp", None)

        signing_time_utc = (
            signing_dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            if signing_dt
            else None
        )
        signing_time_ist = _to_ist_string(signing_dt)

        is_fully_valid = bool(status.bottom_line)
        chain, root_name = _extract_chain(status.validation_path)
        valid_at_signing_time = is_fully_valid
        trust_problem = _humanize_trust_problem(status.trust_problem_indic)

        # If intact, not trusted now, and there is a claimed signing time, check if the
        # cert chained cleanly to CCA at that signing moment (common for older govt PDFs).
        if status.intact and not status.trusted and signing_dt is not None:
            try:
                hist_vc = store.build_context(moment=signing_dt, extra_roots=extra_roots)
                hist_status = await async_validate_pdf_signature(
                    emb_sig,
                    signer_validation_context=hist_vc,
                    key_usage_settings=ku_constraints,
                )
                if hist_status.bottom_line:
                    valid_at_signing_time = True
                    chain, root_name = _extract_chain(hist_status.validation_path)
                    trust_problem = (
                        f"Signer certificate expired on {cert_valid_to}, "
                        "but was valid and trusted under India's CCA hierarchy at the claimed signing time."
                    )
            except Exception as exc:
                logger.debug("Historical signing-time check skipped: %s", exc)

        ts_valid: bool | None = (
            bool(status.timestamp_validity.valid)
            if status.timestamp_validity is not None
            else None
        )

        # Determine clear per-signature status & summary
        if is_fully_valid:
            sig_status = "valid"
            summary = f"Cryptographically intact and trusted under {root_name or 'CCA India'}."
        elif not status.intact or not status.valid:
            sig_status = "tampered"
            summary = "Document integrity check failed — the PDF may have been modified after signing."
        elif valid_at_signing_time:
            sig_status = "valid_at_signing_time"
            summary = (
                f"Document is intact and chained to {root_name or 'CCA India'} at signing time "
                f"(certificate expired on {cert_valid_to})."
            )
        elif not status.trusted:
            sig_status = "untrusted"
            summary = trust_problem or "Signer certificate does not chain to a trusted CCA India root."
        else:
            sig_status = "invalid"
            summary = trust_problem or "Signature validation failed."

        cov_name = status.coverage.name if status.coverage is not None else None
        mod_name = (
            status.modification_level.name
            if getattr(status, "modification_level", None) is not None
            else None
        )

        sig_details.append(
            SignatureDetail(
                field_name=fname,
                status=sig_status,
                intact=bool(status.intact),
                trusted=bool(status.trusted),
                valid=is_fully_valid,
                valid_at_signing_time=valid_at_signing_time,
                coverage=cov_name,
                modification_level=mod_name,
                docmdp_ok=status.docmdp_ok,
                signer_name=signer_name,
                signer_org=signer_org,
                signer_serial=signer_serial,
                issuer_name=issuer_name,
                root_name=root_name,
                cert_valid_from=cert_valid_from,
                cert_valid_to=cert_valid_to,
                cert_sha256=cert_sha256,
                signing_time_utc=signing_time_utc,
                signing_time_ist=signing_time_ist,
                timestamp_valid=ts_valid,
                hash_algorithm=status.md_algorithm,
                signature_mechanism=(
                    str(status.pkcs7_signature_mechanism)
                    if status.pkcs7_signature_mechanism
                    else None
                ),
                trust_problem=trust_problem,
                summary_message=summary,
                chain=chain,
                widgets=widgets_by_name.get(fname, []),
            )
        )

    all_active_valid = all(s.status == "valid" for s in sig_details)
    all_intact_and_chained = all(
        s.intact and (s.valid or s.valid_at_signing_time) for s in sig_details
    )

    if all_active_valid:
        overall_status = "valid"
        overall_msg = (
            f"All {len(sig_details)} digital signature(s) verified against India's CCA trust hierarchy."
        )
        can_display = True
    elif all_intact_and_chained:
        overall_status = "valid_expired_cert"
        overall_msg = (
            "Document is cryptographically intact and chained to CCA India at signing time, "
            "though at least one signer certificate has since expired."
        )
        can_display = True
    else:
        overall_status = "invalid"
        overall_msg = "One or more signatures failed integrity or CCA trust verification."
        can_display = False

    return ValidationReport(
        filename=filename,
        status=overall_status,
        message=overall_msg,
        page_count=page_count,
        encrypted=encrypted,
        signature_count=len(sig_details),
        can_generate_display_copy=can_display,
        roots_checked=roots_checked,
        signatures=sig_details,
    )
