"""Deterministic consumer-rights eligibility rules across transport, shopping, subscriptions, warranties, and card perks."""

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


def _detect_flight_regime(record: VoucherRecord) -> str:
    explicit = str(record.metadata.get("regime", "")).strip().upper()
    if explicit in ("EU261", "UK261", "US_DOT", "CAAC"):
        return explicit
    curr = record.currency.upper()
    prov = record.provider.lower()
    if curr == "GBP" or "british airways" in prov:
        return "UK261"
    if curr == "USD" or any(k in prov for k in ("united", "delta", "american airlines", "southwest", "jetblue")):
        return "US_DOT"
    if curr in ("CNY", "RMB") or any(k in prov for k in ("air china", "china eastern", "china southern", "国航", "东航", "南航")):
        return "CAAC"
    return "EU261"


def evaluate_eu261(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate flight delay/cancellation claims across EU261, UK261, US DOT, and CAAC."""
    regime = _detect_flight_regime(record)
    delay_min = int(record.metadata.get("delay_minutes", 0))
    distance_km = int(record.metadata.get("distance_km", 0))
    cancelled = bool(record.metadata.get("cancelled", False))
    extraordinary = bool(record.metadata.get("extraordinary_circumstances", False))
    event_dt = _parse_iso_date(record.event_date)

    evidence = [
        "E-ticket / booking confirmation (PNR)",
        "Boarding pass or check-in confirmation",
        "Official delay/cancellation notice or arrival timestamp screenshot",
    ]

    # US DOT Automatic Cash Refund Rule (2024+): 3h domestic / 6h international significant change or cancellation
    if regime == "US_DOT":
        is_intl = bool(record.metadata.get("international", distance_km > 4500))
        threshold = 360 if is_intl else 180
        deadline_dt = _add_months(event_dt, 12)
        rule_name = "US DOT Automatic Refund Rule (14 CFR Part 259)"
        if as_of > deadline_dt:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="USDOT_EXPIRED",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency=record.currency,
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=f"US DOT refund window ending {deadline_dt.isoformat()} has passed.",
                required_evidence=evidence,
            )
        if cancelled or delay_min >= threshold:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=True,
                rule_code="USDOT_REFUND_ELIGIBLE",
                rule_name=rule_name,
                estimated_recovery=round(record.paid_amount, 2),
                currency=record.currency,
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=(
                    f"Flight experienced a significant delay ({delay_min} min >= {threshold} min threshold) or cancellation. "
                    f"Under US DOT rules, passengers who decline rebooking are entitled to a full cash refund of "
                    f"{record.currency} {record.paid_amount:.2f} (not just travel vouchers)."
                ),
                required_evidence=evidence + ["Confirmation that rebooking/voucher was declined (if claiming refund)"],
            )
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="USDOT_BELOW_THRESHOLD",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Delay of {delay_min} min is below the US DOT {threshold}-minute threshold.",
            required_evidence=evidence,
        )

    # CAAC China Domestic Flight Delay Compensation (4-8h: ~200 CNY; >=8h: ~400 CNY when carrier-caused)
    if regime == "CAAC":
        deadline_dt = _add_months(event_dt, 12)
        rule_name = "中国民航航班延误经济补偿标准 (CAAC)"
        if as_of > deadline_dt:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CAAC_EXPIRED",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency="CNY",
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=f"航班延误申诉参考期限（{deadline_dt.isoformat()}）已过。",
                required_evidence=evidence,
            )
        if extraordinary:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CAAC_NON_CARRIER_CAUSE",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency="CNY",
                confidence="medium",
                deadline_date=deadline_dt.isoformat(),
                reasoning="天气、空管等非航司原因一般不发放现金补偿，但可申请延误证明用于信用卡延误险理赔。",
                required_evidence=evidence + ["航司官方延误证明（可用于信用卡延误险）"],
            )
        if delay_min >= 480:
            comp = 400.0
        elif delay_min >= 240:
            comp = 200.0
        else:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CAAC_BELOW_THRESHOLD",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency="CNY",
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=f"航班延误 {delay_min} 分钟，未达到国内主流航司 4 小时（240 分钟）补偿门槛。",
                required_evidence=evidence,
            )
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CAAC_ELIGIBLE",
            rule_name=rule_name,
            estimated_recovery=comp,
            currency="CNY",
            confidence="medium",
            deadline_date=deadline_dt.isoformat(),
            reasoning=(
                f"航司原因延误 {delay_min} 分钟，按国内主流航司标准（4-8 小时 200 元 / 8 小时以上 400 元）"
                f"预计可申请补偿 CNY {comp:.2f}。"
            ),
            required_evidence=evidence,
        )

    # EU261 or UK261
    is_uk = regime == "UK261"
    currency = "GBP" if is_uk else "EUR"
    rule_prefix = "UK261" if is_uk else "EU261"
    rule_name = (
        "UK261 Air Passenger Rights (Retained EC 261/2004)"
        if is_uk
        else "EU Regulation 261/2004 (Flight Delay / Cancellation)"
    )
    deadline_dt = _add_months(event_dt, 72 if is_uk else 24)

    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code=f"{rule_prefix}_EXPIRED",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Claim window ending {deadline_dt.isoformat()} has passed.",
            required_evidence=evidence,
        )

    if extraordinary:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code=f"{rule_prefix}_EXTRAORDINARY",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=currency,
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
            rule_code=f"{rule_prefix}_BELOW_THRESHOLD",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Arrival delay of {delay_min} min is below the 180-minute (3-hour) {rule_prefix} threshold.",
            required_evidence=evidence,
        )

    if distance_km <= 1500:
        comp = 220.0 if is_uk else 250.0
        tier = "<= 1,500 km"
    elif distance_km <= 3500:
        comp = 350.0 if is_uk else 400.0
        tier = "1,500 - 3,500 km"
    else:
        if not cancelled and delay_min < 240:
            comp = 260.0 if is_uk else 300.0
        else:
            comp = 520.0 if is_uk else 600.0
        tier = "> 3,500 km"

    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=True,
        rule_code=f"{rule_prefix}_ELIGIBLE",
        rule_name=rule_name,
        estimated_recovery=comp,
        currency=currency,
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning=(
            f"Flight delayed {delay_min} min (distance {distance_km} km, tier {tier}) with no extraordinary "
            f"circumstances flagged. Statutory fixed compensation is {currency} {comp:.2f}."
        ),
        required_evidence=evidence,
    )


def evaluate_rail_delay(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate rail delay claims for SNCF G30, Eurostar, DB Fernverkehr, and EU Rail 2021/782."""
    delay_min = int(record.metadata.get("delay_minutes", 0))
    provider_low = record.provider.lower()
    is_sncf = any(k in provider_low for k in ("sncf", "tgv", "intercites", "ouigo"))
    is_eurostar = "eurostar" in provider_low
    is_db = any(k in provider_low for k in ("deutsche bahn", "db ", "db fernverkehr", "ice"))
    event_dt = _parse_iso_date(record.event_date)

    evidence = [
        "E-ticket / booking reference (Dossier Voyage / Auftragnummer)",
        "Delay certificate (Bulletin de retard / Fahrgastrechte-Formular) or carrier notice",
    ]

    if is_sncf:
        rule_name = "SNCF Garantie G30 (Rail Delay Compensation)"
        deadline_dt = event_dt + timedelta(days=60)
        rate = 0.75 if delay_min >= 180 else (0.50 if delay_min >= 120 else (0.25 if delay_min >= 30 else 0.0))
        min_req = 30
    elif is_eurostar:
        rule_name = "Eurostar Delay Compensation Policy"
        deadline_dt = event_dt + timedelta(days=365)
        rate = 0.50 if delay_min >= 120 else (0.25 if delay_min >= 60 else 0.0)
        min_req = 60
    elif is_db:
        rule_name = "Deutsche Bahn Fahrgastrechte (EU 2021/782)"
        deadline_dt = event_dt + timedelta(days=365)
        rate = 0.50 if delay_min >= 120 else (0.25 if delay_min >= 60 else 0.0)
        min_req = 60
    else:
        rule_name = "EU Regulation 2021/782 (Rail Passenger Rights)"
        deadline_dt = event_dt + timedelta(days=90)
        rate = 0.50 if delay_min >= 120 else (0.25 if delay_min >= 60 else 0.0)
        min_req = 60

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


def evaluate_commuter_pass(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate regional commuter pass punctuality compensation (e.g. Paris Navigo / IDFM)."""
    months_below_target = int(record.metadata.get("months_below_punctuality", 0))
    line_name = str(record.metadata.get("line", "RER / Transilien"))
    deadline_str = str(record.metadata.get("campaign_deadline", ""))
    event_dt = _parse_iso_date(record.event_date)
    deadline_dt = _parse_iso_date(deadline_str) if deadline_str else (event_dt + timedelta(days=45))
    rule_name = "Commuter Pass Punctuality Compensation (Navigo / IDFM)"

    evidence = [
        "Navigo / Commuter Pass subscription proof (Attestation d'abonnement)",
        "Proof of home or work/school address along the impacted rail line",
    ]

    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="COMMUTER_CAMPAIGN_CLOSED",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"Punctuality refund campaign closed on {deadline_dt.isoformat()}.",
            required_evidence=evidence,
        )

    if months_below_target < 3:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="COMMUTER_BELOW_THRESHOLD",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"{line_name} had {months_below_target} month(s) below 80% punctuality (minimum 3 months required).",
            required_evidence=evidence,
        )

    # IDFM standard tiers: 3-5 months -> 0.5 month pass; 6-9 months -> 1.0 month; >=10 months -> 1.5 months
    multiplier = 1.5 if months_below_target >= 10 else (1.0 if months_below_target >= 6 else 0.5)
    recovery = round(record.paid_amount * multiplier, 2)
    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=True,
        rule_code="COMMUTER_PASS_ELIGIBLE",
        rule_name=rule_name,
        estimated_recovery=recovery,
        currency=record.currency,
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning=(
            f"Line {line_name} recorded {months_below_target} months below the 80% punctuality threshold, "
            f"qualifying for {multiplier}x monthly pass compensation ({record.currency} {recovery:.2f}) "
            f"before {deadline_dt.isoformat()}."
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


def evaluate_subscription_guard(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate free-trial cancellation reminders and accidental auto-renewal refunds."""
    event_dt = _parse_iso_date(record.event_date)
    mode = str(record.metadata.get("subscription_mode", "trial")).lower()  # "trial" | "charged"
    refund_window_days = int(record.metadata.get("refund_window_days", 14))
    reminder_window_days = int(record.metadata.get("reminder_window_days", 7))
    unused = bool(record.metadata.get("unused_after_renewal", True))
    rule_name = "Subscription Guard (Trial Cancel / Accidental Renewal Refund)"

    evidence = [
        "Subscription confirmation or renewal receipt",
        "Screenshot of cancellation action or account billing page",
    ]

    if mode == "charged":
        deadline_dt = event_dt + timedelta(days=refund_window_days)
        if as_of > deadline_dt:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="SUB_REFUND_EXPIRED",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency=record.currency,
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=f"Accidental renewal refund window ({refund_window_days} days, ended {deadline_dt.isoformat()}) has passed.",
                required_evidence=evidence,
            )
        if not unused:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="SUB_ALREADY_USED",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency=record.currency,
                confidence="medium",
                deadline_date=deadline_dt.isoformat(),
                reasoning="Service was actively used after renewal; full refund is unlikely unless merchant policy allows prorated cancellation.",
                required_evidence=evidence,
            )
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="SUB_RENEWAL_REFUND_ELIGIBLE",
            rule_name=rule_name,
            estimated_recovery=round(record.paid_amount, 2),
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=(
                f"Accidental auto-renewal of {record.currency} {record.paid_amount:.2f} on {record.event_date} "
                f"is unused and within the {refund_window_days}-day EU/platform withdrawal & refund window "
                f"(deadline {deadline_dt.isoformat()})."
            ),
            required_evidence=evidence,
        )

    # Trial mode: event_date is the trial end / first billing date
    days_until_bill = (event_dt - as_of).days
    if days_until_bill < 0:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="SUB_TRIAL_ENDED",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="medium",
            deadline_date=event_dt.isoformat(),
            reasoning=f"Trial ended on {event_dt.isoformat()}; switch subscription_mode to 'charged' if billed unexpectedly.",
            required_evidence=evidence,
        )
    if days_until_bill <= reminder_window_days:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="SUB_TRIAL_CANCEL_ALERT",
            rule_name=rule_name,
            estimated_recovery=round(record.paid_amount, 2),
            currency=record.currency,
            confidence="high",
            deadline_date=event_dt.isoformat(),
            reasoning=(
                f"Free trial auto-renews in {days_until_bill} day(s) on {event_dt.isoformat()} for "
                f"{record.currency} {record.paid_amount:.2f}. Cancel before billing to avoid unwanted charge."
            ),
            required_evidence=evidence,
        )
    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=False,
        rule_code="SUB_TRIAL_FAR",
        rule_name=rule_name,
        estimated_recovery=0.0,
        currency=record.currency,
        confidence="high",
        deadline_date=event_dt.isoformat(),
        reasoning=f"Trial billing date ({event_dt.isoformat()}) is {days_until_bill} days away.",
        required_evidence=evidence,
    )


def evaluate_credit_card_perk(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate credit card baggage delay, 90-day purchase protection, and rental car CDW."""
    perk_type = str(record.metadata.get("perk_type", "purchase_protection")).lower()
    card_name = str(record.metadata.get("card_name", record.provider))
    paid_with_card = bool(record.metadata.get("paid_with_card", True))
    event_dt = _parse_iso_date(record.event_date)
    max_claim = record.metadata.get("max_claim_amount")

    if not paid_with_card:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="CC_PERK_NOT_PAID_WITH_CARD",
            rule_name=f"Credit Card Benefit ({card_name})",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=None,
            reasoning="Eligible credit card benefits require paying with the covered card.",
            required_evidence=[],
        )

    if perk_type == "baggage_delay":
        delay_hours = float(record.metadata.get("baggage_delay_hours", 0))
        min_hours = float(record.metadata.get("min_delay_hours", 6))
        essentials = float(record.metadata.get("essentials_spent", record.paid_amount))
        deadline_dt = event_dt + timedelta(days=30)
        rule_name = f"Credit Card Baggage Delay Insurance ({card_name})"
        evidence = [
            "Airline Property Irregularity Report (PIR) from baggage desk",
            "Boarding pass and baggage claim tag",
            "Itemized receipts for essential clothing/toiletries purchased during delay",
            f"Credit card statement showing ticket payment via {card_name}",
        ]
        if as_of > deadline_dt:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CC_BAGGAGE_EXPIRED",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency=record.currency,
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=f"Baggage delay filing window (30 days, ended {deadline_dt.isoformat()}) has passed.",
                required_evidence=evidence,
            )
        if delay_hours < min_hours:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CC_BAGGAGE_BELOW_THRESHOLD",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency=record.currency,
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=f"Baggage delay of {delay_hours:.1f}h is below the {min_hours:.1f}h card policy threshold.",
                required_evidence=evidence,
            )
        cap = float(max_claim) if max_claim is not None else 400.0
        recovery = round(min(essentials, cap), 2)
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CC_BAGGAGE_DELAY_ELIGIBLE",
            rule_name=rule_name,
            estimated_recovery=recovery,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=(
                f"Checked baggage delayed {delay_hours:.1f}h (>= {min_hours:.1f}h). Essential purchases of "
                f"{record.currency} {essentials:.2f} are reimbursable up to {record.currency} {recovery:.2f}."
            ),
            required_evidence=evidence,
        )

    if perk_type == "rental_cdw":
        declined_agency_cdw = bool(record.metadata.get("declined_agency_cdw", True))
        damage_cost = float(record.metadata.get("damage_amount", record.paid_amount))
        deadline_dt = event_dt + timedelta(days=30)
        rule_name = f"Credit Card Rental Car CDW ({card_name})"
        evidence = [
            "Signed rental agreement showing agency CDW/LDW was declined",
            "Final rental invoice charged to the covered card",
            "Accident/damage report and itemized repair bill from rental agency",
        ]
        if not declined_agency_cdw:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CC_CDW_AGENCY_ACCEPTED",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency=record.currency,
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning="Card CDW generally requires declining the rental agency's own CDW waiver.",
                required_evidence=evidence,
            )
        if as_of > deadline_dt:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CC_CDW_EXPIRED",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency=record.currency,
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=f"CDW claim notification window (30 days, ended {deadline_dt.isoformat()}) has passed.",
                required_evidence=evidence,
            )
        recovery = round(min(damage_cost, float(max_claim)), 2) if max_claim is not None else round(damage_cost, 2)
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CC_RENTAL_CDW_ELIGIBLE",
            rule_name=rule_name,
            estimated_recovery=recovery,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=(
                f"Rental charged to {card_name} with agency CDW declined. Damage charge of "
                f"{record.currency} {damage_cost:.2f} is eligible for CDW coverage up to {record.currency} {recovery:.2f}."
            ),
            required_evidence=evidence,
        )

    # Default perk: 90-day Purchase Protection (theft / accidental damage)
    window_days = int(record.metadata.get("protection_days", 90))
    incident = str(record.metadata.get("incident_type", "accidental_damage"))
    deadline_dt = event_dt + timedelta(days=window_days)
    rule_name = f"Credit Card {window_days}-Day Purchase Protection ({card_name})"
    evidence = [
        "Original itemized purchase receipt",
        f"Credit card billing statement showing payment via {card_name}",
        "Photos of accidental damage or police report (if stolen)",
    ]
    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="CC_PURCHASE_PROT_EXPIRED",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"{window_days}-day purchase protection window ended on {deadline_dt.isoformat()}.",
            required_evidence=evidence,
        )
    cap = float(max_claim) if max_claim is not None else 1000.0
    recovery = round(min(record.paid_amount, cap), 2)
    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=True,
        rule_code="CC_PURCHASE_PROT_ELIGIBLE",
        rule_name=rule_name,
        estimated_recovery=recovery,
        currency=record.currency,
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning=(
            f"Incident ({incident}) occurred within {window_days} days of purchase on {card_name} "
            f"(deadline {deadline_dt.isoformat()}). Covered up to {record.currency} {recovery:.2f}."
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
    if cat == "commuter_pass":
        return evaluate_commuter_pass(record, ref_date)
    if cat == "ecommerce":
        return evaluate_price_protection(record, ref_date)
    if cat == "warranty":
        return evaluate_warranty(record, ref_date)
    if cat in ("credit_card_warranty", "card_warranty"):
        return evaluate_credit_card_warranty(record, ref_date)
    if cat == "subscription":
        return evaluate_subscription_guard(record, ref_date)
    if cat in ("credit_card_perk", "card_perk"):
        return evaluate_credit_card_perk(record, ref_date)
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
