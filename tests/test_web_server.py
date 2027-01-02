"""Unit tests for the zero-dependency local HTML workbench HTTP server, SQLite tracker, & PDF merging APIs."""

import base64
import io
import json
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, Sequence, Tuple

import pytest

import rights_agent.ui_helpers as ui_helpers
from rights_agent.web_server import create_server


def _post_json(url: str, payload: dict) -> Tuple[int, bytes, Dict[str, str]]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        headers = {k.lower(): v for k, v in resp.headers.items()}
        return resp.status, resp.read(), headers


def test_web_server_html_and_api_end_to_end(tmp_path: Path) -> None:
    server = create_server(host="127.0.0.1", port=0, tracker_db=tmp_path / "e2e_tracker.db")
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # 1) Root serves the editorial HTML workbench with upload, one-click, tracker, & PDF merge wiring
        with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
            html_body = resp.read().decode("utf-8")
            assert resp.status == 200
            assert "文件上传通道" in html_body
            assert "一键生成全套维权材料" in html_body
            assert "理赔进度追踪与 14 天超期升级" in html_body
            assert "attachment_pdfs_b64" in html_body
            assert "pdf_voucher_sources" in html_body

        # 2) Health endpoint
        with urllib.request.urlopen(f"{base_url}/api/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
            assert health["status"] == "ok"

        # 3) One-click China Mainland demo evaluation
        status, raw, _ = _post_json(
            f"{base_url}/api/evaluate-demo",
            {"region": "cn", "as_of": "2027-01-01", "language": "auto"},
        )
        assert status == 200
        demo_data = json.loads(raw.decode("utf-8"))
        assert demo_data["result"]["total_recoverable_by_currency"] == {"CNY": 1530.6}
        assert len(demo_data["result"]["claim_packets"]) == 6

        # 4) File upload evaluation (base64 TXT)
        txt_bytes = "快递：顺丰速运\n运单号：SF998877\n物品：耳机\n日期：2026-12-27\n运费：23元\n超时 12 小时".encode("utf-8")
        status, raw, _ = _post_json(
            f"{base_url}/api/evaluate-uploads",
            {
                "files": [{"name": "sf.txt", "content_b64": base64.b64encode(txt_bytes).decode("ascii")}],
                "as_of": "2027-01-01",
                "language": "zh",
            },
        )
        assert status == 200
        up_data = json.loads(raw.decode("utf-8"))
        assert up_data["result"]["total_recoverable_by_currency"] == {"CNY": 23.0}
        assert "《快递暂行条例》第二十七条" in up_data["result"]["claim_packets"][0]["body_markdown"]

        # 5) Export ZIP bundle containing summary.md, reminders.ics, and HTML/PDF binders
        status, zip_bytes, headers = _post_json(
            f"{base_url}/api/export-zip",
            {
                "records": demo_data["result"]["records"],
                "as_of": "2027-01-01",
                "language": "zh",
            },
        )
        assert status == 200
        assert "application/zip" in headers.get("content-type", "")
        with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
            names = set(zf.namelist())
            assert "summary.md" in names
            assert "reminders.ics" in names
            assert "claims/CN-JD-PP-01_binder.html" in names
            assert "claims/CN-JD-PP-01_binder.pdf" in names
    finally:
        server.shutdown()
        server.server_close()


def test_web_server_upload_pdf_and_merge_binder_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify uploading a PDF receipt links it to the voucher and auto-merges into single & ZIP PDF binders."""
    monkeypatch.setattr(
        ui_helpers,
        "extract_text_from_pdf",
        lambda _p: "快递：顺丰速运\n运单号：SF-PDF-991\n物品：降噪耳机\n日期：2026-12-27\n运费：25元\n超时 10 小时",
    )

    merge_calls = []

    def _fake_merger(cover_pdf: bytes, attachments: Sequence[bytes]) -> bytes:
        merge_calls.append(len(attachments))
        return cover_pdf + b"\n%MERGED_ORIGINAL_PDF_COUNT=" + str(len(attachments)).encode("ascii") + b"\n" + b"".join(attachments)

    server = create_server(
        host="127.0.0.1",
        port=0,
        tracker_db=tmp_path / "pdf_merge.db",
        pdf_merger=_fake_merger,
    )
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        orig_pdf_bytes = b"%PDF-1.4\n%ORIGINAL_SF_RECEIPT_STREAM\n%%EOF\n"
        orig_b64 = base64.b64encode(orig_pdf_bytes).decode("ascii")

        # 1) Upload original PDF receipt -> response maps voucher_id -> ["sf_receipt.pdf"]
        status, raw, _ = _post_json(
            f"{base_url}/api/evaluate-uploads",
            {
                "files": [{"name": "sf_receipt.pdf", "content_b64": orig_b64}],
                "as_of": "2027-01-01",
                "language": "zh",
            },
        )
        assert status == 200
        up_data = json.loads(raw.decode("utf-8"))
        assert up_data["pdf_voucher_sources"] == {"SF_RECEIPT": ["sf_receipt.pdf"]}

        rec = up_data["result"]["records"][0]
        assess = up_data["result"]["assessments"][0]
        pkt = up_data["result"]["claim_packets"][0]

        # 2) Export single PDF binder with attachment_pdfs_b64 -> merged PDF + confirmation headers
        status, merged_pdf, headers = _post_json(
            f"{base_url}/api/export-binder",
            {
                "format": "pdf",
                "record": rec,
                "assessment": assess,
                "packet": pkt,
                "attachment_pdfs_b64": [orig_b64],
            },
        )
        assert status == 200
        assert headers.get("x-rights-pdf-merged") == "true"
        assert headers.get("x-rights-pdf-attachments") == "1"
        assert b"%MERGED_ORIGINAL_PDF_COUNT=1" in merged_pdf
        assert b"%ORIGINAL_SF_RECEIPT_STREAM" in merged_pdf

        # 3) Export full ZIP bundle with attachment_pdfs_by_voucher_b64 -> ZIP contains merged PDF binder
        status, zip_bytes, _ = _post_json(
            f"{base_url}/api/export-zip",
            {
                "records": up_data["result"]["records"],
                "as_of": "2027-01-01",
                "language": "zh",
                "attachment_pdfs_by_voucher_b64": {"SF_RECEIPT": [orig_b64]},
            },
        )
        assert status == 200
        with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
            zip_pdf = zf.read("claims/SF_RECEIPT_binder.pdf")
            assert b"%MERGED_ORIGINAL_PDF_COUNT=1" in zip_pdf
            assert b"%ORIGINAL_SF_RECEIPT_STREAM" in zip_pdf

        assert merge_calls == [1, 1]
    finally:
        server.shutdown()
        server.server_close()


def test_web_server_tracker_sync_update_and_14day_escalation(tmp_path: Path) -> None:
    db_path = tmp_path / "tracker_api.db"
    server = create_server(host="127.0.0.1", port=0, tracker_db=db_path)
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        _, demo_raw, _ = _post_json(
            f"{base_url}/api/evaluate-demo",
            {"region": "cn", "as_of": "2027-01-01", "language": "zh"},
        )
        demo_res = json.loads(demo_raw.decode("utf-8"))["result"]

        status, sync_raw, _ = _post_json(
            f"{base_url}/api/tracker/sync",
            {
                "claim_packets": demo_res["claim_packets"],
                "assessments": demo_res["assessments"],
                "as_of": "2027-01-01",
                "overdue_days": 14,
                "language": "zh",
            },
        )
        assert status == 200
        sync_data = json.loads(sync_raw.decode("utf-8"))
        assert sync_data["synced_count"] == 6
        assert len(sync_data["claims"]) == 6
        assert sync_data["escalations"] == []

        with urllib.request.urlopen(f"{base_url}/api/tracker?as_of=2027-01-01&overdue_days=14", timeout=5) as resp:
            snap = json.loads(resp.read().decode("utf-8"))
            assert len(snap["claims"]) == 6

        for vid, st_val, dt_val, note in (
            ("CN-SF-04", "sent", "2027-01-01", "已提交顺丰在线理赔"),
            ("CN-CAAC-02", "sent", "2027-01-01", "已发东航客服邮件"),
            ("CN-JD-PP-01", "rejected", "2027-01-02", "客服拒绝保价"),
        ):
            st_code, upd_raw, _ = _post_json(
                f"{base_url}/api/tracker/update",
                {
                    "voucher_id": vid,
                    "status": st_val,
                    "notes": note,
                    "as_of": dt_val,
                    "overdue_days": 14,
                    "language": "zh", "human_approved": True,
                },
            )
            assert st_code == 200
            upd = json.loads(upd_raw.decode("utf-8"))
            assert upd["updated"]["status"] == st_val

        st_code, esc_raw, _ = _post_json(
            f"{base_url}/api/tracker/escalations",
            {"as_of": "2027-01-20", "overdue_days": 14, "language": "zh"},
        )
        assert st_code == 200
        esc_data = json.loads(esc_raw.decode("utf-8"))
        esc_by_id = {e["voucher_id"]: e for e in esc_data["escalations"]}

        assert set(esc_by_id.keys()) == {"CN-SF-04", "CN-CAAC-02", "CN-JD-PP-01"}
        assert "12305" in esc_by_id["CN-SF-04"]["authority"]
        assert "《快递暂行条例》第二十七条" in esc_by_id["CN-SF-04"]["body_markdown"]
        assert "12326" in esc_by_id["CN-CAAC-02"]["authority"]
        assert "《航班正常管理规定》第二十九条" in esc_by_id["CN-CAAC-02"]["body_markdown"]
        assert "12315" in esc_by_id["CN-JD-PP-01"]["authority"]
        assert "《中华人民共和国消费者权益保护法》第十六条" in esc_by_id["CN-JD-PP-01"]["body_markdown"]
    finally:
        server.shutdown()
        server.server_close()


def test_web_server_v09_wiring_scenarios_records_bills_and_media_binder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify v0.9 wiring: GET /api/scenarios, POST /api/evaluate-records, WeChat CSV routing, and media binder merge."""
    import rights_agent.image_binder as image_binder

    monkeypatch.setattr(
        image_binder,
        "image_bytes_to_pdf_bytes",
        lambda data, filename="att.jpg": b"%PDF-1.4\n%IMG_TO_PDF_" + filename.encode("ascii", "ignore") + b"\n%%EOF\n",
    )

    merge_calls = []

    def _fake_merger(cover_pdf: bytes, attachments: Sequence[bytes]) -> bytes:
        merge_calls.append(len(attachments))
        return cover_pdf + b"\n%MEDIA_MERGED=" + str(len(attachments)).encode("ascii") + b"\n" + b"".join(attachments)

    server = create_server(
        host="127.0.0.1",
        port=0,
        tracker_db=tmp_path / "v09.db",
        pdf_merger=_fake_merger,
    )
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # 1) HTML contains v0.9 accept extensions, quick scenario entry, inline recalc button, and Ollama toggle
        with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
            html_body = resp.read().decode("utf-8")
            assert resp.status == 200
            assert ".pdf,.jpg,.jpeg,.png,.webp,.csv,.xlsx,.xml,.html,.eml,.txt,.md,.json" in html_body
            assert "65 场景速查填表" in html_body
            assert "修改金额/日期并重算" in html_body
            assert "低置信度时启用本地脱敏 + Ollama 兜底" in html_body
            assert "一键生成中国境内 6 场景索赔包" not in html_body
            assert "一键演练 65 个中国消费维权场景" in html_body
            assert "ledgerFilter" in html_body
            assert "act-copy" in html_body

        # 2) GET /api/scenarios returns all 65 CN scenarios
        with urllib.request.urlopen(f"{base_url}/api/scenarios", timeout=5) as resp:
            sc_data = json.loads(resp.read().decode("utf-8"))
            assert resp.status == 200
            assert sc_data["count"] == 65
            assert len(sc_data["scenarios"]) == 65

        # 3) POST /api/evaluate-records recalculates edited voucher records
        status, rec_raw, _ = _post_json(
            f"{base_url}/api/evaluate-records",
            {
                "records": [
                    {
                        "voucher_id": "EDIT-1",
                        "category": "cn_prepaid_card",
                        "provider": "星辰健身",
                        "item_name": "年度健身卡",
                        "currency": "CNY",
                        "paid_amount": 1200.0,
                        "event_date": "2026-12-15",
                        "metadata": {"business_closed": True, "unused_amount": 800.0},
                    }
                ],
                "as_of": "2027-01-01",
                "language": "zh",
            },
        )
        assert status == 200
        rec_data = json.loads(rec_raw.decode("utf-8"))
        assert rec_data["result"]["total_recoverable_by_currency"] == {"CNY": 800.0}

        # 4) POST /api/evaluate-uploads routes WeChat CSV via detect_cn_bill_source() -> parse_cn_bill_csv()
        wechat_csv = (
            "微信支付账单明细\n"
            "微信昵称：[测试用户]\n"
            "起始时间：[2026-12-01 00:00:00] 终止时间：[2027-01-01 23:59:59]\n"
            "----------------------微信支付账单明细列表--------------------\n"
            "交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,商户单号,备注\n"
            "2026-12-29 10:20:00,商户消费,WPS超级会员,连续包年自动续费,支出,¥198.00,零钱,支付成功,4200001001,M001,/\n"
        ).encode("utf-8-sig")
        status, bill_raw, _ = _post_json(
            f"{base_url}/api/evaluate-uploads",
            {
                "files": [
                    {
                        "name": "wechat_202612.csv",
                        "content_b64": base64.b64encode(wechat_csv).decode("ascii"),
                    }
                ],
                "as_of": "2027-01-01",
                "language": "zh",
            },
        )
        assert status == 200
        bill_data = json.loads(bill_raw.decode("utf-8"))
        assert len(bill_data["bill_summaries"]) == 1
        assert bill_data["bill_summaries"][0]["source"] == "wechat"
        assert bill_data["bill_summaries"][0]["matched_count"] == 1
        assert len(bill_data["result"]["records"]) == 1

        # 5) POST /api/export-binder merges uploaded JPG screenshot via merge_claim_with_media()
        fake_jpg_b64 = base64.b64encode(b"\xff\xd8\xff\xe0FAKEJPG").decode("ascii")
        status, merged_pdf, headers = _post_json(
            f"{base_url}/api/export-binder",
            {
                "format": "pdf",
                "record": rec_data["result"]["records"][0],
                "assessment": rec_data["result"]["assessments"][0],
                "packet": rec_data["result"]["claim_packets"][0],
                "attachment_media": [{"name": "receipt.jpg", "content_b64": fake_jpg_b64}],
            },
        )
        assert status == 200
        assert headers.get("x-rights-pdf-merged") == "true"
        assert headers.get("x-rights-pdf-attachments") == "1"
        assert b"%MEDIA_MERGED=1" in merged_pdf
        assert b"%IMG_TO_PDF_receipt.jpg" in merged_pdf

        # 6) Export ZIP with attachment_media_by_voucher merges JPG screenshot into binder PDF
        status, zip_bytes, _ = _post_json(
            f"{base_url}/api/export-zip",
            {
                "records": rec_data["result"]["records"],
                "as_of": "2027-01-01",
                "language": "zh",
                "attachment_media_by_voucher": {
                    "EDIT-1": [{"name": "receipt.jpg", "content_b64": fake_jpg_b64}]
                },
            },
        )
        assert status == 200
        with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
            zip_pdf = zf.read("claims/EDIT-1_binder.pdf")
            assert b"%MEDIA_MERGED=1" in zip_pdf
            assert b"%IMG_TO_PDF_receipt.jpg" in zip_pdf
        assert merge_calls == [1, 1]
    finally:
        server.shutdown()
        server.server_close()
