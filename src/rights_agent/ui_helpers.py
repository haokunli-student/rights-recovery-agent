"""Pure-Python helpers for the local Streamlit UI (upload parsing & ZIP export)."""

from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path
from typing import Callable, List, Optional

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


def build_claims_zip_bytes(result: AgentRunResult) -> bytes:
    """Package summary.md, reminders.ics, state.json, and claims/*.md into an in-memory ZIP."""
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
    return buf.getvalue()
