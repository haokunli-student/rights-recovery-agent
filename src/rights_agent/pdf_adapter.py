"""Optional PDF text extraction adapter compatible with pypdf, with automatic OCR fallback for image-only PDFs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, List, Optional

from .ocr_adapter import OcrDependencyError, extract_text_from_image_bytes


class PdfDependencyError(RuntimeError):
    """Raised when PDF extraction is requested without the optional `pypdf` package."""


def extract_text_from_pdf(
    pdf_path: str | Path,
    reader_cls: Optional[Any] = None,
    *,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
) -> str:
    """Extract plain text from a PDF invoice, receipt, or itinerary using pypdf.

    If the PDF has no embedded text layer (e.g. a phone screenshot saved as PDF),
    automatically extracts embedded page images and runs local offline OCR.
    """
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF file not found: {path}")

    if reader_cls is None:
        try:
            from pypdf import PdfReader  # type: ignore[import-not-found]
        except ImportError as exc:
            raise PdfDependencyError(
                "Optional dependency `pypdf` is required to extract text from PDF files. "
                "Install it with: pip install -e '.[pdf]'"
            ) from exc
        reader_cls = PdfReader

    reader = reader_cls(str(path))
    pages = getattr(reader, "pages", [])
    chunks: List[str] = []
    for page in pages:
        extracted = page.extract_text() or ""
        cleaned = extracted.strip()
        if cleaned:
            chunks.append(cleaned)

    if chunks:
        return "\n\n".join(chunks)

    # Fallback: image-only / scanned PDF -> extract embedded images and run local OCR
    embedded_images: List[bytes] = []
    for page in pages:
        page_images = getattr(page, "images", None)
        if not page_images:
            continue
        for img_obj in page_images:
            data = getattr(img_obj, "data", None)
            if isinstance(data, (bytes, bytearray)) and data:
                embedded_images.append(bytes(data))

    if embedded_images:
        ocr_chunks: List[str] = []
        for img_bytes in embedded_images:
            text = extract_text_from_image_bytes(img_bytes, ocr_fn=ocr_fn)
            if text:
                ocr_chunks.append(text)
        if ocr_chunks:
            return "\n\n".join(ocr_chunks)

    raise OcrDependencyError(
        "该 PDF 为纯图片/截图扫描件（无内嵌文字层），未能提取到文字。"
        "请安装本地 OCR 引擎 `pip install -e \".[pdf,ocr]\"`，或直接上传 JPG/PNG 原图。"
    )
