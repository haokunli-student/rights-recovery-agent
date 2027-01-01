"""MCP Server entrypoint exposing Rights Recovery Agent tools."""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, List

from .orchestrator import RightsRecoveryAgent
from .parser import (
    load_demo_vouchers,
    load_extended_demo_vouchers,
    parse_voucher_text,
    records_from_dicts,
    scan_voucher_directory,
)
from .rules import evaluate_voucher
from .tracker import ClaimTracker


def _resolve_date(as_of_date: str) -> date:
    return date.fromisoformat(as_of_date.strip()) if as_of_date.strip() else date.today()


def _resolve_records(vouchers_json: str, offline_demo: bool, extended_demo: bool = False) -> List[Any]:
    if extended_demo:
        return load_extended_demo_vouchers()
    if offline_demo or not vouchers_json.strip():
        return load_demo_vouchers()
    payload = json.loads(vouchers_json)
    if isinstance(payload, dict) and "vouchers" in payload:
        payload = payload["vouchers"]
    return records_from_dicts(payload)


def create_mcp_server() -> Any:
    """Build a FastMCP server when the optional `mcp` package is installed."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError(
            "The optional `mcp` package is required to run the MCP server. "
            "Install it with: pip install -e '.[mcp]'"
        ) from exc

    mcp = FastMCP("rights-recovery-agent")

    @mcp.tool()
    def tool_parse_voucher_text(text: str, voucher_id: str = "") -> Dict[str, Any]:
        """Parse an unstructured receipt, ticket, or order snippet into a structured VoucherRecord."""
        return parse_voucher_text(text=text, voucher_id=voucher_id or None).to_dict()

    @mcp.tool()
    def tool_evaluate_voucher(voucher_json: str, as_of_date: str = "") -> Dict[str, Any]:
        """Evaluate a single JSON VoucherRecord against all consumer-rights rules."""
        record = records_from_dicts([json.loads(voucher_json)])[0]
        return evaluate_voucher(record, as_of=_resolve_date(as_of_date)).to_dict()

    @mcp.tool()
    def tool_run_rights_recovery(
        vouchers_json: str = "",
        offline_demo: bool = True,
        extended_demo: bool = False,
        as_of_date: str = "",
        language: str = "auto",
    ) -> Dict[str, Any]:
        """Run the full Rights Recovery Agent pipeline and return assessments, bilingual claims, and trace."""
        records = _resolve_records(vouchers_json, offline_demo, extended_demo=extended_demo)
        agent = RightsRecoveryAgent(as_of=_resolve_date(as_of_date), language=language)
        return agent.run(records).to_dict()

    @mcp.tool()
    def tool_scan_voucher_directory(
        directory: str, recursive: bool = True, as_of_date: str = "", language: str = "auto"
    ) -> Dict[str, Any]:
        """Batch-scan a local folder (.json/.txt/.md/.pdf) and run the full Rights Recovery Agent pipeline."""
        scan = scan_voucher_directory(directory=directory, recursive=recursive, skip_errors=True)
        agent = RightsRecoveryAgent(as_of=_resolve_date(as_of_date), language=language)
        run_result = agent.run(scan.records).to_dict()
        run_result["files_scanned"] = scan.files_scanned
        run_result["skipped_files"] = scan.skipped_files
        return run_result

    @mcp.tool()
    def tool_export_reminders_ics(
        vouchers_json: str = "", offline_demo: bool = True, as_of_date: str = ""
    ) -> str:
        """Run rights evaluation and return an RFC 5545 .ics calendar string for all claim/warranty deadlines."""
        records = _resolve_records(vouchers_json, offline_demo)
        agent = RightsRecoveryAgent(as_of=_resolve_date(as_of_date))
        return agent.run(records).ics_content

    @mcp.tool()
    def tool_update_claim_status(
        db_path: str, voucher_id: str, status: str, notes: str = "", as_of_date: str = "", human_approved: bool = False
    ) -> Dict[str, Any]:
        """Update a tracked claim's lifecycle status (draft/sent/follow_up/escalated/resolved/rejected)."""
        tracker = ClaimTracker(db_path)
        return tracker.update_status(
            voucher_id=voucher_id, status=status, today=_resolve_date(as_of_date), notes=notes or None, human_approved=human_approved
        ).to_dict()

    @mcp.tool()
    def tool_check_overdue_escalations(
        db_path: str, overdue_days: int = 14, as_of_date: str = "", language: str = "auto"
    ) -> List[Dict[str, Any]]:
        """Check local SQLite tracker for rejected or overdue claims and draft regulatory escalation letters."""
        tracker = ClaimTracker(db_path)
        letters = tracker.generate_escalations(
            as_of=_resolve_date(as_of_date), overdue_days=overdue_days, language=language
        )
        return [letter.to_dict() for letter in letters]

    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
