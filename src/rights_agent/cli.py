"""Command-line interface for the Personal Rights Recovery Agent."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from .orchestrator import RightsRecoveryAgent
from .parser import load_demo_vouchers, load_vouchers_from_path, scan_voucher_directory


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rights-agent",
        description="Local-first Personal Rights Recovery Agent (EU261, Rail Delay, Price Protection, Warranty, Credit Card Extended Warranty).",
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
        help="Fail immediately if any file in a scanned folder fails to parse (e.g. missing pypdf).",
    )
    parser.add_argument(
        "--offline-demo",
        action="store_true",
        help="Run with 4 built-in realistic demo vouchers (no external files required).",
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
        "--out",
        default="",
        help="Output directory for summary.md, reminders.ics, state.json, and claims/*.md.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
    skipped_files = []

    if args.offline_demo or not args.input:
        records = load_demo_vouchers()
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

    if args.out:
        out_dir = Path(args.out)
        claims_dir = out_dir / "claims"
        claims_dir.mkdir(parents=True, exist_ok=True)

        (out_dir / "summary.md").write_text(result.summary_markdown, encoding="utf-8")
        (out_dir / "reminders.ics").write_text(result.ics_content, encoding="utf-8")
        (out_dir / "state.json").write_text(
            json.dumps(result.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        for packet in result.claim_packets:
            (claims_dir / f"{packet.voucher_id}.md").write_text(
                f"# {packet.subject}\n\n{packet.body_markdown}\n", encoding="utf-8"
            )
        print(f"Saved Rights Recovery artifacts to: {out_dir}")
        print(f"Estimated recoverable totals: {result.total_recoverable_by_currency}")
    else:
        print(result.summary_markdown)

    if skipped_files:
        print(f"\nSkipped {len(skipped_files)} file(s) during directory scan:")
        for item in skipped_files:
            print(f"- {item['file']}: {item['reason']}")


if __name__ == "__main__":
    main()
