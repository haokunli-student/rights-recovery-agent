"""Convert uploaded JPG/PNG/WEBP screenshots to PDF pages and merge with claim PDF binders."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple

from .evidence_pdf import merge_evidence_binder_pdf
from .ocr_adapter import IMAGE_EXTENSIONS


def image_bytes_to_pdf_bytes(
    image_bytes: bytes,
    *,
    filename: str = "attachment.jpg",
) -> bytes:
    """Convert raw JPG/PNG/WEBP/BMP bytes into a single-page PDF using Pillow (or ReportLab fallback)."""
    try:
        from PIL import Image  # type: ignore[import-not-found]

        img = Image.open(io.BytesIO(image_bytes))
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            alpha = img.split()[-1] if img.mode in ("RGBA", "LA") else None
            bg.paste(img, mask=alpha)
            rgb = bg
        elif img.mode != "RGB":
            rgb = img.convert("RGB")
        else:
            rgb = img

        out = io.BytesIO()
        rgb.save(out, format="PDF", resolution=150.0)
        return out.getvalue()
    except ImportError:
        pass

    try:
        from reportlab.lib.pagesizes import A4  # type: ignore[import-not-found]
        from reportlab.lib.utils import ImageReader  # type: ignore[import-not-found]
        from reportlab.pdfgen import canvas  # type: ignore[import-not-found]

        page_w, page_h = A4
        margin = 36
        img_reader = ImageReader(io.BytesIO(image_bytes))
        iw, ih = img_reader.getSize()
        scale = min((page_w - 2 * margin) / max(1, iw), (page_h - 2 * margin) / max(1, ih))
        draw_w, draw_h = iw * scale, ih * scale

        out = io.BytesIO()
        c = canvas.Canvas(out, pagesize=A4)
        c.drawImage(
            img_reader,
            (page_w - draw_w) / 2,
            (page_h - draw_h) / 2,
            width=draw_w,
            height=draw_h,
            preserveAspectRatio=True,
        )
        c.showPage()
        c.save()
        return out.getvalue()
    except ImportError as exc:
        raise RuntimeError(
            f"Converting image '{filename}' to PDF requires optional `pillow` or `reportlab`. "
            "Install with: pip install -e '.[ocr,pdf-cjk]'"
        ) from exc


def merge_claim_with_media(
    cover_pdf_bytes: bytes,
    attachments: Sequence[Tuple[str, bytes]],
    *,
    pdf_merger: Optional[Callable[[bytes, Sequence[bytes]], bytes]] = None,
    image_to_pdf_fn: Optional[Callable[[bytes], bytes]] = None,
) -> Tuple[bytes, int, List[str]]:
    """Merge a generated claim PDF cover with mixed PDF and JPG/PNG/WEBP screenshot attachments.

    Returns:
        (merged_pdf_bytes, merged_attachment_count, skipped_warnings)
    """
    pdf_pages: List[bytes] = []
    skipped: List[str] = []

    for filename, raw_bytes in attachments:
        suffix = Path(filename).suffix.lower()
        if suffix == ".pdf":
            pdf_pages.append(raw_bytes)
        elif suffix in IMAGE_EXTENSIONS:
            converter = image_to_pdf_fn or (lambda data, fn=filename: image_bytes_to_pdf_bytes(data, filename=fn))
            try:
                pdf_pages.append(converter(raw_bytes))
            except Exception as exc:
                skipped.append(f"{filename}: {exc}")
        else:
            skipped.append(f"{filename}: unsupported attachment type '{suffix}'")

    if not pdf_pages:
        return cover_pdf_bytes, 0, skipped

    merger = pdf_merger or merge_evidence_binder_pdf
    merged = merger(cover_pdf_bytes, pdf_pages)
    return merged, len(pdf_pages), skipped
