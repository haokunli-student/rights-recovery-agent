"""Deterministic consumer-rights eligibility rules (EU261, Rail, Price Protection, Warranty, Credit Card Extended Warranty)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from .models import EligibilityAssessment, VoucherRecord


def _parse_iso_date(value: str) -> date:
    return date.fromisoformat(value.strip()[:10])


def _add_months(base: date, months: int) -> date:
    year = base.year + (base.month - 1 + months) // 12
    month = (base.month - 1 + months) % 12 + 1
    for day in (base.day, 30, 29, 28):
        try:
            return date(year, month, min(base.day, day))
        except ValueError:
            continue
    return date(year, month, 28)


def evaluate_eu261(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    delay_min = int(record.metadata.get("delay_minutes", 0))
    distance_km = int(record.metadata.get("distance_km", 0))
    cancelled = bool(record.metadata.get("cancelled", False))
    extraordinary = bool(record.metadata.get("extraordinary_circumstances", False))
    event_dt = _parse_iso_date(record.event_date)
    deadline_dt = _add_months(event_dt, 24)

    evidence = [
        "E-ticket / booking confirmation (PNR)",
        "Boarding pass or check-in confirmation",
        "Official delay/cancellation notice or arrival timestamp screenshot",
    ]

    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="EU261_EXPIRED",
            rule_name="EU Regulation 261/2004 (Flight Delay)",
            estimated_recovery=0.0,
            currency="EUR",
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Claim window (conservative 2-year baseline ending {deadline_dt.isoformat()}) has passed.",
            required_evidence=evidence,
        )

    if extraordinary:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="EU261_EXTRAORDINARY",
            rule_name="EU Regulation 261/2004 (Flight Delay)",
            estimated_recovery=0.0,
            currency="EUR",
            confidence="medium",
            deadline_date=deadline_dt.isoformat(),
            reasoning=(
                "Carrier cited extraordinary circumstances (e.g., severe weather or ATC restriction). "
                "Statutory cash compensation is typically exempt, though duty-of-care meal/hotel receipts may still be claimable."
            ),
            required_evidence=evidence + ["Meal/hotel receipts (duty of care)"],
        )

    if not cancelled and delay_min < 180:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="EU261_BELOW_THRESHOLD",
            rule_name="EU Regulation 261/2004 (Flight Delay)",
            estimated_recovery=0.0,
            currency="EUR",
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Arrival delay of {delay_min} min is below the 180-minute (3-hour) EU261 threshold.",
            required_evidence=evidence,
        )

    if distance_km <= 1500:
        comp = 250.0
        tier = "<= 1,500 km"
    elif distance_km <= 3500:
        comp = 400.0
        tier = "1,500 - 3,500 km"
    else:
        comp = 300.0 if (not cancelled and delay_min < 240) else 600.0
        tier = "> 3,500 km"

    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=True,
        rule_code="EU261_ELIGIBLE",
        rule_name="EU Regulation 261/2004 (Flight Delay / Cancellation)",
        estimated_recovery=comp,
        currency="EUR",
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning=(
            f"Flight delayed {delay_min} min (distance {distance_km} km, tier {tier}) with no extraordinary "
            f"circumstances flagged. Statutory fixed compensation is EUR {comp:.2f}."
        ),
        required_evidence=evidence,
    )


def evaluate_rail_delay(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    delay_min = int(record.metadata.get("delay_minutes", 0))
    provider_low = record.provider.lower()
    is_sncf = any(k in provider_low for k in ("sncf", "tgv", "intercites", "ouigo"))
    event_dt = _parse_iso_date(record.event_date)

    evidence = [
        "E-ticket / booking reference (Dossier Voyage)",
        "Delay certificate (Bulletin de retard) or carrier SMS/email notification",
    ]

    if is_sncf:
        rule_name = "SNCF Garantie G30 (Rail Delay Compensation)"
        deadline_dt = event_dt + timedelta(days=60)
        if delay_min >= 180:
            rate = 0.75
        elif delay_min >= 120:
            rate = 0.50
        elif delay_min >= 30:
            rate = 0.25
        else:
            rate = 0.0
    else:
        rule_name = "EU Regulation 2021/782 (Rail Passenger Rights)"
        deadline_dt = event_dt + timedelta(days=90)
        if delay_min >= 120:
            rate = 0.50
        elif delay_min >= 60:
            rate = 0.25
        else:
            rate = 0.0

    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="RAIL_EXPIRED",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Rail delay claim deadline ({deadline_dt.isoformat()}) has passed.",
            required_evidence=evidence,
        )

    if rate == 0.0:
        min_req = 30 if is_sncf else 60
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="RAIL_BELOW_THRESHOLD",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Delay of {delay_min} min is below the {min_req}-minute threshold for {rule_name}.",
            required_evidence=evidence,
        )

    recovery = round(record.paid_amount * rate, 2)
    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=True,
        rule_code="RAIL_DELAY_ELIGIBLE",
        rule_name=rule_name,
        estimated_recovery=recovery,
        currency=record.currency,
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning=(
            f"Train delayed {delay_min} min qualifies for a {int(rate * 100)}% refund on "
            f"{record.currency} {record.paid_amount:.2f} (= {record.currency} {recovery:.2f})."
        ),
        required_evidence=evidence,
    )


def evaluate_price_protection(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    purchase_dt = _parse_iso_date(record.event_date)
    window_days = int(record.metadata.get("protection_window_days", 7))
    deadline_dt = purchase_dt + timedelta(days=window_days)
    current_price = record.metadata.get("current_price")

    evidence = [
        "Original order invoice / order number",
        "Timestamped screenshot of the lower current listing price (same SKU)",
    ]

    if current_price is None:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="PP_NO_CURRENT_PRICE",
            rule_name="E-Commerce Price Protection (保价)",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="low",
            deadline_date=deadline_dt.isoformat(),
            reasoning="No current_price provided to compare against paid_amount.",
            required_evidence=evidence,
        )

    current_val = float(current_price)
    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="PP_EXPIRED",
            rule_name="E-Commerce Price Protection (保价)",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Price protection window ({window_days} days, ended {deadline_dt.isoformat()}) has expired.",
            required_evidence=evidence,
        )

    diff = round(record.paid_amount - current_val, 2)
    if diff <= 0:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="PP_NO_DROP",
            rule_name="E-Commerce Price Protection (保价)",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Current price ({record.currency} {current_val:.2f}) is not lower than paid amount ({record.currency} {record.paid_amount:.2f}).",
            required_evidence=evidence,
        )

    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=True,
        rule_code="PP_ELIGIBLE",
        rule_name="E-Commerce Price Protection (保价)",
        estimated_recovery=diff,
        currency=record.currency,
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning=(
            f"Price dropped by {record.currency} {diff:.2f} within the {window_days}-day protection window "
            f"(deadline {deadline_dt.isoformat()})."
        ),
        required_evidence=evidence,
    )


def evaluate_warranty(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    purchase_dt = _parse_iso_date(record.event_date)
    warranty_months = int(record.metadata.get("warranty_months", 24))
    reminder_window = int(record.metadata.get("reminder_window_days", 45))
    has_defect = bool(record.metadata.get("has_defect", False))
    expiry_dt = _add_months(purchase_dt, warranty_months)
    days_remaining = (expiry_dt - as_of).days

    evidence = [
        "Purchase invoice / receipt showing purchase date",
        "Device serial number (S/N)",
        "Photo or short video demonstrating the hardware defect (if claiming repair)",
    ]

    if days_remaining < 0:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="WARRANTY_EXPIRED",
            rule_name=f"Statutory / Brand Warranty ({warranty_months} Months)",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=expiry_dt.isoformat(),
            reasoning=f"Warranty expired on {expiry_dt.isoformat()}.",
            required_evidence=evidence,
        )

    if has_defect:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="WARRANTY_REPAIR_ELIGIBLE",
            rule_name=f"Statutory / Brand Warranty ({warranty_months} Months)",
            estimated_recovery=round(record.paid_amount, 2),
            currency=record.currency,
            confidence="high",
            deadline_date=expiry_dt.isoformat(),
            reasoning=(
                f"Active defect reported with {days_remaining} days of warranty remaining (expires {expiry_dt.isoformat()}). "
                f"Eligible for free repair, replacement, or refund up to {record.currency} {record.paid_amount:.2f}."
            ),
            required_evidence=evidence,
        )

    if days_remaining <= reminder_window:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="WARRANTY_EXPIRING_SOON",
            rule_name=f"Pre-Expiry Warranty Checkup ({warranty_months} Months)",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="medium",
            deadline_date=expiry_dt.isoformat(),
            reasoning=(
                f"Warranty expires in {days_remaining} days ({expiry_dt.isoformat()}). "
                "Recommended to run a quick hardware/battery diagnostic before coverage ends."
            ),
            required_evidence=evidence,
        )

    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=False,
        rule_code="WARRANTY_ACTIVE_OK",
        rule_name=f"Statutory / Brand Warranty ({warranty_months} Months)",
        estimated_recovery=0.0,
        currency=record.currency,
        confidence="high",
        deadline_date=expiry_dt.isoformat(),
        reasoning=f"Warranty is active ({days_remaining} days left) with no defect reported.",
        required_evidence=evidence,
    )


def evaluate_credit_card_warranty(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate Credit Card Extended Warranty benefits (extending manufacturer coverage)."""
    purchase_dt = _parse_iso_date(record.event_date)
    base_months = int(record.metadata.get("base_warranty_months", 12))
    extension_months = int(record.metadata.get("card_extension_months", 12))
    reminder_window = int(record.metadata.get("reminder_window_days", 45))
    has_defect = bool(record.metadata.get("has_defect", False))
    paid_with_card = bool(record.metadata.get("paid_with_card", True))
    card_name = str(record.metadata.get("card_name", record.provider))
    max_claim = record.metadata.get("max_claim_amount")

    base_expiry = _add_months(purchase_dt, base_months)
    extended_expiry = _add_months(purchase_dt, base_months + extension_months)
    days_remaining = (extended_expiry - as_of).days

    rule_name = f"Credit Card Extended Warranty ({card_name}, +{extension_months}m)"
    evidence = [
        "Original purchase receipt / invoice showing item & date",
        f"Credit card billing statement proving full payment via {card_name}",
        "Copy of the original manufacturer warranty terms",
        "Authorized service center repair estimate or non-repairable diagnostic letter",
    ]

    if not paid_with_card:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="CC_WARRANTY_NOT_PAID_WITH_CARD",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=extended_expiry.isoformat(),
            reasoning=(
                "Purchase was not charged to an eligible credit card; card extended warranty benefits "
                "require payment on the covered card."
            ),
            required_evidence=evidence,
        )

    if days_remaining < 0:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="CC_WARRANTY_EXPIRED",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=extended_expiry.isoformat(),
            reasoning=(
                f"Credit card extended warranty ({base_months}m base + {extension_months}m extension) "
                f"expired on {extended_expiry.isoformat()}."
            ),
            required_evidence=evidence,
        )

    capped_recovery = (
        round(min(record.paid_amount, float(max_claim)), 2)
        if max_claim is not None
        else round(record.paid_amount, 2)
    )

    if has_defect:
        if as_of <= base_expiry:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=True,
                rule_code="CC_WARRANTY_USE_BASE_FIRST",
                rule_name=rule_name,
                estimated_recovery=capped_recovery,
                currency=record.currency,
                confidence="high",
                deadline_date=base_expiry.isoformat(),
                reasoning=(
                    f"Item is still within its original {base_months}-month manufacturer warranty "
                    f"(ends {base_expiry.isoformat()}). Claim with the manufacturer first; {card_name} "
                    f"extended warranty remains active as backup through {extended_expiry.isoformat()}."
                ),
                required_evidence=evidence,
            )

        cap_note = (
            f" (capped at {record.currency} {float(max_claim):.2f} per-claim limit)"
            if max_claim is not None and float(max_claim) < record.paid_amount
            else ""
        )
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CC_WARRANTY_ELIGIBLE",
            rule_name=rule_name,
            estimated_recovery=capped_recovery,
            currency=record.currency,
            confidence="high",
            deadline_date=extended_expiry.isoformat(),
            reasoning=(
                f"Original {base_months}-month warranty ended on {base_expiry.isoformat()}, and defect "
                f"occurred inside the {card_name} +{extension_months}-month extension window "
                f"(valid until {extended_expiry.isoformat()}). Recoverable up to "
                f"{record.currency} {capped_recovery:.2f}{cap_note}."
            ),
            required_evidence=evidence,
        )

    if days_remaining <= reminder_window:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CC_WARRANTY_EXPIRING_SOON",
            rule_name=f"Pre-Expiry Credit Card Warranty Check ({card_name})",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="medium",
            deadline_date=extended_expiry.isoformat(),
            reasoning=(
                f"Credit card extended warranty via {card_name} expires in {days_remaining} days "
                f"({extended_expiry.isoformat()}). Run a quick device diagnostic before coverage lapses."
            ),
            required_evidence=evidence,
        )

    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=False,
        rule_code="CC_WARRANTY_ACTIVE_OK",
        rule_name=rule_name,
        estimated_recovery=0.0,
        currency=record.currency,
        confidence="high",
        deadline_date=extended_expiry.isoformat(),
        reasoning=(
            f"Credit card extended warranty is active until {extended_expiry.isoformat()} "
            f"({days_remaining} days left) with no defect reported."
        ),
        required_evidence=evidence,
    )


def evaluate_voucher(record: VoucherRecord, as_of: Optional[date] = None) -> EligibilityAssessment:
    """Dispatch voucher evaluation to the corresponding consumer-rights rule engine."""
    ref_date = as_of or date.today()
    cat = record.category.lower()
    if cat == "flight":
        return evaluate_eu261(record, ref_date)
    if cat == "rail":
        return evaluate_rail_delay(record, ref_date)
    if cat == "ecommerce":
        return evaluate_price_protection(record, ref_date)
    if cat == "warranty":
        return evaluate_warranty(record, ref_date)
    if cat in ("credit_card_warranty", "card_warranty"):
        return evaluate_credit_card_warranty(record, ref_date)
    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=False,
        rule_code="UNSUPPORTED_CATEGORY",
        rule_name="Unsupported Voucher Category",
        estimated_recovery=0.0,
        currency=record.currency,
        confidence="low",
        deadline_date=None,
        reasoning=f"Category '{record.category}' is not yet supported by the rule engine.",
        required_evidence=[],
    )
