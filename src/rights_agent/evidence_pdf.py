"""Zero-dependency pure-Python PDF 1.4 evidence binder generator."""

from __future__ import annotations

import textwrap
from typing import List, Optional

from .models import ClaimPacket, EligibilityAssessment, EscalationLetter, VoucherRecord


def _pdf_escape(text: str) -> str:
    # Transliterate/sanitize to Latin-1 safe bytes for standard Helvetica Type1 font
    safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_lines(lines: List[str], width: int = 86) -> List[str]:
    wrapped: List[str] = []
    for raw in lines:
        if not raw.strip():
            wrapped.append("")
            continue
        for seg in textwrap.wrap(raw, width=width, replace_whitespace=False):
            wrapped.append(seg)
    return wrapped


def _render_simple_pdf(title: str, body_lines: List[str]) -> bytes:
    """Build a valid multi-page PDF 1.4 document using standard Helvetica font."""
    lines_per_page = 46
    wrapped = _wrap_lines(body_lines, width=86)
    pages_content = [
        wrapped[i : i + lines_per_page]
        for i in range(0, max(1, len(wrapped)), lines_per_page)
    ]

    objects: List[bytes] = []

    # 1: Catalog, 2: Pages, 3: Font (Helvetica)
    # Page objects start at index 4 (2 objects per page: Page + Content stream)
    num_pages = len(pages_content)
    page_obj_ids = [4 + idx * 2 for idx in range(num_pages)]

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {num_pages} >>\nendobj\n".encode("ascii")
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )

    for page_idx, page_lines in enumerate(pages_content):
        page_id = 4 + page_idx * 2
        content_id = page_id + 1

        stream_cmds = [
            "BT",
            "/F1 11 Tf",
            "50 780 Td",
            "15 TL",
            f"({_pdf_escape(title)}  [Page {page_idx + 1}/{num_pages}]) Tj",
            "T*",
            "(/------------------------------------------------------------------------------/) Tj"
            if False
            else f"({_pdf_escape('-' * 78)}) Tj",
            "T*",
            "/F1 9.5 Tf",
            "14 TL",
        ]
        for line in page_lines:
            stream_cmds.append(f"({_pdf_escape(line)}) Tj")
            stream_cmds.append("T*")
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1", errors="replace")

        page_obj = (
            f"{page_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>\n"
            f"endobj\n"
        ).encode("ascii")
        content_obj = (
            f"{content_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )
        objects.append(page_obj)
        objects.append(content_obj)

    header = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    offsets: List[int] = []
    body = bytearray(header)
    for obj in objects:
        offsets.append(len(body))
        body.extend(obj)

    xref_pos = len(body)
    body.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    body.extend(b"0000000000 65535 f \n")
    for off in offsets:
        body.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode("ascii")
    body.extend(trailer)
    return bytes(body)


def build_evidence_binder_pdf(
    record: VoucherRecord,
    assessment: EligibilityAssessment,
    packet: ClaimPacket,
    *,
    escalation: Optional[EscalationLetter] = None,
) -> bytes:
    """Compile a claim packet, voucher record, and evidence checklist into a standalone PDF binder."""
    lines = [
        f"VOUCHER ID : {record.voucher_id}",
        f"PROVIDER   : {record.provider}",
        f"ITEM       : {record.item_name}",
        f"EVENT DATE : {record.event_date}",
        f"RULE       : {assessment.rule_code} ({assessment.rule_name})",
        f"EST. CLAIM : {assessment.currency} {assessment.estimated_recovery:.2f}",
        f"DEADLINE   : {assessment.deadline_date or 'N/A'}",
        f"GUARDRAIL  : approval_required={packet.approval_required}, approved={packet.approved}",
        "",
        "=== 1. CLAIM LETTER DRAFT ===",
        f"Subject: {packet.subject}",
        "",
    ]
    lines.extend(packet.body_markdown.splitlines())
    lines.extend(["", "=== 2. REQUIRED EVIDENCE CHECKLIST ==="])
    for idx, item in enumerate(packet.attachments_checklist, start=1):
        lines.append(f"[ ] {idx}. {item}")

    lines.extend(["", "=== 3. STRUCTURED VOUCHER METADATA ==="])
    for k, v in sorted(record.metadata.items()):
        lines.append(f"- {k}: {v}")

    if escalation is not None:
        lines.extend(
            [
                "",
                "=== 4. ESCALATION COMPLAINT DRAFT ===",
                f"Authority: {escalation.authority}",
                f"Portal   : {escalation.channel_hint}",
                f"Subject  : {escalation.subject}",
                "",
            ]
        )
        lines.extend(escalation.body_markdown.splitlines())

    return _render_simple_pdf(f"Rights Recovery Evidence Binder - {record.voucher_id}", lines)
