"""Command-line interface for the Personal Rights Recovery Agent (China Mainland + International)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date
from pathlib import Path

from .evidence_pdf import (
    build_evidence_binder_html,
    build_evidence_binder_pdf,
    contains_cjk,
    has_reportlab_cjk_support,
)
from .orchestrator import RightsRecoveryAgent
from .parser import (
    load_cn_demo_vouchers,
    load_demo_vouchers,
    load_extended_demo_vouchers,
    load_vouchers_from_path,
    scan_voucher_directory,
)
from .tracker import ClaimTracker


def _safe_stem(voucher_id: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", voucher_id).strip("._")
    return stem or hashlib.sha256(voucher_id.encode()).hexdigest()[:12]

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rights-agent",
        description="Local-first Personal Rights Recovery Agent (China Mainland default + International).",
    )
    parser.add_argument(
        "--region",
        choices=["cn", "intl"],
        default="cn",
        help="Default region preset: cn (China Mainland, default) or intl (Overseas / EU / US).",
    )
    parser.add_argument(
        "--input",
        default="",
        help="Path to a .json/.txt/.md/.pdf file OR a local folder to batch-scan.",
    )
    parser.add_argument(
        "--no-recursive",
        action="store_true",
        help="When --input is a folder, only scan the top-level directory.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Fail immediately if any file in a scanned folder fails to parse.",
    )
    parser.add_argument(
        "--offline-demo",
        action="store_true",
        help="Run built-in demo vouchers (China 6 scenarios when --region cn, or EU/Intl 4 scenarios when --region intl).",
    )
    parser.add_argument(
        "--extended-demo",
        action="store_true",
        help="Run 8 full international demo vouchers (EU261, SNCF, JD, Warranty, Card Warranty, Subscription, Navigo, Baggage Delay).",
    )
    parser.add_argument(
        "--as-of",
        default="",
        help="Evaluation reference date in YYYY-MM-DD format (defaults to today).",
    )
    parser.add_argument(
        "--lang",
        choices=["auto", "zh", "en"],
        default="auto",
        help="Claim letter language: auto (by currency/platform), zh, or en.",
    )
    parser.add_argument(
        "--export-pdf-binders",
        action="store_true",
        help="Also generate claims/<voucher_id>_binder.pdf AND UTF-8 printable claims/<voucher_id>_binder.html in --out.",
    )
    parser.add_argument(
        "--track-db",
        default="",
        help="Optional path to a local SQLite database to persist claim statuses and check 14-day overdue escalations.",
    )
    parser.add_argument(
        "--out",
        default="",
        help="Output directory for summary.md, reminders.ics, state.json, and claims/*.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    skipped_files = []

    if args.extended_demo:
        records = load_extended_demo_vouchers()
    elif args.offline_demo or not args.input:
        records = load_cn_demo_vouchers() if args.region == "cn" else load_demo_vouchers()
    else:
        target = Path(args.input)
        if target.is_dir():
            scan = scan_voucher_directory(
                target,
                recursive=not args.no_recursive,
                skip_errors=not args.strict,
            )
            records = scan.records
            skipped_files = scan.skipped_files
        else:
            records = load_vouchers_from_path(target)

    agent = RightsRecoveryAgent(as_of=as_of, language=args.lang)
    result = agent.run(records)

    record_map = {r.voucher_id: r for r in result.records}
    assess_map = {a.voucher_id: a for a in result.assessments}

    escalations = []
    if args.track_db:
        tracker = ClaimTracker(args.track_db)
        for packet in result.claim_packets:
            tracker.upsert_from_packet(packet, assess_map[packet.voucher_id], today=as_of)
        escalations = tracker.generate_escalations(as_of=as_of, language=args.lang)

    if args.out:
        out_dir = Path(args.out)
        claims_dir = out_dir / "claims"
        claims_dir.mkdir(parents=True, exist_ok=True)

        (out_dir / "summary.md").write_text(result.summary_markdown, encoding="utf-8")
        (out_dir / "reminders.ics").write_text(result.ics_content, encoding="utf-8")
        (out_dir / "state.json").write_text(
            json.dumps(result.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        has_cjk_packet = False
        for packet in result.claim_packets:
            (claims_dir / f"{_safe_stem(packet.voucher_id)}.md").write_text(
                f"# {packet.subject}\n\n{packet.body_markdown}\n", encoding="utf-8"
            )
            if args.export_pdf_binders:
                rec = record_map[packet.voucher_id]
                assess = assess_map[packet.voucher_id]
                if contains_cjk(packet.subject + packet.body_markdown):
                    has_cjk_packet = True
                (claims_dir / f"{_safe_stem(packet.voucher_id)}_binder.html").write_text(
                    build_evidence_binder_html(rec, assess, packet), encoding="utf-8"
                )
                (claims_dir / f"{_safe_stem(packet.voucher_id)}_binder.pdf").write_bytes(
                    build_evidence_binder_pdf(rec, assess, packet)
                )

        for esc in escalations:
            (claims_dir / f"{_safe_stem(esc.voucher_id)}_escalation.md").write_text(
                f"# {esc.subject}\n\n{esc.body_markdown}\n", encoding="utf-8"
            )

        print(f"Saved Rights Recovery artifacts to: {out_dir}")
        print(f"Estimated recoverable totals: {result.total_recoverable_by_currency}")
        if args.export_pdf_binders and has_cjk_packet and not has_reportlab_cjk_support():
            print(
                "[Tip] Optional `reportlab` is not installed; companion UTF-8 printable HTML binders "
                "(*_binder.html) were generated for lossless Chinese rendering. "
                "For native Chinese PDF rendering, run: pip install -e \".[pdf-cjk]\""
            )
        if escalations:
            print(f"Generated {len(escalations)} overdue escalation draft(s).")
    else:
        print(result.summary_markdown)

    if skipped_files:
        print(f"\nSkipped {len(skipped_files)} file(s) during directory scan:")
        for item in skipped_files:
            print(f"- {item['file']}: {item['reason']}")


if __name__ == "__main__":
    main()
