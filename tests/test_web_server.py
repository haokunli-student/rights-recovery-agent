"""Unit tests for the zero-dependency local HTML workbench HTTP server & SQLite tracker APIs."""

import base64
import io
import json
import threading
import urllib.request
import zipfile
from pathlib import Path

from rights_agent.web_server import create_server


def _post_json(url: str, payload: dict) -> tuple[int, bytes, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return resp.status, resp.read(), resp.headers.get("Content-Type", "")


def test_web_server_html_and_api_end_to_end(tmp_path: Path) -> None:
    server = create_server(host="127.0.0.1", port=0, tracker_db=tmp_path / "e2e_tracker.db")
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # 1) Root serves the editorial HTML workbench with both channels + tracker tab
        with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
            html_body = resp.read().decode("utf-8")
            assert resp.status == 200
            assert "文件上传通道" in html_body
            assert "一键生成全套维权材料" in html_body
            assert "理赔进度追踪与 14 天超期升级" in html_body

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
        status, zip_bytes, ctype = _post_json(
            f"{base_url}/api/export-zip",
            {
                "records": demo_data["result"]["records"],
                "as_of": "2027-01-01",
                "language": "zh",
            },
        )
        assert status == 200
        assert "application/zip" in ctype
        with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
            names = set(zf.namelist())
            assert "summary.md" in names
            assert "reminders.ics" in names
            assert "claims/CN-JD-PP-01_binder.html" in names
            assert "claims/CN-JD-PP-01_binder.pdf" in names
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
        # 1) Generate China Mainland 6 scenarios
        _, demo_raw, _ = _post_json(
            f"{base_url}/api/evaluate-demo",
            {"region": "cn", "as_of": "2027-01-01", "language": "zh"},
        )
        demo_res = json.loads(demo_raw.decode("utf-8"))["result"]

        # 2) Sync into SQLite tracker via POST /api/tracker/sync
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

        # 3) GET /api/tracker reads persisted rows
        with urllib.request.urlopen(f"{base_url}/api/tracker?as_of=2027-01-01&overdue_days=14", timeout=5) as resp:
            snap = json.loads(resp.read().decode("utf-8"))
            assert len(snap["claims"]) == 6

        # 4) Update statuses: SF & CAAC sent on 2027-01-01, JD rejected on 2027-01-02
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
                    "language": "zh",
                },
            )
            assert st_code == 200
            upd = json.loads(upd_raw.decode("utf-8"))
            assert upd["updated"]["status"] == st_val

        # 5) Check escalations 19 days later -> 12305, 12326, 12315 with verified PRC legal citations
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
