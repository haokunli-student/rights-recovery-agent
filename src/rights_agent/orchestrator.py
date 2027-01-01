"""Stateful orchestrator for the Personal Rights Recovery Agent."""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

from .adapters import LiveVerificationService
from .calendar_export import build_reminders, export_ics
from .claims import build_claim_packet, build_summary_markdown
from .models import AgentRunResult, VoucherRecord
from .privacy import redact_pii
from .rules import evaluate_voucher


class RightsRecoveryAgent:
    """Executes the Ingest -> [Verify] -> Evaluate -> Draft Claims -> Export Reminders -> Summarize loop."""

    def __init__(
        self,
        as_of: Optional[date] = None,
        language: str = "auto",
        verifier: Optional[LiveVerificationService] = None,
    ) -> None:
        self.as_of = as_of or date.today()
        self.language = language
        self.verifier = verifier

    def run(self, records: List[VoucherRecord]) -> AgentRunResult:
        ids = [r.voucher_id for r in records]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"Duplicate voucher_id(s): {', '.join(dupes)}")
        result = AgentRunResult(as_of_date=self.as_of.isoformat(), records=list(records))
        result.log(
            "ingest",
            f"Loaded {len(records)} voucher(s) for rights evaluation.",
            {"voucher_ids": [r.voucher_id for r in records]},
        )

        if self.verifier is not None:
            verified_count = 0
            for rec in records:
                ver = self.verifier.verify_and_enrich(rec)
                if ver.verified:
                    verified_count += 1
            result.log(
                "verify",
                f"Live verification enriched {verified_count}/{len(records)} voucher(s).",
                {"verified_count": verified_count},
            )

        totals: Dict[str, float] = {}
        for rec in records:
            assess = evaluate_voucher(rec, as_of=self.as_of)
            result.assessments.append(assess)
            if assess.eligible and assess.estimated_recovery > 0:
                totals[assess.currency] = round(
                    totals.get(assess.currency, 0.0) + assess.estimated_recovery, 2
                )

        result.total_recoverable_by_currency = totals
        eligible_count = sum(1 for a in result.assessments if a.eligible)
        result.log(
            "evaluate",
            f"Evaluated {len(records)} vouchers; found {eligible_count} actionable item(s).",
            {"totals": totals},
        )

        record_map = {r.voucher_id: r for r in records}
        for assess in result.assessments:
            if assess.eligible:
                packet = build_claim_packet(
                    record_map[assess.voucher_id], assess, language=self.language
                )
                result.claim_packets.append(packet)

        result.log(
            "draft_claims",
            f"Generated {len(result.claim_packets)} approval-gated claim packet(s).",
            {
                "all_approval_gated": all(
                    p.approval_required and not p.approved for p in result.claim_packets
                ),
                "languages": [p.language for p in result.claim_packets],
            },
        )

        reminders = build_reminders(records, result.assessments)
        result.reminders = reminders
        result.ics_content = export_ics(reminders)
        result.log(
            "schedule_reminders",
            f"Exported {len(reminders)} deadline reminder(s) to RFC 5545 .ics format.",
        )

        result.summary_markdown = redact_pii(build_summary_markdown(result)).redacted_text
        for packet in result.claim_packets:
            packet.subject = redact_pii(packet.subject).redacted_text
            packet.body_markdown = redact_pii(packet.body_markdown).redacted_text
        result.log("summarize", "Synthesized executive Markdown rights recovery report.")

        return result
