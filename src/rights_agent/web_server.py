"""Zero-dependency local HTTP server serving the editorial HTML frontend, SQLite tracker, OCR/PDF/JPG uploads, & export APIs."""

from __future__ import annotations

import argparse
import base64
import json
import sys
import webbrowser
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlparse

from .bills_cn import decode_cn_csv_bytes, detect_cn_bill_source, parse_cn_bill_csv
from .cn_scenarios import SCENARIOS, load_cn_extended_demo_vouchers
from .evidence_pdf import (
    build_evidence_binder_html,
    build_evidence_binder_pdf,
    has_reportlab_cjk_support,
)
from .image_binder import merge_claim_with_media
from .llm_fallback import (
    LlmFallbackConfig,
    needs_llm_fallback,
    parse_with_privacy_llm_fallback,
)
from .models import ClaimPacket, EligibilityAssessment, VoucherRecord
from .ocr_adapter import IMAGE_EXTENSIONS, has_local_ocr_support
from .orchestrator import RightsRecoveryAgent
from .parser import (
    load_cn_demo_vouchers,
    load_demo_vouchers,
    load_extended_demo_vouchers,
    records_from_dicts,
)
from .privacy import redact_pii
from .rebuttal import REFUSAL_SCENARIOS, generate_refusal_rebuttal
from .tracker import ClaimTracker
from .ui_helpers import build_claims_zip_bytes, parse_uploaded_file_bytes

WEB_DIR = Path(__file__).resolve().parent / "web"
INDEX_HTML_PATH = WEB_DIR / "index.html"
DEFAULT_TRACKER_DB = Path("outputs/claims_tracker.db")


class RightsHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer carrying the local SQLite tracker path and optional test overrides."""

    allow_reuse_address = sys.platform != "win32"

    def __init__(
        self,
        server_address: Tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        tracker_db_path: Path,
        pdf_merger: Optional[Callable[[bytes, Sequence[bytes]], bytes]] = None,
        ocr_fn: Optional[Callable[[bytes], str]] = None,
        llm_transport_fn: Optional[Callable[[str, LlmFallbackConfig], str]] = None,
    ) -> None:
        self.tracker_db_path = tracker_db_path
        self.pdf_merger = pdf_merger
        self.ocr_fn = ocr_fn
        self.llm_transport_fn = llm_transport_fn
        super().__init__(server_address, handler_cls)


def _parse_date(raw: str) -> date:
    cleaned = (raw or "").strip()
    return date.fromisoformat(cleaned[:10]) if cleaned else date.today()


def _run_demo_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    region = str(payload.get("region", "cn")).strip().lower()
    language = str(payload.get("language", "auto")).strip().lower()
    as_of = _parse_date(str(payload.get("as_of", "2027-01-01")))

    if region == "cn_ext":
        records = load_cn_extended_demo_vouchers()
    elif region == "intl_ext":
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
        "pdf_voucher_sources": {},
        "reportlab_cjk": has_reportlab_cjk_support(),
        "local_ocr": has_local_ocr_support(),
    }


def _run_records_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_records = payload.get("records", [])
    if not isinstance(raw_records, list) or not raw_records:
        raise ValueError("No voucher records provided.")
    language = str(payload.get("language", "auto")).strip().lower()
    as_of = _parse_date(str(payload.get("as_of", "")))
    records = records_from_dicts(raw_records)
    agent = RightsRecoveryAgent(as_of=as_of, language=language)
    result = agent.run(records)
    return {
        "result": result.to_dict(),
        "skipped_files": [],
        "pdf_voucher_sources": {},
        "media_voucher_sources": {},
        "reportlab_cjk": has_reportlab_cjk_support(),
        "local_ocr": has_local_ocr_support(),
    }


def _scenarios_payload() -> Dict[str, Any]:
    items = [
        {
            "category": s.category,
            "rule_code": s.rule_code,
            "rule_name": s.rule_name,
            "window_days": s.window_days,
            "trigger_keys": list(s.trigger_keys),
            "amount_keys": list(s.amount_keys),
            "evidence": list(s.evidence),
            "multiplier": s.multiplier,
            "ratio_keys": list(s.ratio_keys),
            "claim_points": list(s.claim_points),
        }
        for s in SCENARIOS.values()
    ]
    return {"count": len(items), "scenarios": items}


def _run_uploads_payload(
    payload: Dict[str, Any],
    *,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
    llm_transport_fn: Optional[Callable[[str, LlmFallbackConfig], str]] = None,
) -> Dict[str, Any]:
    files = payload.get("files", [])
    if not isinstance(files, list) or not files:
        raise ValueError("No files provided.")

    language = str(payload.get("language", "auto")).strip().lower()
    as_of = _parse_date(str(payload.get("as_of", "")))
    lookback_days = int(payload.get("lookback_days", 30) or 30)
    use_llm_fallback = bool(payload.get("use_llm_fallback", False))
    llm_cfg: Optional[LlmFallbackConfig] = None
    if use_llm_fallback:
        default_cfg = LlmFallbackConfig()
        llm_cfg = LlmFallbackConfig(
            base_url=str(payload.get("llm_base_url") or default_cfg.base_url).strip(),
            model=str(payload.get("llm_model") or default_cfg.model).strip(),
            api_key=str(payload.get("llm_api_key") or default_cfg.api_key).strip(),
        )

    records: List[VoucherRecord] = []
    skipped: List[Dict[str, str]] = []
    pdf_voucher_sources: Dict[str, List[str]] = {}
    media_voucher_sources: Dict[str, List[str]] = {}
    bill_summaries: List[Dict[str, Any]] = []
    llm_warnings: List[str] = []

    for item in files:
        fname = str(item.get("name", "voucher.txt"))
        b64_data = str(item.get("content_b64", ""))
        suffix = Path(fname).suffix.lower()
        try:
            raw_bytes = base64.b64decode(b64_data.encode("ascii"))
            if suffix == ".csv":
                csv_text = decode_cn_csv_bytes(raw_bytes)
                bill_source = detect_cn_bill_source(csv_text)
                if bill_source in ("wechat", "alipay"):
                    summary = parse_cn_bill_csv(
                        raw_bytes,
                        as_of=as_of,
                        lookback_days=lookback_days,
                    )
                    records.extend(summary.records)
                    bill_summaries.append(
                        {
                            "file": fname,
                            "source": summary.source,
                            "total_rows": summary.total_rows,
                            "matched_count": len(summary.records),
                            "skipped_non_expense": summary.skipped_non_expense,
                            "skipped_outside_window": summary.skipped_outside_window,
                            "skipped_unmatched": summary.skipped_unmatched,
                        }
                    )
                    continue

            parsed = parse_uploaded_file_bytes(fname, raw_bytes, ocr_fn=ocr_fn)

            if use_llm_fallback and llm_cfg is not None and suffix not in (".csv", ".tsv", ".json", ".xlsx"):
                raw_text = ""
                if suffix in (".txt", ".md", ".html", ".htm", ".xml"):
                    raw_text = decode_cn_csv_bytes(raw_bytes)
                elif suffix in IMAGE_EXTENSIONS and ocr_fn is not None:
                    raw_text = ocr_fn(raw_bytes)
                if raw_text.strip():
                    enhanced_list: List[VoucherRecord] = []
                    for rec in parsed:
                        should_fb, _ = needs_llm_fallback(rec)
                        if should_fb:
                            try:
                                hybrid = parse_with_privacy_llm_fallback(
                                    raw_text,
                                    voucher_id=rec.voucher_id,
                                    config=llm_cfg,
                                    transport_fn=llm_transport_fn,
                                )
                                enhanced_list.append(hybrid.record)
                            except Exception as exc:
                                llm_warnings.append(f"{fname}: {exc}")
                                enhanced_list.append(rec)
                        else:
                            enhanced_list.append(rec)
                    parsed = enhanced_list

            records.extend(parsed)
            if suffix == ".pdf":
                for rec in parsed:
                    pdf_voucher_sources.setdefault(rec.voucher_id, []).append(fname)
                    media_voucher_sources.setdefault(rec.voucher_id, []).append(fname)
            elif suffix in IMAGE_EXTENSIONS:
                for rec in parsed:
                    media_voucher_sources.setdefault(rec.voucher_id, []).append(fname)
        except Exception as exc:
            skipped.append({"file": fname, "reason": str(exc)})

    agent = RightsRecoveryAgent(as_of=as_of, language=language)
    result = agent.run(records)
    return {
        "result": result.to_dict(),
        "skipped_files": skipped,
        "pdf_voucher_sources": pdf_voucher_sources,
        "media_voucher_sources": media_voucher_sources,
        "bill_summaries": bill_summaries,
        "llm_warnings": llm_warnings,
        "reportlab_cjk": has_reportlab_cjk_support(),
        "local_ocr": has_local_ocr_support(),
    }


def _decode_b64_list(items: Any) -> List[bytes]:
    if not isinstance(items, list):
        return []
    decoded: List[bytes] = []
    for entry in items:
        raw_str = str(entry or "").strip()
        if raw_str:
            decoded.append(base64.b64decode(raw_str.encode("ascii")))
    return decoded


def _export_zip_payload(
    payload: Dict[str, Any],
    *,
    pdf_merger: Optional[Callable[[bytes, Sequence[bytes]], bytes]] = None,
) -> bytes:
    raw_records = payload.get("records", [])
    if not isinstance(raw_records, list) or not raw_records:
        raise ValueError("No voucher records provided for ZIP export.")
    language = str(payload.get("language", "auto")).strip().lower()
    as_of = _parse_date(str(payload.get("as_of", "")))
    edited_bodies: Dict[str, str] = dict(payload.get("edited_bodies", {}))

    raw_att_map = payload.get("attachment_pdfs_by_voucher_b64", {})
    attachments_by_voucher: Dict[str, List[bytes]] = {}
    if isinstance(raw_att_map, dict):
        for vid, b64_list in raw_att_map.items():
            decoded = _decode_b64_list(b64_list)
            if decoded:
                attachments_by_voucher[str(vid)] = decoded

    raw_media_map = payload.get("attachment_media_by_voucher", {})
    media_by_voucher: Dict[str, List[Tuple[str, bytes]]] = {}
    if isinstance(raw_media_map, dict):
        for vid, items in raw_media_map.items():
            if not isinstance(items, list):
                continue
            parsed_media: List[Tuple[str, bytes]] = []
            for idx, entry in enumerate(items):
                if isinstance(entry, dict):
                    name = str(entry.get("name", f"attachment_{idx}.pdf")).strip() or f"attachment_{idx}.pdf"
                    raw_b64 = str(entry.get("content_b64", "") or "").strip()
                    if raw_b64:
                        parsed_media.append((name, base64.b64decode(raw_b64.encode("ascii"))))
            if parsed_media:
                media_by_voucher[str(vid)] = parsed_media

    records = records_from_dicts(raw_records)
    agent = RightsRecoveryAgent(as_of=as_of, language=language)
    result = agent.run(records)

    for packet in result.claim_packets:
        if packet.voucher_id in edited_bodies:
            packet.body_markdown = str(edited_bodies[packet.voucher_id])

    return build_claims_zip_bytes(
        result,
        include_pdf_binders=True,
        include_html_binders=True,
        attachment_pdfs_by_voucher=attachments_by_voucher,
        attachment_media_by_voucher=media_by_voucher,
        pdf_merger=pdf_merger,
    )


def _export_binder_payload(
    payload: Dict[str, Any],
    *,
    pdf_merger: Optional[Callable[[bytes, Sequence[bytes]], bytes]] = None,
) -> Tuple[bytes, str, str, Dict[str, str]]:
    fmt = str(payload.get("format", "html")).strip().lower()
    rec_dict = payload["record"]
    assess_dict = payload["assessment"]
    pkt_dict = payload["packet"]

    record = records_from_dicts([rec_dict])[0]
    assessment = EligibilityAssessment(**assess_dict)
    packet = ClaimPacket(**pkt_dict)

    if fmt == "pdf":
        cover_pdf = build_evidence_binder_pdf(record, assessment, packet)
        attachments: List[Tuple[str, bytes]] = []
        raw_media = payload.get("attachment_media", [])
        if isinstance(raw_media, list) and raw_media:
            for idx, entry in enumerate(raw_media):
                if isinstance(entry, dict):
                    name = str(entry.get("name", f"attachment_{idx}.pdf")).strip() or f"attachment_{idx}.pdf"
                    raw_b64 = str(entry.get("content_b64", "") or "").strip()
                    if raw_b64:
                        attachments.append((name, base64.b64decode(raw_b64.encode("ascii"))))
        else:
            for idx, raw_bytes in enumerate(_decode_b64_list(payload.get("attachment_pdfs_b64", []))):
                attachments.append((f"attachment_{idx}.pdf", raw_bytes))

        extra_headers: Dict[str, str] = {
            "X-Rights-Pdf-Merged": "false",
            "X-Rights-Pdf-Attachments": "0",
        }
        final_pdf = cover_pdf
        if attachments:
            try:
                final_pdf, merged_count, _warnings = merge_claim_with_media(
                    cover_pdf,
                    attachments,
                    pdf_merger=pdf_merger,
                )
                if merged_count > 0:
                    extra_headers["X-Rights-Pdf-Merged"] = "true"
                    extra_headers["X-Rights-Pdf-Attachments"] = str(merged_count)
            except RuntimeError:
                final_pdf = cover_pdf
        return final_pdf, "application/pdf", f"{record.voucher_id}_binder.pdf", extra_headers

    html_str = build_evidence_binder_html(record, assessment, packet)
    return html_str.encode("utf-8"), "text/html; charset=utf-8", f"{record.voucher_id}_binder.html", {}


def _tracker_snapshot(
    db_path: Path,
    *,
    as_of: date,
    overdue_days: int = 14,
    language: str = "auto",
) -> Dict[str, Any]:
    tracker = ClaimTracker(db_path)
    claims = [c.to_dict() for c in tracker.list_claims()]
    escalations = [
        e.to_dict()
        for e in tracker.generate_escalations(
            as_of=as_of, overdue_days=overdue_days, language=language
        )
    ]
    return {
        "db_path": str(db_path),
        "as_of": as_of.isoformat(),
        "overdue_days": overdue_days,
        "claims": claims,
        "escalations": escalations,
    }


def _tracker_sync_payload(db_path: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    as_of = _parse_date(str(payload.get("as_of", "")))
    overdue_days = int(payload.get("overdue_days", 14))
    language = str(payload.get("language", "auto")).strip().lower()
    tracker = ClaimTracker(db_path)

    synced = 0
    if "claim_packets" in payload and "assessments" in payload:
        assess_map = {
            a["voucher_id"]: EligibilityAssessment(**a) for a in payload["assessments"]
        }
        for p_dict in payload["claim_packets"]:
            pkt = ClaimPacket(**p_dict)
            if pkt.voucher_id in assess_map:
                tracker.upsert_from_packet(pkt, assess_map[pkt.voucher_id], today=as_of)
                synced += 1
    elif "records" in payload:
        records = records_from_dicts(payload["records"])
        result = RightsRecoveryAgent(as_of=as_of, language=language).run(records)
        assess_map = {a.voucher_id: a for a in result.assessments}
        for pkt in result.claim_packets:
            tracker.upsert_from_packet(pkt, assess_map[pkt.voucher_id], today=as_of)
            synced += 1
    else:
        raise ValueError("Provide either (claim_packets + assessments) or records to sync.")

    snap = _tracker_snapshot(db_path, as_of=as_of, overdue_days=overdue_days, language=language)
    snap["synced_count"] = synced
    return snap


def _tracker_update_payload(db_path: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    voucher_id = str(payload.get("voucher_id", "")).strip()
    status = str(payload.get("status", "")).strip()
    if not voucher_id or not status:
        raise ValueError("Both voucher_id and status are required.")

    as_of = _parse_date(str(payload.get("as_of", "")))
    overdue_days = int(payload.get("overdue_days", 14))
    language = str(payload.get("language", "auto")).strip().lower()
    notes = payload.get("notes")

    tracker = ClaimTracker(db_path)
    updated = tracker.update_status(
        voucher_id=voucher_id,
        status=status,
        today=as_of,
        notes=str(notes) if notes is not None else None,
        human_approved=bool(payload.get("human_approved", False)),
    )
    snap = _tracker_snapshot(db_path, as_of=as_of, overdue_days=overdue_days, language=language)
    snap["updated"] = updated.to_dict()
    return snap


def _tracker_escalations_payload(db_path: Path, payload: Dict[str, Any]) -> Dict[str, Any]:
    as_of = _parse_date(str(payload.get("as_of", "")))
    overdue_days = int(payload.get("overdue_days", 14))
    language = str(payload.get("language", "auto")).strip().lower()
    return _tracker_snapshot(db_path, as_of=as_of, overdue_days=overdue_days, language=language)


def _rebuttal_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    excuse_key = str(payload.get("excuse_key", "express_3x_shipping"))
    provider = str(payload.get("provider", "涉事平台/企业")).strip() or "涉事平台/企业"
    voucher_id = str(payload.get("voucher_id", "REF-001")).strip() or "REF-001"
    amount = float(payload.get("amount", 0.0) or 0.0)
    currency = str(payload.get("currency", "CNY")).strip().upper() or "CNY"
    pb = generate_refusal_rebuttal(
        excuse_key=excuse_key,
        provider=provider,
        voucher_id=voucher_id,
        amount=amount,
        currency=currency,
    )
    return pb.to_dict()


def _redact_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    text = str(payload.get("text", ""))
    return redact_pii(text).to_dict()


class RightsRequestHandler(BaseHTTPRequestHandler):
    """Minimal, thread-safe local HTTP request handler."""

    server: RightsHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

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
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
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
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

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
                    "version": "0.9.0",
                    "reportlab_cjk": has_reportlab_cjk_support(),
                    "local_ocr": has_local_ocr_support(),
                    "tracker_db": str(self.server.tracker_db_path),
                    "refusal_scenarios": REFUSAL_SCENARIOS,
                    "scenario_count": len(SCENARIOS),
                }
            )
            return

        if path == "/api/scenarios":
            self._send_json(_scenarios_payload())
            return

        if path == "/api/tracker":
            try:
                as_of = _parse_date(qs.get("as_of", [""])[0])
                overdue_days = int(qs.get("overdue_days", ["14"])[0])
                language = qs.get("language", ["auto"])[0]
                self._send_json(
                    _tracker_snapshot(
                        self.server.tracker_db_path,
                        as_of=as_of,
                        overdue_days=overdue_days,
                        language=language,
                    )
                )
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        self._send_json({"error": f"Not found: {path}"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            payload = self._read_json()
            if path == "/api/evaluate-demo":
                self._send_json(_run_demo_payload(payload))
                return
            if path == "/api/evaluate-records":
                self._send_json(_run_records_payload(payload))
                return
            if path == "/api/evaluate-uploads":
                self._send_json(
                    _run_uploads_payload(
                        payload,
                        ocr_fn=self.server.ocr_fn,
                        llm_transport_fn=self.server.llm_transport_fn,
                    )
                )
                return
            if path == "/api/export-zip":
                zip_bytes = _export_zip_payload(payload, pdf_merger=self.server.pdf_merger)
                self._send_bytes(
                    zip_bytes,
                    "application/zip",
                    filename="rights_recovery_bundle.zip",
                )
                return
            if path == "/api/export-binder":
                data, ctype, fname, extra_headers = _export_binder_payload(
                    payload, pdf_merger=self.server.pdf_merger
                )
                self._send_bytes(data, ctype, filename=fname, extra_headers=extra_headers)
                return
            if path == "/api/tracker/sync":
                self._send_json(_tracker_sync_payload(self.server.tracker_db_path, payload))
                return
            if path == "/api/tracker/update":
                self._send_json(_tracker_update_payload(self.server.tracker_db_path, payload))
                return
            if path == "/api/tracker/escalations":
                self._send_json(_tracker_escalations_payload(self.server.tracker_db_path, payload))
                return
            if path == "/api/rebuttal":
                self._send_json(_rebuttal_payload(payload))
                return
            if path == "/api/redact":
                self._send_json(_redact_payload(payload))
                return
            self._send_json({"error": f"Unknown API endpoint: {path}"}, status=HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    tracker_db: str | Path = DEFAULT_TRACKER_DB,
    pdf_merger: Optional[Callable[[bytes, Sequence[bytes]], bytes]] = None,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
    llm_transport_fn: Optional[Callable[[str, LlmFallbackConfig], str]] = None,
) -> RightsHTTPServer:
    return RightsHTTPServer(
        (host, port),
        RightsRequestHandler,
        Path(tracker_db),
        pdf_merger=pdf_merger,
        ocr_fn=ocr_fn,
        llm_transport_fn=llm_transport_fn,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="rights-agent-web",
        description="Launch the local editorial HTML workbench for Rights Recovery Agent.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument(
        "--track-db",
        default=str(DEFAULT_TRACKER_DB),
        help="Path to local SQLite claim tracker database (default: outputs/claims_tracker.db)",
    )
    parser.add_argument("--open", action="store_true", help="Open browser automatically on start")
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port, tracker_db=args.track_db)
    url = f"http://{args.host}:{args.port}"
    print(f"Rights Recovery Workbench running locally at {url} (Tracker DB: {args.track_db}, Ctrl+C to stop)")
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
