"""Local offline OCR adapter for JPG/PNG screenshots and scanned/image-only PDFs.

Supports optional `rapidocr-onnxruntime` (recommended for Chinese screenshots like Taobao/JD/12306)
and `pytesseract`, with zero cloud uploads.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Callable, List, Optional

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

_RAPID_OCR_SINGLETON: Any = None


class OcrDependencyError(RuntimeError):
    """Raised when image OCR is needed but no local OCR engine is installed."""


def has_local_ocr_support() -> bool:
    """Return True if rapidocr_onnxruntime or pytesseract is available locally."""
    for mod in ("rapidocr_onnxruntime", "pytesseract"):
        try:
            __import__(mod)
            return True
        except ImportError:
            continue
    return False


def _run_rapidocr(image_bytes: bytes) -> str:
    global _RAPID_OCR_SINGLETON
    from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

    if _RAPID_OCR_SINGLETON is None:
        _RAPID_OCR_SINGLETON = RapidOCR()
    result, _ = _RAPID_OCR_SINGLETON(image_bytes)
    if not result:
        return ""
    lines: List[str] = []
    for item in result:
        if isinstance(item, (list, tuple)) and len(item) >= 2 and item[1]:
            lines.append(str(item[1]).strip())
    return "\n".join(lines)


def _run_pytesseract(image_bytes: bytes) -> str:
    import pytesseract  # type: ignore[import-not-found]
    from PIL import Image  # type: ignore[import-not-found]

    img = Image.open(io.BytesIO(image_bytes))
    try:
        return str(pytesseract.image_to_string(img, lang="chi_sim+eng")).strip()
    except Exception:
        return str(pytesseract.image_to_string(img)).strip()


def extract_text_from_image_bytes(
    image_bytes: bytes,
    *,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
) -> str:
    """Extract plain text from JPG/PNG/WEBP bytes using a local offline OCR engine."""
    if ocr_fn is not None:
        return ocr_fn(image_bytes).strip()

    try:
        return _run_rapidocr(image_bytes).strip()
    except ImportError:
        pass

    try:
        return _run_pytesseract(image_bytes).strip()
    except ImportError:
        pass

    raise OcrDependencyError(
        "图片/扫描版 PDF 识别需要安装本地离线 OCR 引擎（不会上传任何隐私图片）："
        "请运行 `pip install -e \".[pdf,ocr]\"` 后重试。"
    )


def extract_text_from_image_file(
    image_path: str | Path,
    *,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
) -> str:
    """Extract plain text from a local image file (.jpg/.jpeg/.png/.webp)."""
    path = Path(image_path)
    if not path.is_file():
        raise FileNotFoundError(f"Image file not found: {path}")
    return extract_text_from_image_bytes(path.read_bytes(), ocr_fn=ocr_fn)
