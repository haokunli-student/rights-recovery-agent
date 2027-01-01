"""PDF & UTF-8 printable HTML evidence binder generators with CJK support and real PDF attachment merging.

- If optional `reportlab` is installed (`pip install -e ".[pdf-cjk]"`), PDF binders render Chinese
  natively using `STSong-Light` CID font.
- If optional `pypdf` is installed (`pip install -e ".[pdf]"`), `merge_evidence_binder_pdf()`
  physically appends the user's original PDF receipts/tickets behind the claim letter into one
  submission-ready PDF binder.
"""

from __future__ import annotations

import html
import io
import re
import textwrap
from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence

from .models import ClaimPacket, EligibilityAssessment, EscalationLetter, VoucherRecord

_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def contains_cjk(text: str) -> bool:
    """Return True if text contains CJK / Chinese characters."""
    return bool(_CJK_RE.search(text))


def has_reportlab_cjk_support() -> bool:
    """Return True if optional `reportlab` is importable for native CJK PDF rendering."""
    try:
        import reportlab  # type: ignore[import-not-found]  # noqa: F401

        return True
    except ImportError:
        return False


def _pdf_escape(text: str) -> str:
    safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap_cjk_aware(lines: List[str], max_units: int = 80) -> List[str]:
    wrapped: List[str] = []
    for raw in lines:
        if not raw.strip():
            wrapped.append("")
            continue
        buf: List[str] = []
        width = 0
        for ch in raw:
            ch_w = 2 if ord(ch) > 127 else 1
            if width + ch_w > max_units and buf:
                wrapped.append("".join(buf))
                buf = [ch]
                width = ch_w
            else:
                buf.append(ch)
                width += ch_w
        if buf:
            wrapped.append("".join(buf))
    return wrapped


def _wrap_ascii_lines(lines: List[str], width: int = 86) -> List[str]:
    wrapped: List[str] = []
    for raw in lines:
        if not raw.strip():
            wrapped.append("")
            continue
        for seg in textwrap.wrap(raw, width=width, replace_whitespace=False):
            wrapped.append(seg)
    return wrapped


def _render_simple_pdf(title: str, body_lines: List[str]) -> bytes:
    """Build a valid multi-page PDF 1.4 document using standard Helvetica font (zero dependencies)."""
    lines_per_page = 46
    wrapped = _wrap_ascii_lines(body_lines, width=86)
    pages_content = [
        wrapped[i : i + lines_per_page]
        for i in range(0, max(1, len(wrapped)), lines_per_page)
    ]

    objects: List[bytes] = []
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
            f"({_pdf_escape('-' * 78)}) Tj",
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


def render_pdf_with_reportlab(title: str, body_lines: List[str]) -> bytes:
    """Render a multi-page UTF-8/CJK-capable PDF using ReportLab's built-in STSong-Light CID font."""
    from reportlab.lib.pagesizes import A4  # type: ignore[import-not-found]
    from reportlab.pdfbase import pdfmetrics  # type: ignore[import-not-found]
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont  # type: ignore[import-not-found]
    from reportlab.pdfgen import canvas  # type: ignore[import-not-found]

    font_name = "STSong-Light"
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _page_w, page_h = A4

    wrapped = _wrap_cjk_aware(body_lines, max_units=76)
    lines_per_page = 44
    pages = [
        wrapped[i : i + lines_per_page]
        for i in range(0, max(1, len(wrapped)), lines_per_page)
    ]

    for page_idx, page_lines in enumerate(pages, start=1):
        y = page_h - 48
        c.setFont(font_name, 12)
        c.drawString(44, y, f"{title}  [{page_idx}/{len(pages)}]")
        y -= 14
        c.setLineWidth(0.5)
        c.line(44, y, _page_w - 44, y)
        y -= 18

        c.setFont(font_name, 10)
        for line in page_lines:
            c.drawString(44, y, line)
            y -= 15
        c.showPage()

    c.save()
    return buf.getvalue()


def _collect_binder_lines(
    record: VoucherRecord,
    assessment: EligibilityAssessment,
    packet: ClaimPacket,
    escalation: Optional[EscalationLetter] = None,
) -> List[str]:
    lines = [
        f"VOUCHER ID : {record.voucher_id}",
        f"PROVIDER   : {record.provider}",
        f"ITEM       : {record.item_name}",
        f"EVENT DATE : {record.event_date}",
        f"RULE       : {assessment.rule_code} ({assessment.rule_name})",
        f"EST. CLAIM : {assessment.currency} {assessment.estimated_recovery:.2f}",
        f"DEADLINE   : {assessment.deadline_date or 'N/A'}",
        f"LANGUAGE   : {packet.language.upper()}",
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
    return lines


def build_evidence_binder_html(
    record: VoucherRecord,
    assessment: EligibilityAssessment,
    packet: ClaimPacket,
    *,
    escalation: Optional[EscalationLetter] = None,
) -> str:
    """Build a self-contained, print-ready UTF-8 HTML evidence binder with lossless CJK rendering."""
    is_zh = packet.language == "zh" or contains_cjk(packet.subject + packet.body_markdown)
    title = (
        f"权益维权证据合订本 — {record.voucher_id}"
        if is_zh
        else f"Rights Recovery Evidence Binder — {record.voucher_id}"
    )

    esc_block = ""
    if escalation is not None:
        esc_block = f"""
        <section class="card">
          <h2>{'4. 监管升级投诉草稿' if is_zh else '4. Regulatory Escalation Draft'}</h2>
          <p><strong>{'受理机构' if is_zh else 'Authority'}:</strong> {html.escape(escalation.authority)}</p>
          <p><strong>{'提交渠道' if is_zh else 'Portal'}:</strong> {html.escape(escalation.channel_hint)}</p>
          <p><strong>{'标题' if is_zh else 'Subject'}:</strong> {html.escape(escalation.subject)}</p>
          <pre>{html.escape(escalation.body_markdown)}</pre>
        </section>
        """

    checklist_items = "".join(
        f"<li><label><input type='checkbox' /> {html.escape(item)}</label></li>"
        for item in packet.attachments_checklist
    )
    meta_rows = "".join(
        f"<tr><th>{html.escape(str(k))}</th><td>{html.escape(str(v))}</td></tr>"
        for k, v in sorted(record.metadata.items())
    )

    return f"""<!DOCTYPE html>
<html lang="{'zh-CN' if is_zh else 'en'}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(title)}</title>
  <style>
    body {{
      font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: #1f2937;
      background: #f9fafb;
      margin: 0;
      padding: 24px;
      line-height: 1.65;
    }}
    .container {{
      max-width: 860px;
      margin: 0 auto;
      background: #ffffff;
      padding: 32px;
      border-radius: 10px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
    }}
    h1 {{ font-size: 22px; margin-top: 0; border-bottom: 2px solid #111827; padding-bottom: 10px; }}
    h2 {{ font-size: 16px; color: #111827; margin-top: 24px; border-left: 4px solid #183D30; padding-left: 10px; }}
    table {{ width: 100%; border-collapse: collapse; margin: 12px 0; font-size: 14px; }}
    th, td {{ border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; }}
    th {{ background: #f3f4f6; width: 28%; }}
    pre {{
      white-space: pre-wrap;
      word-break: break-word;
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 6px;
      padding: 16px;
      font-family: inherit;
      font-size: 14px;
    }}
    ul.checklist {{ list-style: none; padding-left: 0; }}
    ul.checklist li {{ margin: 6px 0; }}
    .guardrail {{
      background: #fffbeb;
      border: 1px solid #f59e0b;
      color: #92400e;
      padding: 10px 14px;
      border-radius: 6px;
      font-size: 13px;
      margin-bottom: 16px;
    }}
    @media print {{
      body {{ background: #ffffff; padding: 0; }}
      .container {{ box-shadow: none; padding: 0; max-width: 100%; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    <h1>{html.escape(title)}</h1>
    <div class="guardrail">
      {'人工审批护栏：approval_required=' + str(packet.approval_required) + '，approved=' + str(packet.approved) + '。请在浏览器中使用“打印 → 另存为 PDF”或核对信息后再正式提交。' if is_zh else 'Guardrail: approval_required=' + str(packet.approval_required) + ', approved=' + str(packet.approved) + '. Use Browser Print -> Save as PDF after verifying personal details.'}
    </div>
    <table>
      <tr><th>{'凭证编号' if is_zh else 'Voucher ID'}</th><td>{html.escape(record.voucher_id)}</td></tr>
      <tr><th>{'服务商 / 平台' if is_zh else 'Provider'}</th><td>{html.escape(record.provider)}</td></tr>
      <tr><th>{'商品 / 行程' if is_zh else 'Item / Journey'}</th><td>{html.escape(record.item_name)}</td></tr>
      <tr><th>{'发生 / 购买日期' if is_zh else 'Event Date'}</th><td>{html.escape(record.event_date)}</td></tr>
      <tr><th>{'命中规则' if is_zh else 'Rule'}</th><td>{html.escape(assessment.rule_code)} — {html.escape(assessment.rule_name)}</td></tr>
      <tr><th>{'预计可追回金额' if is_zh else 'Estimated Claim'}</th><td><strong>{html.escape(assessment.currency)} {assessment.estimated_recovery:.2f}</strong></td></tr>
      <tr><th>{'截止日期' if is_zh else 'Deadline'}</th><td>{html.escape(assessment.deadline_date or 'N/A')}</td></tr>
    </table>

    <section class="card">
      <h2>{'1. 索赔函 / 客服话术草稿' if is_zh else '1. Claim Letter Draft'}</h2>
      <p><strong>{'标题' if is_zh else 'Subject'}:</strong> {html.escape(packet.subject)}</p>
      <pre>{html.escape(packet.body_markdown)}</pre>
    </section>

    <section class="card">
      <h2>{'2. 提交前证据核对清单' if is_zh else '2. Required Evidence Checklist'}</h2>
      <ul class="checklist">{checklist_items}</ul>
    </section>

    <section class="card">
      <h2>{'3. 结构化凭证元数据' if is_zh else '3. Structured Voucher Metadata'}</h2>
      <table>{meta_rows}</table>
    </section>

    {esc_block}
  </div>
</body>
</html>
"""


def build_evidence_binder_pdf(
    record: VoucherRecord,
    assessment: EligibilityAssessment,
    packet: ClaimPacket,
    *,
    escalation: Optional[EscalationLetter] = None,
    prefer_reportlab: bool = True,
    reportlab_renderer: Optional[Callable[[str, List[str]], bytes]] = None,
) -> bytes:
    """Compile a claim packet, voucher record, and evidence checklist into a PDF binder."""
    lines = _collect_binder_lines(record, assessment, packet, escalation=escalation)
    title = f"Rights Recovery Evidence Binder - {record.voucher_id}"

    if prefer_reportlab:
        renderer = reportlab_renderer or render_pdf_with_reportlab
        try:
            return renderer(title, lines)
        except ImportError:
            pass

    full_text = "\n".join(lines)
    if contains_cjk(full_text):
        notice = [
            "[NOTICE] Chinese/CJK characters detected, but optional 'reportlab' is not installed.",
            "Standard PDF Helvetica font cannot render CJK glyphs directly.",
            "Options for full Chinese rendering:",
            "  1) Install CJK PDF support: pip install -e \".[pdf-cjk]\"",
            "  2) Open the companion UTF-8 printable HTML binder (*_binder.html) in any browser and Print -> Save as PDF.",
            "",
        ]
        lines = notice + lines

    return _render_simple_pdf(title, lines)


def merge_evidence_binder_pdf(
    cover_pdf_bytes: bytes,
    attachment_pdfs: Sequence[bytes | str | Path],
    *,
    writer_cls: Optional[Any] = None,
    reader_cls: Optional[Any] = None,
) -> bytes:
    """Physically merge generated claim cover PDF with original PDF receipts/tickets into one PDF binder.

    Requires optional `pypdf` (`pip install -e ".[pdf]"`).
    """
    if not attachment_pdfs:
        return cover_pdf_bytes

    if writer_cls is None or reader_cls is None:
        try:
            from pypdf import PdfReader, PdfWriter  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Optional dependency `pypdf` is required to merge PDF attachments. "
                "Install it with: pip install -e '.[pdf]'"
            ) from exc
        writer_cls = writer_cls or PdfWriter
        reader_cls = reader_cls or PdfReader

    writer = writer_cls()
    for page in reader_cls(io.BytesIO(cover_pdf_bytes)).pages:
        writer.add_page(page)

    for att in attachment_pdfs:
        raw = att if isinstance(att, bytes) else Path(att).read_bytes()
        for page in reader_cls(io.BytesIO(raw)).pages:
            writer.add_page(page)

    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
