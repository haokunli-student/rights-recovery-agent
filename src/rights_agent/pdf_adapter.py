"""Optional PDF text extraction adapter compatible with pypdf."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional


class PdfDependencyError(RuntimeError):
    """Raised when PDF extraction is requested without the optional `pypdf` package."""


def extract_text_from_pdf(
    pdf_path: str | Path,
    reader_cls: Optional[Any] = None,
) -> str:
    """Extract plain text from a PDF invoice, receipt, or itinerary using pypdf.

    Args:
        pdf_path: Path to the local PDF file.
        reader_cls: Optional PdfReader-compatible class (primarily for testing or custom adapters).

    Returns:
        Concatenated text across all non-empty pages.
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
    chunks = []
    for page in pages:
        extracted = page.extract_text() or ""
        cleaned = extracted.strip()
        if cleaned:
            chunks.append(cleaned)
    return "\n\n".join(chunks)
