"""Unit tests for the zero-dependency local HTML workbench HTTP server."""

import base64
import io
import json
import threading
import urllib.request
import zipfile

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


def test_web_server_html_and_api_end_to_end() -> None:
    server = create_server(host="127.0.0.1", port=0)
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        # 1) Root serves the editorial HTML workbench
        with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
            html_body = resp.read().decode("utf-8")
            assert resp.status == 200
            assert "文件上传通道" in html_body
            assert "一键生成全套维权材料" in html_body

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
