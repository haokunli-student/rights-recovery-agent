"""Approval-gated claim packet and executive summary builders."""

from __future__ import annotations

from typing import List

from .models import AgentRunResult, ClaimPacket, EligibilityAssessment, VoucherRecord


def build_claim_packet(
    record: VoucherRecord, assessment: EligibilityAssessment
) -> ClaimPacket:
    """Generate a human-reviewable claim email / support script (never auto-sent)."""
    ref_id = (
        record.metadata.get("booking_ref")
        or record.metadata.get("order_id")
        or record.metadata.get("serial_number")
        or record.voucher_id
    )

    if assessment.rule_code == "WARRANTY_EXPIRING_SOON":
        subject = f"[Action Reminder] Pre-Expiry Hardware Check — {record.item_name}"
        body = "\n".join(
            [
                f"### Pre-Expiry Warranty Checklist ({record.item_name})",
                "",
                f"- **Provider**: {record.provider}",
                f"- **Reference / S/N**: `{ref_id}`",
                f"- **Warranty Expiry**: `{assessment.deadline_date}`",
                "",
                "**Suggested 5-Minute Inspection Before Expiry:**",
                "1. Check battery health / charging port stability.",
                "2. Check screen dead pixels, hinges, speakers, and Wi-Fi/Bluetooth.",
                "3. If any issue is found, submit a formal warranty repair request before the expiry date.",
            ]
        )
    else:
        subject = (
            f"Formal Claim Request ({assessment.rule_name}) — Ref {ref_id} "
            f"[{assessment.currency} {assessment.estimated_recovery:.2f}]"
        )
        evidence_lines = "\n".join(f"- [ ] {item}" for item in assessment.required_evidence)
        body = "\n".join(
            [
                f"Dear {record.provider} Customer Relations Team,",
                "",
                f"I am writing to submit a formal claim under **{assessment.rule_name}** regarding:",
                f"- **Item / Journey**: {record.item_name}",
                f"- **Reference / Order ID**: `{ref_id}`",
                f"- **Date**: {record.event_date}",
                f"- **Claimed Amount**: **{assessment.currency} {assessment.estimated_recovery:.2f}**",
                "",
                f"**Basis of Claim:**\n{assessment.reasoning}",
                "",
                "Please process this reimbursement/remediation to my original payment method or provide confirmation within 14 days.",
                "",
                "Best regards,",
                "[Your Full Name]",
                "[Your Contact Email / IBAN if required]",
                "",
                "---",
                "### Evidence Checklist (Attach Before Sending)",
                evidence_lines,
                "",
                "> **Guardrail Notice:** `approval_required=True`, `approved=False`. Review and confirm all personal details before sending.",
            ]
        )

    return ClaimPacket(
        voucher_id=record.voucher_id,
        provider=record.provider,
        subject=subject,
        body_markdown=body,
        attachments_checklist=list(assessment.required_evidence),
        estimated_recovery=assessment.estimated_recovery,
        currency=assessment.currency,
        approval_required=True,
        approved=False,
    )


def build_summary_markdown(result: AgentRunResult) -> str:
    """Render an executive Markdown dashboard of recoverable rights."""
    totals = ", ".join(
        f"**{curr} {amt:.2f}**" for curr, amt in sorted(result.total_recoverable_by_currency.items())
    ) or "**0.00**"

    lines: List[str] = [
        "# Personal Rights Recovery Report",
        "",
        f"- **Evaluation Date**: `{result.as_of_date}`",
        f"- **Vouchers Scanned**: `{len(result.records)}`",
        f"- **Actionable Claims / Alerts**: `{len(result.claim_packets)}`",
        f"- **Estimated Recoverable Total**: {totals}",
        "",
        "## Assessment Breakdown",
        "",
        "| Voucher | Provider | Rule | Status | Est. Recovery | Deadline |",
        "|---|---|---|---|---:|---|",
    ]

    record_map = {r.voucher_id: r for r in result.records}
    for assess in result.assessments:
        rec = record_map[assess.voucher_id]
        status = "ELIGIBLE" if assess.eligible else "NO_ACTION"
        recovery_str = (
            f"{assess.currency} {assess.estimated_recovery:.2f}"
            if assess.estimated_recovery > 0
            else "Alert Only" if assess.eligible else "-"
        )
        lines.append(
            f"| `{assess.voucher_id}` | {rec.provider} | {assess.rule_code} | "
            f"**{status}** | {recovery_str} | `{assess.deadline_date or '-'}` |"
        )

    lines.extend(["", "## Next Steps (Human Approval Required)"])
    for idx, packet in enumerate(result.claim_packets, start=1):
        lines.append(
            f"{idx}. **`{packet.voucher_id}` ({packet.provider})**: {packet.subject} "
            f"(`approved={packet.approved}`)"
        )

    return "\n".join(lines) + "\n"
