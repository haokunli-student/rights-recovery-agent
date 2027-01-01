"""Unit tests for JPG/PNG & scanned-PDF local OCR and Taobao 7-day no-reason return."""

import base64
import builtins
import json
import threading
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any, List

import pytest

from rights_agent import (
    OcrDependencyError,
    RightsRecoveryAgent,
    extract_text_from_image_bytes,
    extract_text_from_pdf,
)
from rights_agent.parser import parse_voucher_text
from rights_agent.ui_helpers import parse_uploaded_file_bytes
from rights_agent.web_server import create_server

TAOBAO_SAMPLE_OCR = """7:53
已发货
还剩9天0小时自动确认
淘宝小禾服务站>
商品总价
运费
Muse成品号 10亿token 直接登
实付款¥3
发货时间 2027-01-01 03:29:37
付款时间 2027-01-01 03:29:33
订单信息
5127488355175029838 | 复制
服务保障
7天无理由退货 物流签收后7天内可享
"""


def test_taobao_screenshot_parses_and_triggers_7d_no_reason_return() -> None:
    rec = parse_voucher_text(TAOBAO_SAMPLE_OCR, voucher_id="202701011954")
    assert rec.category == "ecommerce"
    assert rec.provider == "淘宝小禾服务站"
    assert rec.currency == "CNY"
    assert rec.paid_amount == 3.0
    assert rec.event_date == "2027-01-01"
    assert rec.metadata["order_id"] == "5127488355175029838"
    assert rec.metadata["no_reason_return_7d"] is True

    agent = RightsRecoveryAgent(as_of=date(2027, 1, 1), language="zh")
    result = agent.run([rec])
    assert result.total_recoverable_by_currency == {"CNY": 3.0}
    assert len(result.claim_packets) == 1
    assert result.assessments[0].rule_code == "CN_7D_NO_REASON_RETURN"
    assert "《中华人民共和国消费者权益保护法》第二十五条" in result.claim_packets[0].body_markdown


def test_jpg_upload_and_image_only_pdf_ocr_fallback(tmp_path: Path) -> None:
    # 1) Direct JPG upload via parse_uploaded_file_bytes
    records = parse_uploaded_file_bytes(
        "taobao_order.jpg",
        b"\xff\xd8\xff\xe0fake-jpeg",
        ocr_fn=lambda _b: TAOBAO_SAMPLE_OCR,
    )
    assert len(records) == 1
    assert records[0].provider == "淘宝小禾服务站"
    assert records[0].paid_amount == 3.0

    # 2) Image-only scanned PDF -> extract_text() returns "", falls back to page.images + local OCR
    class _FakeImg:
        data = b"\xff\xd8\xff\xe0embedded-page-jpeg"

    class _FakeScannedPage:
        images = [_FakeImg()]

        def extract_text(self) -> str:
            return ""

    class _FakeScannedPdfReader:
        def __init__(self, _path: str) -> None:
            self.pages: List[_FakeScannedPage] = [_FakeScannedPage()]

    pdf_file = tmp_path / "202701011954.pdf"
    pdf_file.write_bytes(b"%PDF-1.4\n")
    extracted = extract_text_from_pdf(
        pdf_file,
        reader_cls=_FakeScannedPdfReader,
        ocr_fn=lambda _b: TAOBAO_SAMPLE_OCR,
    )
    assert "淘宝小禾服务站" in extracted
    assert "7天无理由退货" in extracted


def test_missing_local_ocr_raises_helpful_error(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def _block_ocr(name: str, *args: Any, **kwargs: Any) -> Any:
        if name in ("rapidocr_onnxruntime", "pytesseract"):
            raise ImportError(f"No module named '{name}'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_ocr)

    with pytest.raises(OcrDependencyError, match=r"pip install -e \"\.\[pdf,ocr\]\""):
        extract_text_from_image_bytes(b"\xff\xd8\xff\xe0fake-jpg")


def test_web_server_accepts_jpg_upload_end_to_end(tmp_path: Path) -> None:
    server = create_server(
        host="127.0.0.1",
        port=0,
        tracker_db=tmp_path / "jpg_test.db",
        ocr_fn=lambda _b: TAOBAO_SAMPLE_OCR,
    )
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        jpg_b64 = base64.b64encode(b"\xff\xd8\xff\xe0fake-jpeg").decode("ascii")
        req = urllib.request.Request(
            f"{base_url}/api/evaluate-uploads",
            data=json.dumps(
                {
                    "files": [{"name": "taobao_screenshot.jpg", "content_b64": jpg_b64}],
                    "as_of": "2027-01-01",
                    "language": "zh",
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["skipped_files"] == []
            assert data["result"]["total_recoverable_by_currency"] == {"CNY": 3.0}
            assert data["result"]["assessments"][0]["rule_code"] == "CN_7D_NO_REASON_RETURN"
    finally:
        server.shutdown()
        server.server_close()

def test_real_taobao_ocr_product_title_and_order_not_bank_card() -> None:
    from rights_agent.privacy import redact_pii
    text = """已发货
淘宝 小禾服务站 >
拍下即发
Muse成品号
+10亿token
¥0.35
直接登陆·即买即用
muse成品号 10亿token 直接登 ¥3
「成品直接登」muse号 带10亿token
7天无理由退货 >
实付款¥3
付款时间 2027-01-01 03:29:33
订单信息 5127488355175029838 | 复制
"""
    rec = parse_voucher_text(text)
    assert rec.provider == "淘宝小禾服务站"
    assert rec.item_name == "muse成品号 10亿token 直接登"
    assert rec.metadata["order_id"] == "5127488355175029838"
    out = redact_pii("订单号 5127488355175029838，银行卡 6222 0202 0001 2345 678").redacted_text
    assert "5127488355175029838" in out
    assert "6222" not in out and "[BANK_CARD_1]" in out
