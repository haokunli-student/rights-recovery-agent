"""Tests for the EdgeOne Pages cloud handler (cloud-functions/api/[[default]].py).

The handler class is served through a real local HTTP server, mirroring how
EdgeOne's Python Handler mode invokes it, and responses are checked against
the local web_server behaviour.
"""

import base64
import importlib.util
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Optional, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HANDLER_PATH = REPO_ROOT / "cloud-functions" / "api" / "[[default]].py"


def _load_cloud_module():
    spec = importlib.util.spec_from_file_location("edgeone_cloud_handler", HANDLER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def cloud_base_url(tmp_path, monkeypatch):
    module = _load_cloud_module()
    monkeypatch.setattr(module, "TRACKER_DB_PATH", tmp_path / "cloud_tracker.db")
    monkeypatch.delenv("ACCESS_PASSWORD", raising=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), module.handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", module
    finally:
        server.shutdown()
        server.server_close()


def _request(
    url: str,
    payload: Optional[dict] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, bytes, Dict[str, str]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers)


def test_cloud_health_and_demo(cloud_base_url):
    base, _module = cloud_base_url
    status, raw, _ = _request(f"{base}/api/health")
    assert status == 200
    health = json.loads(raw.decode("utf-8"))
    assert health["status"] == "ok"
    assert health["runtime"] == "edgeone-cloud"
    assert health["tracker_persistent"] is False
    assert health["auth_required"] is False

    status, raw, _ = _request(
        f"{base}/api/evaluate-demo",
        {"region": "cn", "as_of": "2027-01-01", "language": "auto"},
    )
    assert status == 200
    demo = json.loads(raw.decode("utf-8"))
    assert demo["result"]["total_recoverable_by_currency"] == {"CNY": 1530.6}
    assert len(demo["result"]["claim_packets"]) == 6


def test_cloud_uploads_redact_rebuttal(cloud_base_url):
    base, _module = cloud_base_url
    txt = "快递：顺丰速运\n运单号：SF998877\n物品：耳机\n日期：2026-12-27\n运费：23元\n超时 12 小时"
    status, raw, _ = _request(
        f"{base}/api/evaluate-uploads",
        {
            "files": [
                {
                    "name": "sf.txt",
                    "content_b64": base64.b64encode(txt.encode("utf-8")).decode("ascii"),
                }
            ],
            "as_of": "2027-01-01",
            "language": "zh",
        },
    )
    assert status == 200
    up = json.loads(raw.decode("utf-8"))
    assert up["result"]["total_recoverable_by_currency"] == {"CNY": 23.0}
    assert up["skipped_files"] == []

    status, raw, _ = _request(
        f"{base}/api/redact", {"text": "手机号 13812345678，订单号 5127488355175029838"}
    )
    assert status == 200
    redacted = json.loads(raw.decode("utf-8"))
    assert "13812345678" not in redacted["redacted_text"]
    assert "5127488355175029838" in redacted["redacted_text"]  # order id kept

    status, raw, _ = _request(
        f"{base}/api/rebuttal",
        {"excuse_key": "express_3x_shipping", "provider": "顺丰", "amount": 23},
    )
    assert status == 200
    rebuttal = json.loads(raw.decode("utf-8"))
    assert rebuttal["rebuttal_markdown"]


def test_cloud_tracker_sync_get_update_escalations(cloud_base_url):
    base, _module = cloud_base_url
    _status, raw, _ = _request(
        f"{base}/api/evaluate-demo",
        {"region": "cn", "as_of": "2027-01-01", "language": "auto"},
    )
    demo = json.loads(raw.decode("utf-8"))["result"]

    status, raw, _ = _request(
        f"{base}/api/tracker/sync",
        {
            "claim_packets": demo["claim_packets"],
            "assessments": demo["assessments"],
            "as_of": "2027-01-01",
        },
    )
    assert status == 200
    synced = json.loads(raw.decode("utf-8"))
    assert synced["synced_count"] == 6
    assert len(synced["claims"]) == 6

    status, raw, _ = _request(f"{base}/api/tracker?as_of=2027-01-01")
    assert status == 200
    assert len(json.loads(raw.decode("utf-8"))["claims"]) == 6

    voucher_id = synced["claims"][0]["voucher_id"]
    status, raw, _ = _request(
        f"{base}/api/tracker/update",
        {"voucher_id": voucher_id, "status": "sent", "as_of": "2027-01-02",
         "human_approved": True},
    )
    assert status == 200
    assert json.loads(raw.decode("utf-8"))["updated"]["status"] == "sent"

    status, raw, _ = _request(
        f"{base}/api/tracker/escalations",
        {"as_of": "2027-02-01", "overdue_days": 14},
    )
    assert status == 200
    assert "escalations" in json.loads(raw.decode("utf-8"))


def test_cloud_export_zip_and_binder(cloud_base_url):
    base, _module = cloud_base_url
    _status, raw, _ = _request(
        f"{base}/api/evaluate-demo",
        {"region": "cn", "as_of": "2027-01-01", "language": "auto"},
    )
    demo = json.loads(raw.decode("utf-8"))["result"]

    status, zip_bytes, headers = _request(
        f"{base}/api/export-zip",
        {"records": demo["records"], "as_of": "2027-01-01", "language": "zh"},
    )
    assert status == 200
    assert headers.get("Content-Type") == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        assert any(name.endswith(".md") for name in zf.namelist())

    status, binder, headers = _request(
        f"{base}/api/export-binder",
        {
            "format": "html",
            "record": demo["records"][0],
            "assessment": demo["assessments"][0],
            "packet": demo["claim_packets"][0],
        },
    )
    assert status == 200
    assert "text/html" in headers.get("Content-Type", "")
    assert len(binder) > 100


def test_cloud_access_password_gate(cloud_base_url, monkeypatch):
    base, _module = cloud_base_url
    monkeypatch.setenv("ACCESS_PASSWORD", "s3cret-test")

    status, raw, _ = _request(f"{base}/api/health")
    assert status == 401
    assert json.loads(raw.decode("utf-8"))["auth_required"] is True

    status, _raw, _ = _request(
        f"{base}/api/health", headers={"X-Access-Password": "wrong"}
    )
    assert status == 401

    status, raw, _ = _request(
        f"{base}/api/health", headers={"X-Access-Password": "s3cret-test"}
    )
    assert status == 200
    assert json.loads(raw.decode("utf-8"))["auth_required"] is True

    status, _raw, _ = _request(f"{base}/api/redact", {"text": "x"})
    assert status == 401


def test_cloud_unknown_endpoint_404(cloud_base_url):
    base, _module = cloud_base_url
    status, _raw, _ = _request(f"{base}/api/nope", {"a": 1})
    assert status == 404
