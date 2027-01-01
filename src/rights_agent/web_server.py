"""Zero-dependency local HTTP server serving the editorial HTML frontend & JSON/export APIs.

Run locally with:
    python -m rights_agent.web_server
    # or:
    rights-agent-web --port 8765 --open
"""

from __future__ import annotations

import argparse
import base64
import json
import webbrowser
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Tuple

from .evidence_pdf import (
    build_evidence_binder_html,
    build_evidence_binder_pdf,
    has_reportlab_cjk_support,
)
from .models import ClaimPacket, EligibilityAssessment, VoucherRecord
from .orchestrator import RightsRecoveryAgent
from .parser import (
    load_cn_demo_vouchers,
    load_demo_vouchers,
    load_extended_demo_vouchers,
    records_from_dicts,
)
from .ui_helpers import build_claims_zip_bytes, parse_uploaded_file_bytes

WEB_DIR = Path(__file__).resolve().parent / "web"
INDEX_HTML_PATH = WEB_DIR / "index.html"


def _parse_date(raw: str) -> date:
    cleaned = (raw or "").strip()
    return date.fromisoformat(cleaned[:10]) if cleaned else date.today()


def _run_demo_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    region = str(payload.get("region", "cn")).strip().lower()
    language = str(payload.get("language", "auto")).strip().lower()
    as_of = _parse_date(str(payload.get("as_of", "2027-01-01")))

    if region == "intl_ext":
        records = load_extended_demo_vouchers()
    elif region == "intl":
        records = load_demo_vouchers()
    else:
        records = load_cn_demo_vouchers()

    agent = RightsRecoveryAgent(as_of=as_of, language=language)
    result = agent.run(records)
    return {
        "result": result.to_dict(),
        "skipped_files": [],
        "reportlab_cjk": has_reportlab_cjk_support(),
    }


def _run_uploads_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    files = payload.get("files", [])
    if not isinstance(files, list) or not files:
        raise ValueError("No files provided.")

    language = str(payload.get("language", "auto")).strip().lower()
    as_of = _parse_date(str(payload.get("as_of", "")))

    records: List[VoucherRecord] = []
    skipped: List[Dict[str, str]] = []

    for item in files:
        fname = str(item.get("name", "voucher.txt"))
        b64_data = str(item.get("content_b64", ""))
        try:
            raw_bytes = base64.b64decode(b64_data.encode("ascii"))
            records.extend(parse_uploaded_file_bytes(fname, raw_bytes))
        except Exception as exc:
            skipped.append({"file": fname, "reason": str(exc)})

    agent = RightsRecoveryAgent(as_of=as_of, language=language)
    result = agent.run(records)
    return {
        "result": result.to_dict(),
        "skipped_files": skipped,
        "reportlab_cjk": has_reportlab_cjk_support(),
    }


def _export_zip_payload(payload: Dict[str, Any]) -> bytes:
    raw_records = payload.get("records", [])
    if not isinstance(raw_records, list) or not raw_records:
        raise ValueError("No voucher records provided for ZIP export.")
    language = str(payload.get("language", "auto")).strip().lower()
    as_of = _parse_date(str(payload.get("as_of", "")))
    edited_bodies: Dict[str, str] = dict(payload.get("edited_bodies", {}))

    records = records_from_dicts(raw_records)
    agent = RightsRecoveryAgent(as_of=as_of, language=language)
    result = agent.run(records)

    for packet in result.claim_packets:
        if packet.voucher_id in edited_bodies:
            packet.body_markdown = str(edited_bodies[packet.voucher_id])

    return build_claims_zip_bytes(result, include_pdf_binders=True, include_html_binders=True)


def _export_binder_payload(payload: Dict[str, Any]) -> Tuple[bytes, str, str]:
    fmt = str(payload.get("format", "html")).strip().lower()
    rec_dict = payload["record"]
    assess_dict = payload["assessment"]
    pkt_dict = payload["packet"]

    record = records_from_dicts([rec_dict])[0]
    assessment = EligibilityAssessment(**assess_dict)
    packet = ClaimPacket(**pkt_dict)

    if fmt == "pdf":
        data = build_evidence_binder_pdf(record, assessment, packet)
        return data, "application/pdf", f"{record.voucher_id}_binder.pdf"
    html_str = build_evidence_binder_html(record, assessment, packet)
    return html_str.encode("utf-8"), "text/html; charset=utf-8", f"{record.voucher_id}_binder.html"


class RightsRequestHandler(BaseHTTPRequestHandler):
    """Minimal, thread-safe local HTTP request handler."""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep console output clean unless debugging
        return

    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        status: int = HTTPStatus.OK,
        filename: str = "",
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, obj: Any, status: int = HTTPStatus.OK) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send_bytes(data, "application/json; charset=utf-8", status=status)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            if not INDEX_HTML_PATH.is_file():
                self._send_json({"error": "Frontend index.html not found."}, status=HTTPStatus.NOT_FOUND)
                return
            self._send_bytes(INDEX_HTML_PATH.read_bytes(), "text/html; charset=utf-8")
            return

        if path == "/api/health":
            self._send_json(
                {
                    "status": "ok",
                    "version": "0.7.0",
                    "reportlab_cjk": has_reportlab_cjk_support(),
                }
            )
            return

        self._send_json({"error": f"Not found: {path}"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        try:
            payload = self._read_json()
            if path == "/api/evaluate-demo":
                self._send_json(_run_demo_payload(payload))
                return
            if path == "/api/evaluate-uploads":
                self._send_json(_run_uploads_payload(payload))
                return
            if path == "/api/export-zip":
                zip_bytes = _export_zip_payload(payload)
                self._send_bytes(
                    zip_bytes,
                    "application/zip",
                    filename="rights_recovery_bundle.zip",
                )
                return
            if path == "/api/export-binder":
                data, ctype, fname = _export_binder_payload(payload)
                self._send_bytes(data, ctype, filename=fname)
                return
            self._send_json({"error": f"Unknown API endpoint: {path}"}, status=HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), RightsRequestHandler)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="rights-agent-web",
        description="Launch the local editorial HTML workbench for Rights Recovery Agent.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--open", action="store_true", help="Open browser automatically on start")
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port)
    url = f"http://{args.host}:{args.port}"
    print(f"Rights Recovery Workbench running locally at {url} (Ctrl+C to stop)")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down local server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
