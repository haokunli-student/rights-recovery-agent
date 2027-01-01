"""Strongly typed data contracts for the Rights Recovery Agent."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class VoucherRecord:
    voucher_id: str
    category: str  # "flight" | "rail" | "ecommerce" | "warranty" | "credit_card_warranty"
    provider: str
    item_name: str
    currency: str
    paid_amount: float
    event_date: str  # ISO YYYY-MM-DD (flight/train date or purchase date)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EligibilityAssessment:
    voucher_id: str
    eligible: bool
    rule_code: str
    rule_name: str
    estimated_recovery: float
    currency: str
    confidence: str  # "high" | "medium" | "low"
    deadline_date: Optional[str]
    reasoning: str
    required_evidence: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ClaimPacket:
    voucher_id: str
    provider: str
    subject: str
    body_markdown: str
    attachments_checklist: List[str]
    estimated_recovery: float
    currency: str
    approval_required: bool = True
    approved: bool = False
    language: str = "en"  # "en" | "zh"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CalendarReminder:
    uid: str
    voucher_id: str
    summary: str
    description: str
    due_date: str  # ISO YYYY-MM-DD

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AgentRunResult:
    as_of_date: str
    records: List[VoucherRecord] = field(default_factory=list)
    assessments: List[EligibilityAssessment] = field(default_factory=list)
    claim_packets: List[ClaimPacket] = field(default_factory=list)
    reminders: List[CalendarReminder] = field(default_factory=list)
    total_recoverable_by_currency: Dict[str, float] = field(default_factory=dict)
    summary_markdown: str = ""
    ics_content: str = ""
    trace: List[Dict[str, Any]] = field(default_factory=list)

    def log(self, step: str, summary: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        self.trace.append(
            {
                "step": step,
                "summary": summary,
                "metadata": metadata or {},
            }
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
