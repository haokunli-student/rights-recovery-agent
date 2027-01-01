"""Unit tests for v0.8.0 moat features: Local PII Redaction, Refusal Counter-Attack Engine, PDF Merging, and HTML Tab."""

import io
import json
import threading
import urllib.request
from pathlib import Path
from typing import List

from rights_agent import (
    generate_refusal_rebuttal,
    merge_evidence_binder_pdf,
    redact_pii,
    restore_pii,
)
from rights_agent.web_server import create_server


def test_local_pii_redaction_and_reversible_restore() -> None:
    raw = (
        "申请人：张三，身份证 11010119900101123X，手机 13812345678，"
        "银行卡 6222 0202 0001 2345 678，邮箱 test.user@example.com，"
        "IBAN FR7630006000011234567890189。"
    )
    res = redact_pii(raw)
    assert res.total_redacted == 5
    assert "11010119900101123X" not in res.redacted_text
    assert "13812345678" not in res.redacted_text
    assert "6222 0202 0001 2345 678" not in res.redacted_text
    assert "test.user@example.com" not in res.redacted_text
    assert "FR7630006000011234567890189" not in res.redacted_text
    assert "[ID_CARD_1]" in res.redacted_text
    assert "[PHONE_CN_1]" in res.redacted_text

    assert restore_pii(res.redacted_text, res.token_map) == raw


def test_refusal_counter_attack_playbooks_embed_verified_statutes() -> None:
    pb_sf = generate_refusal_rebuttal(
        "express_3x_shipping", provider="顺丰速运", voucher_id="SF8899", amount=2500.0, currency="CNY"
    )
    assert "第四百九十六条" in pb_sf.rebuttal_markdown
    assert "第四百九十七条" in pb_sf.rebuttal_markdown
    assert "第二十七条" in pb_sf.rebuttal_markdown
    assert "12305" in pb_sf.authority_escalation

    pb_sb = generate_refusal_rebuttal(
        "sanbao_user_fault", provider="某数码旗舰店", voucher_id="TM-01", amount=3999.0, currency="CNY"
    )
    assert "第二十三条第三款" in pb_sb.rebuttal_markdown
    assert "举证责任" in pb_sb.rebuttal_markdown

    pb_sub = generate_refusal_rebuttal(
        "sub_no_refund_charged", provider="某视频会员", voucher_id="WX-01", amount=198.0, currency="CNY"
    )
    assert "第十条" in pb_sub.rebuttal_markdown
    assert "第十八条" in pb_sub.rebuttal_markdown

    pb_eu = generate_refusal_rebuttal(
        "eu261_extraordinary_excuse", provider="Air France", voucher_id="AF1532", amount=400.0, currency="EUR"
    )
    assert "Article 5(3)" in pb_eu.rebuttal_markdown
    assert "Wallentin-Hermann" in pb_eu.rebuttal_markdown


def test_merge_evidence_binder_pdf_with_mock_pypdf() -> None:
    class _FakePage:
        def __init__(self, tag: bytes) -> None:
            self.tag = tag

    class _FakeReader:
        def __init__(self, stream: io.BytesIO) -> None:
            self.pages: List[_FakePage] = [_FakePage(stream.getvalue())]

    class _FakeWriter:
        def __init__(self) -> None:
            self.added: List[bytes] = []

        def add_page(self, page: _FakePage) -> None:
            self.added.append(page.tag)

        def write(self, out: io.BytesIO) -> None:
            out.write(b"%PDF-1.4\n" + b"|".join(self.added) + b"\n%%EOF\n")

    merged = merge_evidence_binder_pdf(
        b"COVER",
        [b"INVOICE_1", b"TICKET_2"],
        writer_cls=_FakeWriter,
        reader_cls=_FakeReader,
    )
    assert merged.startswith(b"%PDF-1.4")
    assert b"COVER|INVOICE_1|TICKET_2" in merged


def test_web_server_rebuttal_redact_apis_and_third_tab(tmp_path: Path) -> None:
    server = create_server(host="127.0.0.1", port=0, tracker_db=tmp_path / "moat.db")
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def _post(path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            f"{base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            return json.loads(resp.read().decode("utf-8"))

    try:
        # Verify third tab & controls are rendered in index.html
        with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
            html_body = resp.read().decode("utf-8")
            assert "拒赔反击与隐私脱敏" in html_body
            assert "btnGenRebuttal" in html_body
            assert "btnRunRedact" in html_body
            assert "btnRestorePii" in html_body

        reb = _post(
            "/api/rebuttal",
            {
                "excuse_key": "express_3x_shipping",
                "provider": "中通快递",
                "voucher_id": "ZTO-7788",
                "amount": 1200,
                "currency": "CNY",
            },
        )
        assert "第四百九十六条" in reb["rebuttal_markdown"]
        assert "12305" in reb["authority_escalation"]

        red = _post(
            "/api/redact",
            {"text": "联系电话 13900001111，身份证 310101199505051234"},
        )
        assert red["total_redacted"] == 2
        assert "13900001111" not in red["redacted_text"]
        assert "[PHONE_CN_1]" in red["redacted_text"]
    finally:
        server.shutdown()
        server.server_close()
