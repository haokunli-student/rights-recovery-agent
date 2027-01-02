"""Hybrid privacy-preserving parser: deterministic regex first, optional redacted LLM fallback.

Flow:
1. Run deterministic `parse_voucher_text(raw_text)` (zero tokens, zero latency).
2. If high confidence, return immediately without calling any LLM.
3. If low confidence (e.g. amount == 0 or generic placeholder provider/item):
   a) Redact all PII locally via `redact_pii(raw_text)` (ID cards, phones, bank cards, IBANs, emails).
   b) Send ONLY the redacted text to a user-configured local Ollama or OpenAI-compatible API.
   c) Validate the extracted JSON fields strictly (finite amounts, valid ISO dates) and optionally
      restore PII tokens locally before handing off to deterministic `rules.py`.
"""

from __future__ import annotations

import json
import math
import re
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Callable, Dict, Optional, Tuple

from .models import VoucherRecord
from .parser import parse_voucher_text
from .privacy import redact_pii, restore_pii

_GENERIC_PROVIDERS = {"online store", "unknown airline", "retailer", "商家", ""}
_GENERIC_ITEMS = {"purchased item", "electronic device", "数码设备", "flight fl000", "rail ticket train-1", ""}

_SYSTEM_PROMPT = (
    "You are a strict receipt/voucher JSON extractor. Extract ONLY factual fields from the redacted text "
    "and return a single JSON object with keys: category (one of: flight, rail, ecommerce, warranty, "
    "credit_card_warranty, subscription, cn_express, cn_delivery, commuter_pass, credit_card_perk), "
    "provider (string), item_name (string), currency (CNY/EUR/USD/GBP), paid_amount (number), "
    "event_date (YYYY-MM-DD), metadata (object). Do NOT invent laws or compensation amounts."
)


@dataclass
class LlmFallbackConfig:
    base_url: str = "http://127.0.0.1:11434/v1/chat/completions"
    model: str = "qwen2.5:7b"
    api_key: str = ""
    timeout: float = 20.0
    restore_pii_locally: bool = True


@dataclass
class HybridParseResult:
    record: VoucherRecord
    used_llm: bool
    reason: str
    redacted_pii_counts: Dict[str, int] = field(default_factory=dict)
    raw_llm_json: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def needs_llm_fallback(record: VoucherRecord) -> Tuple[bool, str]:
    """Return (True, reason) when deterministic regex extraction looks incomplete."""
    if not math.isfinite(record.paid_amount) or record.paid_amount <= 0:
        return True, "paid_amount_missing_or_zero"
    if record.provider.strip().lower() in _GENERIC_PROVIDERS:
        return True, "generic_provider_placeholder"
    if record.item_name.strip().lower() in _GENERIC_ITEMS:
        return True, "generic_item_placeholder"
    return False, "high_confidence_regex"


def _extract_json_object(content: str) -> Dict[str, Any]:
    cleaned = content.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if brace:
            cleaned = brace.group(0)
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("LLM fallback response must be a JSON object.")
    return parsed


def _default_openai_transport(
    redacted_text: str,
    config: LlmFallbackConfig,
) -> str:
    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = f"Bearer {config.api_key}"

    body = json.dumps(
        {
            "model": config.model,
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": redacted_text},
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(config.base_url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=config.timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data["choices"][0]["message"]["content"])


def _safe_date_str(candidate: Any, fallback: str) -> str:
    raw = str(candidate or "").strip()[:10]
    try:
        date.fromisoformat(raw)
        return raw
    except ValueError:
        return fallback


def _safe_amount(candidate: Any, fallback: float) -> float:
    try:
        val = float(candidate)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(val) or val < 0:
        return fallback
    return round(val, 2)


def parse_with_privacy_llm_fallback(
    raw_text: str,
    *,
    voucher_id: Optional[str] = None,
    config: Optional[LlmFallbackConfig] = None,
    transport_fn: Optional[Callable[[str, LlmFallbackConfig], str]] = None,
    force_llm: bool = False,
) -> HybridParseResult:
    """Parse voucher text with regex first; only invoke PII-redacted LLM fallback when confidence is low."""
    base_record = parse_voucher_text(raw_text, voucher_id=voucher_id)
    should_fallback, reason = needs_llm_fallback(base_record)

    if not force_llm and not should_fallback:
        return HybridParseResult(
            record=base_record,
            used_llm=False,
            reason=reason,
        )

    if config is None and transport_fn is None:
        return HybridParseResult(
            record=base_record,
            used_llm=False,
            reason=f"{reason} (llm_not_configured)",
        )

    cfg = config or LlmFallbackConfig()
    redaction = redact_pii(raw_text)
    sender = transport_fn or _default_openai_transport

    raw_response = sender(redaction.redacted_text, cfg)
    extracted = _extract_json_object(raw_response)

    def _maybe_restore(val: str) -> str:
        return restore_pii(val, redaction.token_map) if cfg.restore_pii_locally else val

    merged_meta = dict(base_record.metadata)
    llm_meta = extracted.get("metadata")
    if isinstance(llm_meta, dict):
        for k, v in llm_meta.items():
            merged_meta[str(k)] = _maybe_restore(v) if isinstance(v, str) else v

    enhanced = VoucherRecord(
        voucher_id=base_record.voucher_id,
        category=str(extracted.get("category") or base_record.category).strip().lower(),
        provider=_maybe_restore(str(extracted.get("provider") or base_record.provider).strip()),
        item_name=_maybe_restore(str(extracted.get("item_name") or base_record.item_name).strip()),
        currency=str(extracted.get("currency") or base_record.currency).strip().upper(),
        paid_amount=_safe_amount(extracted.get("paid_amount"), base_record.paid_amount),
        event_date=_safe_date_str(extracted.get("event_date"), base_record.event_date),
        metadata=merged_meta,
    )

    return HybridParseResult(
        record=enhanced,
        used_llm=True,
        reason="llm_fallback_succeeded",
        redacted_pii_counts=dict(redaction.counts),
        raw_llm_json=extracted,
    )
