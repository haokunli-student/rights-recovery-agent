"""Pluggable ingestion & verification adapters: Multimodal OCR/Vision, Read-Only IMAP, and Live Status/Price Verification."""

from __future__ import annotations

import email
import imaplib
from email.header import decode_header
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .models import VerificationResult, VoucherRecord
from .parser import parse_voucher_text


class MultimodalVoucherAdapter:
    """Adapter for extracting VoucherRecords from screenshots or complex PDFs via a pluggable Vision/OCR callable."""

    def __init__(self, vision_ocr_fn: Optional[Callable[[bytes, str], str]] = None) -> None:
        self.vision_ocr_fn = vision_ocr_fn

    def parse_media_bytes(
        self,
        data: bytes,
        filename: str,
        *,
        voucher_id: Optional[str] = None,
    ) -> VoucherRecord:
        if self.vision_ocr_fn is None:
            raise RuntimeError(
                "No vision/OCR backend configured. Pass a `vision_ocr_fn(data, filename) -> str` "
                "callable (e.g., backed by Gemini Vision, OpenAI Vision, or local PaddleOCR/Tesseract)."
            )
        extracted_text = self.vision_ocr_fn(data, filename)
        if not extracted_text.strip():
            raise ValueError(f"Vision/OCR backend returned empty text for {filename}")
        vid = voucher_id or Path(filename).stem.upper()
        return parse_voucher_text(extracted_text, voucher_id=vid)


def _decode_mime_header(raw_val: str) -> str:
    parts = decode_header(raw_val or "")
    decoded: List[str] = []
    for chunk, encoding in parts:
        if isinstance(chunk, bytes):
            decoded.append(chunk.decode(encoding or "utf-8", errors="replace"))
        else:
            decoded.append(str(chunk))
    return "".join(decoded)


def _extract_email_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        chunks = []
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition", "")):
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    chunks.append(payload.decode(charset, errors="replace"))
        return "\n".join(chunks)
    payload = msg.get_payload(decode=True)
    if not payload:
        return ""
    charset = msg.get_content_charset() or "utf-8"
    return payload.decode(charset, errors="replace")


class ImapVoucherScanner:
    """Read-only IMAP inbox scanner for local receipt, e-ticket, and invoice discovery."""

    DEFAULT_KEYWORDS = (
        "flight",
        "airline",
        "sncf",
        "tgv",
        "eurostar",
        "invoice",
        "receipt",
        "warranty",
        "subscription",
        "trial",
        "订单",
        "发票",
        "航班",
        "车票",
    )

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        *,
        port: int = 993,
        imap_factory: Optional[Callable[[str, int], Any]] = None,
    ) -> None:
        self.host = host
        self.username = username
        self.password = password
        self.port = port
        self.imap_factory = imap_factory or imaplib.IMAP4_SSL

    def scan_mailbox(
        self,
        *,
        mailbox: str = "INBOX",
        limit: int = 20,
        keywords: Optional[Tuple[str, ...]] = None,
    ) -> List[VoucherRecord]:
        """Connect in READ-ONLY mode (`readonly=True`), filter matching emails, and parse VoucherRecords."""
        kw = tuple(k.lower() for k in (keywords or self.DEFAULT_KEYWORDS))
        client = self.imap_factory(self.host, self.port)
        records: List[VoucherRecord] = []
        try:
            client.login(self.username, self.password)
            client.select(mailbox, readonly=True)
            status, data = client.search(None, "ALL")
            if status != "OK" or not data or not data[0]:
                return []

            msg_ids = data[0].split()[-limit:]
            for idx, msg_id in enumerate(msg_ids, start=1):
                f_status, msg_data = client.fetch(msg_id, "(RFC822)")
                if f_status != "OK" or not msg_data:
                    continue
                raw_bytes = None
                for item in msg_data:
                    if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                        raw_bytes = item[1]
                        break
                if raw_bytes is None:
                    continue
                msg = email.message_from_bytes(raw_bytes)
                subject = _decode_mime_header(msg.get("Subject", ""))
                body = _extract_email_body(msg)
                combined = f"{subject}\n{body}"
                if any(word in combined.lower() for word in kw):
                    records.append(parse_voucher_text(combined, voucher_id=f"IMAP-{idx:03d}"))
        finally:
            try:
                client.logout()
            except Exception:
                pass
        return records


class LiveVerificationService:
    """Pluggable delay & e-commerce price verification layer with clean offline fallback."""

    def __init__(
        self,
        *,
        delay_lookup_fn: Optional[Callable[[VoucherRecord], Optional[int]]] = None,
        price_lookup_fn: Optional[Callable[[VoucherRecord], Optional[float]]] = None,
    ) -> None:
        self.delay_lookup_fn = delay_lookup_fn
        self.price_lookup_fn = price_lookup_fn

    def verify_and_enrich(self, record: VoucherRecord) -> VerificationResult:
        """Enrich a VoucherRecord in-place if a live delay or price provider returns updated data."""
        cat = record.category.lower()

        if cat in ("flight", "rail") and self.delay_lookup_fn is not None:
            delay_min = self.delay_lookup_fn(record)
            if delay_min is not None:
                record.metadata["delay_minutes"] = int(delay_min)
                return VerificationResult(
                    voucher_id=record.voucher_id,
                    source="delay_lookup_provider",
                    verified=True,
                    updated_fields={"delay_minutes": int(delay_min)},
                    note=f"Updated delay_minutes to {int(delay_min)} from live provider.",
                )

        if cat == "ecommerce" and self.price_lookup_fn is not None:
            current_price = self.price_lookup_fn(record)
            if current_price is not None:
                record.metadata["current_price"] = float(current_price)
                return VerificationResult(
                    voucher_id=record.voucher_id,
                    source="price_lookup_provider",
                    verified=True,
                    updated_fields={"current_price": float(current_price)},
                    note=f"Updated current_price to {float(current_price):.2f} from live provider.",
                )

        return VerificationResult(
            voucher_id=record.voucher_id,
            source="offline_passthrough",
            verified=False,
            updated_fields={},
            note="No live provider configured for this category; using local voucher metadata.",
        )
