"""Pure-Python helpers for the local UIs (upload parsing for PDF/JPG/PNG/TXT/JSON & ZIP/PDF/HTML export)."""

from __future__ import annotations

import io
import json
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .evidence_pdf import (
    build_evidence_binder_html,
    build_evidence_binder_pdf,
    merge_evidence_binder_pdf,
)
from .image_binder import merge_claim_with_media
from .models import AgentRunResult, VoucherRecord
from .privacy import redact_pii
from .ocr_adapter import IMAGE_EXTENSIONS, extract_text_from_image_bytes
from .parser import (SUPPORTED_EXTENSIONS, decode_text_bytes, extract_text_from_eml,
    extract_text_from_html, extract_text_from_xml, parse_voucher_text,
    records_from_csv_text, records_from_dicts, records_from_xlsx_bytes)
from .pdf_adapter import extract_text_from_pdf


def parse_uploaded_file_bytes(
    filename: str,
    data: bytes,
    *,
    pdf_extractor: Optional[Callable[[Path], str]] = None,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
) -> List[VoucherRecord]:
    """Parse an uploaded file's raw bytes (.json, .txt, .md, .pdf, .jpg, .jpeg, .png, .webp)."""
    path = Path(filename)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file type '{suffix or '(none)'}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )

    if suffix == ".json":
        payload = json.loads(data.decode("utf-8"))
        if isinstance(payload, dict) and "vouchers" in payload:
            payload = payload["vouchers"]
        if not isinstance(payload, list):
            raise ValueError(f"Expected JSON list or {{'vouchers': [...]}} in {filename}")
        return records_from_dicts(payload)

    if suffix == ".pdf":
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        try:
            if pdf_extractor is not None:
                extracted_text = pdf_extractor(tmp_path)
            elif ocr_fn is not None:
                extracted_text = extract_text_from_pdf(tmp_path, ocr_fn=ocr_fn)
            else:
                extracted_text = extract_text_from_pdf(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)
        if not extracted_text.strip():
            raise ValueError(f"No extractable text found in PDF: {filename}")
        return [parse_voucher_text(extracted_text, voucher_id=path.stem.upper())]

    if suffix in IMAGE_EXTENSIONS:
        extracted_text = extract_text_from_image_bytes(data, ocr_fn=ocr_fn)
        if not extracted_text.strip():
            raise ValueError(f"No text recognized in image: {filename}")
        return [parse_voucher_text(extracted_text, voucher_id=path.stem.upper())]

    if suffix in (".csv", ".tsv"):
        return records_from_csv_text(decode_text_bytes(data), path.stem.upper())
    if suffix == ".xlsx":
        return records_from_xlsx_bytes(data, path.stem.upper())
    if suffix in (".html", ".htm"):
        return [parse_voucher_text(extract_text_from_html(decode_text_bytes(data)), voucher_id=path.stem.upper())]
    if suffix == ".xml":
        return [parse_voucher_text(extract_text_from_xml(decode_text_bytes(data)), voucher_id=path.stem.upper())]
    if suffix == ".eml":
        return [parse_voucher_text(extract_text_from_eml(data), voucher_id=path.stem.upper())]
    text = decode_text_bytes(data)
    return [parse_voucher_text(text, voucher_id=path.stem.upper())]


def build_claims_zip_bytes(
    result: AgentRunResult,
    *,
    include_pdf_binders: bool = True,
    include_html_binders: bool = True,
    attachment_pdfs_by_voucher: Optional[Dict[str, Sequence[bytes]]] = None,
    attachment_media_by_voucher: Optional[Dict[str, Sequence[Tuple[str, bytes]]]] = None,
    pdf_merger: Optional[Callable[[bytes, Sequence[bytes]], bytes]] = None,
) -> bytes:
    """Package summary.md, reminders.ics, state.json, claims/*.md, and PDF/HTML evidence binders into a ZIP."""
    record_map = {r.voucher_id: r for r in result.records}
    assess_map = {a.voucher_id: a for a in result.assessments}
    attachments_map = attachment_pdfs_by_voucher or {}
    media_map = attachment_media_by_voucher or {}
    merger = pdf_merger or merge_evidence_binder_pdf

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        # Exported artifacts must not leak raw PII from record fields
        # (provider/item may contain phone/ID/card typed by the user).
        zf.writestr("summary.md", redact_pii(result.summary_markdown).redacted_text)
        zf.writestr("reminders.ics", redact_pii(result.ics_content).redacted_text)
        zf.writestr(
            "state.json",
            redact_pii(json.dumps(result.to_dict(), indent=2, ensure_ascii=False)).redacted_text,
        )
        used_names = set()
        for packet in result.claim_packets:
            # Never let a voucher_id traverse out of claims/ in the zip.
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(packet.voucher_id)).strip(".") or "voucher"
            base, n = safe, 2
            while safe in used_names:
                safe = f"{base}_{n}"; n += 1
            used_names.add(safe)
            zf.writestr(
                f"claims/{safe}.md",
                redact_pii(f"# {packet.subject}\n\n{packet.body_markdown}\n").redacted_text,
            )
            if packet.voucher_id in record_map and packet.voucher_id in assess_map:
                _orig = record_map[packet.voucher_id]
                rec = VoucherRecord(
                    voucher_id=_orig.voucher_id, category=_orig.category,
                    provider=redact_pii(str(_orig.provider)).redacted_text,
                    item_name=redact_pii(str(_orig.item_name)).redacted_text,
                    currency=_orig.currency, paid_amount=_orig.paid_amount,
                    event_date=_orig.event_date, metadata=dict(_orig.metadata))
                assess = assess_map[packet.voucher_id]
                if include_html_binders:
                    html_str = build_evidence_binder_html(rec, assess, packet)
                    zf.writestr(f"claims/{safe}_binder.html", html_str)
                if include_pdf_binders:
                    pdf_bytes = build_evidence_binder_pdf(rec, assess, packet)
                    media_attachments = list(media_map.get(packet.voucher_id, ()))
                    raw_attachments = list(attachments_map.get(packet.voucher_id, ()))
                    if media_attachments:
                        try:
                            pdf_bytes, _cnt, _warns = merge_claim_with_media(
                                pdf_bytes,
                                media_attachments,
                                pdf_merger=pdf_merger,
                            )
                        except RuntimeError:
                            pass
                    elif raw_attachments:
                        try:
                            pdf_bytes = merger(pdf_bytes, raw_attachments)
                        except RuntimeError:
                            pass
                    zf.writestr(f"claims/{safe}_binder.pdf", pdf_bytes)
    return buf.getvalue()
