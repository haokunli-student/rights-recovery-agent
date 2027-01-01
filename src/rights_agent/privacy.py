"""Local PII privacy redactor — masks sensitive personal data before sharing or external LLM use."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Tuple

# Ordered from most specific to least specific to avoid partial overlaps
_PII_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("IBAN", re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}[A-Z0-9]{11,30}(?![A-Za-z0-9])")),
    ("EMAIL", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    (
        "ID_CARD",
        re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"),
    ),
    ("BANK_CARD", re.compile(r"(?<!\d)(?:\d{4}[ -]?){3,4}\d{3,4}(?!\d)")),
    ("PHONE_CN", re.compile(r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d(?:[- ]?\d{4}){2}(?!\d)")),
]


@dataclass
class RedactionResult:
    redacted_text: str
    counts: Dict[str, int] = field(default_factory=dict)
    token_map: Dict[str, str] = field(default_factory=dict)

    @property
    def total_redacted(self) -> int:
        return sum(self.counts.values())

    def to_dict(self, include_token_map: bool = False) -> Dict[str, object]:
        # token_map contains raw PII; never serialize it by default.
        data = {"redacted_text": self.redacted_text, "counts": dict(self.counts)}
        if include_token_map:
            data["token_map"] = dict(self.token_map)
        data["total_redacted"] = self.total_redacted
        return data


def redact_pii(text: str) -> RedactionResult:
    """Locally detect and mask ID cards, phone numbers, bank cards, IBANs, and emails."""
    counts: Dict[str, int] = {}
    token_map: Dict[str, str] = {}
    reverse_lookup: Dict[str, str] = {}
    current = text

    for label, pattern in _PII_PATTERNS:
        def _repl(match: re.Match[str], _label: str = label) -> str:
            raw = match.group(0)
            # Skip short numeric strings that aren't true 16-19 digit bank cards
            if _label == "BANK_CARD":
                digits_only = re.sub(r"\D", "", raw)
                if not (16 <= len(digits_only) <= 19):
                    return raw
                # Order/transaction/waybill numbers are claim identifiers, not bank cards.
                before = match.string[max(0, match.start()-28):match.start()]
                claim_labels = [m.start() for m in re.finditer(r"(订单|交易号|运单|order|transaction|waybill)", before, re.I)]
                bank_labels = [m.start() for m in re.finditer(r"(银行卡|bank\s*card)", before, re.I)]
                if claim_labels and (not bank_labels or claim_labels[-1] > bank_labels[-1]):
                    return raw
            if raw in reverse_lookup:
                return reverse_lookup[raw]
            idx = counts.get(_label, 0) + 1
            counts[_label] = idx
            token = f"[{_label}_{idx}]"
            token_map[token] = raw
            reverse_lookup[raw] = token
            return token

        current = pattern.sub(_repl, current)

    return RedactionResult(redacted_text=current, counts=counts, token_map=token_map)


def restore_pii(redacted_text: str, token_map: Dict[str, str]) -> str:
    """Re-hydrate local PII tokens back into the final claim draft right before local export."""
    restored = redacted_text
    for token, original in token_map.items():
        restored = restored.replace(token, original)
    return restored
