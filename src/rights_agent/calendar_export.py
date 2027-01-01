"""RFC 5545 .ics calendar reminder generator for claim & warranty deadlines."""

from __future__ import annotations

from datetime import date, timedelta
from typing import List

from .models import CalendarReminder, EligibilityAssessment, VoucherRecord


def _escape_ics(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\r", "\\n")
        .replace("\n", "\\n")
    )


def build_reminders(
    records: List[VoucherRecord], assessments: List[EligibilityAssessment]
) -> List[CalendarReminder]:
    record_map = {r.voucher_id: r for r in records}
    reminders: List[CalendarReminder] = []

    for assess in assessments:
        if not assess.eligible or not assess.deadline_date:
            continue
        rec = record_map[assess.voucher_id]
        due = date.fromisoformat(assess.deadline_date)
        alert_day = due - timedelta(days=3)
        summary = f"[Rights Recovery] {rec.provider} - {assess.rule_code} deadline ({assess.deadline_date})"
        description = (
            f"Voucher: {rec.voucher_id} ({rec.item_name})\n"
            f"Rule: {assess.rule_name}\n"
            f"Est. Recovery: {assess.currency} {assess.estimated_recovery:.2f}\n"
            f"Details: {assess.reasoning}"
        )
        reminders.append(
            CalendarReminder(
                uid=f"{rec.voucher_id.lower()}@rights-recovery-agent.local",
                voucher_id=rec.voucher_id,
                summary=summary,
                description=description,
                due_date=alert_day.isoformat(),
            )
        )
    return reminders


def export_ics(reminders: List[CalendarReminder]) -> str:
    """Serialize CalendarReminder objects into an RFC 5545 .ics string."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//haokunli-student//rights-recovery-agent//EN",
        "CALSCALE:GREGORIAN",
    ]
    for rem in reminders:
        start_dt = date.fromisoformat(rem.due_date)
        end_dt = start_dt + timedelta(days=1)
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{rem.uid}",
                f"DTSTART;VALUE=DATE:{start_dt.strftime('%Y%m%d')}",
                f"DTEND;VALUE=DATE:{end_dt.strftime('%Y%m%d')}",
                f"SUMMARY:{_escape_ics(rem.summary)}",
                f"DESCRIPTION:{_escape_ics(rem.description)}",
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                "TRIGGER:-P1D",
                f"DESCRIPTION:{_escape_ics(rem.summary)}",
                "END:VALARM",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
