"""Pure-Python helpers for the local UIs (upload parsing & ZIP/PDF/HTML export with PDF attachment merging)."""

from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from .evidence_pdf import (
    build_evidence_binder_html,
    build_evidence_binder_pdf,
    merge_evidence_binder_pdf,
)
from .models import AgentRunResult, VoucherRecord
from .parser import SUPPORTED_EXTENSIONS, parse_voucher_text, records_from_dicts
from .pdf_adapter import extract_text_from_pdf


def parse_uploaded_file_bytes(
    filename: str,
    data: bytes,
    *,
    pdf_extractor: Optional[Callable[[Path], str]] = None,
) -> List[VoucherRecord]:
    """Parse an uploaded file's raw bytes (.json, .txt, .md, or .pdf) into VoucherRecords."""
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
        extractor = pdf_extractor or extract_text_from_pdf
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        try:
            extracted_text = extractor(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)
        if not extracted_text.strip():
            raise ValueError(f"No extractable text found in PDF: {filename}")
        return [parse_voucher_text(extracted_text, voucher_id=path.stem.upper())]

    text = data.decode("utf-8", errors="replace")
    return [parse_voucher_text(text, voucher_id=path.stem.upper())]


def build_claims_zip_bytes(
    result: AgentRunResult,
    *,
    include_pdf_binders: bool = True,
    include_html_binders: bool = True,
    attachment_pdfs_by_voucher: Optional[Dict[str, Sequence[bytes]]] = None,
    pdf_merger: Optional[Callable[[bytes, Sequence[bytes]], bytes]] = None,
) -> bytes:
    """Package summary.md, reminders.ics, state.json, claims/*.md, and PDF/HTML evidence binders into a ZIP.

    When `attachment_pdfs_by_voucher` provides original PDF bytes for a voucher_id, the generated
    `claims/<voucher_id>_binder.pdf` automatically appends those original PDFs behind the claim letter.
    """
    record_map = {r.voucher_id: r for r in result.records}
    assess_map = {a.voucher_id: a for a in result.assessments}
    attachments_map = attachment_pdfs_by_voucher or {}
    merger = pdf_merger or merge_evidence_binder_pdf

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("summary.md", result.summary_markdown)
        zf.writestr("reminders.ics", result.ics_content)
        zf.writestr(
            "state.json",
            json.dumps(result.to_dict(), indent=2, ensure_ascii=False),
        )
        for packet in result.claim_packets:
            zf.writestr(
                f"claims/{packet.voucher_id}.md",
                f"# {packet.subject}\n\n{packet.body_markdown}\n",
            )
            if packet.voucher_id in record_map and packet.voucher_id in assess_map:
                rec = record_map[packet.voucher_id]
                assess = assess_map[packet.voucher_id]
                if include_html_binders:
                    html_str = build_evidence_binder_html(rec, assess, packet)
                    zf.writestr(f"claims/{packet.voucher_id}_binder.html", html_str)
                if include_pdf_binders:
                    pdf_bytes = build_evidence_binder_pdf(rec, assess, packet)
                    raw_attachments = list(attachments_map.get(packet.voucher_id, ()))
                    if raw_attachments:
                        try:
                            pdf_bytes = merger(pdf_bytes, raw_attachments)
                        except RuntimeError:
                            # Graceful fallback to cover-only PDF if optional pypdf is unavailable
                            pass
                    zf.writestr(f"claims/{packet.voucher_id}_binder.pdf", pdf_bytes)
    return buf.getvalue()
