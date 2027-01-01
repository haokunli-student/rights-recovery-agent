"""Tencent EdgeOne Pages Cloud Function (Python 3.10, Handler mode).

Catch-all route: this file maps to ``/api/*`` on EdgeOne Pages
(https://pages.edgeone.ai/document/python). It reuses the exact payload
functions from ``rights_agent.web_server`` so the cloud API behaves
identically to the local server; the local server code is untouched.

Access protection: set the ``ACCESS_PASSWORD`` environment variable in the
EdgeOne console. When set, every ``/api/*`` request must carry the matching
``X-Access-Password`` header or it gets HTTP 401 (the frontend prompts for
the password on 401 and retries). When unset, the API is open to anyone who
knows the URL -- do not leave it unset in production.

Tracker storage: EdgeOne Python Cloud Functions do NOT support KV or
persistent disk (official docs, "Use Limits"). The tracker therefore uses
SQLite under ``/tmp``, which is ephemeral: cloud tracker data may be lost on
cold start / instance recycle. The local tracker's SQLite file is separate
and unaffected. Override the path with ``TRACKER_DB_PATH`` if needed.
"""

from __future__ import annotations

import hmac
import json
import os
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse


def _bootstrap_sys_path() -> None:
    """Make the ``rights_agent`` package importable in every layout.

    Candidate layouts:
    - Repo checkout (local tests / dev): ``<root>/src/rights_agent``,
      this file at ``<root>/cloud-functions/api/[[default]].py``.
    - EdgeOne build artifact: the build command copies the package to
      ``cloud-functions/rights_agent`` (auxiliary modules are copied to the
      build artifacts per EdgeOne docs), so the parent of ``api/`` holds it.
    - ``includeFiles`` copy of ``src/**`` next to the function output.
    """
    here = Path(__file__).resolve()
    candidates = [
        here.parent.parent,  # cloud-functions/ (build-copied package)
        here.parent.parent.parent / "src",  # repo src/ layout
        here.parent.parent.parent,  # includeFiles src/ copy root
        Path.cwd() / "cloud-functions",
        Path.cwd() / "src",
        Path.cwd(),
    ]
    for cand in candidates:
        if (cand / "rights_agent" / "__init__.py").is_file():
            path_str = str(cand)
            if path_str not in sys.path:
                sys.path.insert(0, path_str)
            return


_bootstrap_sys_path()

from rights_agent.evidence_pdf import has_reportlab_cjk_support  # noqa: E402
from rights_agent.ocr_adapter import has_local_ocr_support  # noqa: E402
from rights_agent.rebuttal import REFUSAL_SCENARIOS  # noqa: E402
from rights_agent.web_server import (  # noqa: E402
    _export_binder_payload,
    _export_zip_payload,
    _parse_date,
    _rebuttal_payload,
    _redact_payload,
    _run_demo_payload,
    _run_uploads_payload,
    _tracker_escalations_payload,
    _tracker_snapshot,
    _tracker_sync_payload,
    _tracker_update_payload,
)

# Ephemeral by design (see module docstring): NOT persistent storage.
TRACKER_DB_PATH = Path(
    os.environ.get("TRACKER_DB_PATH", "/tmp/rights_claims_tracker.db")
)


def _access_password() -> str:
    return os.environ.get("ACCESS_PASSWORD", "").strip()


class handler(BaseHTTPRequestHandler):
    """EdgeOne Handler-mode entry point serving all ``/api/*`` routes."""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    # -- helpers ---------------------------------------------------------
    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        status: int = HTTPStatus.OK,
        filename: str = "",
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{filename}"'
            )
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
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

    def _authorized(self) -> bool:
        password = _access_password()
        if not password:
            return True
        provided = self.headers.get("X-Access-Password", "")
        return hmac.compare_digest(provided, password)

    def _require_auth(self) -> bool:
        if self._authorized():
            return True
        self._send_json(
            {"error": "unauthorized", "auth_required": True},
            status=HTTPStatus.UNAUTHORIZED,
        )
        return False

    # -- routes (mirrors rights_agent.web_server.RightsRequestHandler) ---
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if not path.startswith("/api/"):
            self._send_json(
                {"error": f"Not found: {path}"}, status=HTTPStatus.NOT_FOUND
            )
            return
        if not self._require_auth():
            return

        if path == "/api/health":
            self._send_json(
                {
                    "status": "ok",
                    "version": "0.8.2",
                    "runtime": "edgeone-cloud",
                    "reportlab_cjk": has_reportlab_cjk_support(),
                    "local_ocr": has_local_ocr_support(),
                    "tracker_db": str(TRACKER_DB_PATH),
                    "tracker_persistent": False,
                    "auth_required": bool(_access_password()),
                    "refusal_scenarios": REFUSAL_SCENARIOS,
                }
            )
            return

        if path == "/api/tracker":
            try:
                as_of = _parse_date(qs.get("as_of", [""])[0])
                overdue_days = int(qs.get("overdue_days", ["14"])[0])
                language = qs.get("language", ["auto"])[0]
                self._send_json(
                    _tracker_snapshot(
                        TRACKER_DB_PATH,
                        as_of=as_of,
                        overdue_days=overdue_days,
                        language=language,
                    )
                )
            except Exception as exc:
                self._send_json(
                    {"error": str(exc)}, status=HTTPStatus.BAD_REQUEST
                )
            return

        self._send_json(
            {"error": f"Not found: {path}"}, status=HTTPStatus.NOT_FOUND
        )

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if not self._require_auth():
            return
        try:
            payload = self._read_json()
            if path == "/api/evaluate-demo":
                self._send_json(_run_demo_payload(payload))
                return
            if path == "/api/evaluate-uploads":
                # OCR/PDF deps are optional: parse_uploaded_file_bytes raises
                # a clear per-file error (collected in skipped_files) when
                # rapidocr/pypdf are unavailable instead of crashing.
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
                data, ctype, fname, extra_headers = _export_binder_payload(payload)
                self._send_bytes(
                    data, ctype, filename=fname, extra_headers=extra_headers
                )
                return
            if path == "/api/tracker/sync":
                self._send_json(_tracker_sync_payload(TRACKER_DB_PATH, payload))
                return
            if path == "/api/tracker/update":
                self._send_json(_tracker_update_payload(TRACKER_DB_PATH, payload))
                return
            if path == "/api/tracker/escalations":
                self._send_json(
                    _tracker_escalations_payload(TRACKER_DB_PATH, payload)
                )
                return
            if path == "/api/rebuttal":
                self._send_json(_rebuttal_payload(payload))
                return
            if path == "/api/redact":
                self._send_json(_redact_payload(payload))
                return
            self._send_json(
                {"error": f"Unknown API endpoint: {path}"},
                status=HTTPStatus.NOT_FOUND,
            )
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
