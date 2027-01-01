"""Deterministic consumer-rights eligibility rules (China Mainland + International)."""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Optional

from .cn_scenarios import SCENARIOS as _CN_SCENARIOS, evaluate_cn_scenario
from .models import EligibilityAssessment, VoucherRecord

_CN_AIRLINE_HINTS = (
    "air china",
    "china eastern",
    "china southern",
    "hainan airlines",
    "xiamen air",
    "shenzhen airlines",
    "sichuan airlines",
    "juneyao",
    "spring airlines",
    "国航",
    "东航",
    "南航",
    "海航",
    "厦航",
    "川航",
    "深航",
    "吉祥航空",
    "春秋航空",
)

_CN_RAIL_HINTS = ("12306", "中国铁路", "国铁", "高铁", "动车", "china railway")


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
    if curr in ("CNY", "RMB") or any(k in prov for k in _CN_AIRLINE_HINTS):
        return "CAAC"
    return "EU261"


def evaluate_eu261(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate flight delay/cancellation claims across CAAC (China), EU261, UK261, and US DOT."""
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

    if regime == "CAAC":
        deadline_dt = _add_months(event_dt, 12)
        rule_name = "中国民航航班延误/航变补偿标准 (CAAC)"
        cn_evidence = [
            "电子客票行程单 / 购票订单截图（含票号）",
            "登机牌或航旅纵横/航司官方延误证明",
            "航变通知短信或退改签费用截图（如申请免手续费退票）",
        ]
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
                required_evidence=cn_evidence,
            )
        if cancelled:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=True,
                rule_code="CAAC_FREE_REFUND_ELIGIBLE",
                rule_name=rule_name,
                estimated_recovery=round(record.paid_amount, 2),
                currency="CNY",
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=(
                    f"航班取消/非自愿航变，依中国民航规定可申请**全额免手续费退票**（CNY {record.paid_amount:.2f}）或免费签转；"
                    "若系航司原因且改签后延误超 4 小时，还可叠加申请延误补偿。"
                ),
                required_evidence=cn_evidence,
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
                reasoning="天气、空管等非航司原因一般不发放现金补偿，但可向航司开具延误证明用于国内信用卡延误险（2-4小时起赔）理赔。",
                required_evidence=cn_evidence + ["航司官方延误证明（用于信用卡延误险）"],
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
                reasoning=f"航班延误 {delay_min} 分钟，未达到国内主流航司 4 小时（240 分钟）现金补偿门槛。",
                required_evidence=cn_evidence,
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
                f"预计可申请补偿 CNY {comp:.2f}；如使用高端信用卡购票，还可同步核验信用卡航班延误险。"
            ),
            required_evidence=cn_evidence,
        )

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
    """Evaluate rail claims for China 12306, SNCF G30, Eurostar, Deutsche Bahn, and EU Rail 2021/782."""
    delay_min = int(record.metadata.get("delay_minutes", 0))
    cancelled = bool(record.metadata.get("cancelled", False))
    provider_low = record.provider.lower()
    is_cn_rail = record.currency.upper() in ("CNY", "RMB") or any(k in provider_low for k in _CN_RAIL_HINTS)
    event_dt = _parse_iso_date(record.event_date)

    if is_cn_rail:
        rule_name = "中国铁路 12306 晚点/停运免手续费退票规则"
        deadline_dt = event_dt + timedelta(days=30)
        cn_evidence = [
            "12306 订单详情截图（含订单号、车次与乘车日期）",
            "列车停运或晚点公告/短信通知截图",
            "如已被扣退票手续费，附扣费账单截图（可申请退还手续费）",
        ]
        if as_of > deadline_dt:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CN_RAIL_EXPIRED",
                rule_name=rule_name,
                estimated_recovery=0.0,
                currency="CNY",
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=f"12306 停运/晚点免手续费退票办理期限（{deadline_dt.isoformat()}）已过。",
                required_evidence=cn_evidence,
            )
        fee_charged = float(record.metadata.get("refund_fee_charged", 0.0))
        if cancelled or delay_min >= 30:
            recovery = round(fee_charged if fee_charged > 0 else record.paid_amount, 2)
            detail = (
                f"已被扣除的退票手续费 CNY {fee_charged:.2f}"
                if fee_charged > 0
                else f"全额票款 CNY {record.paid_amount:.2f}（免收 5%-20% 阶梯退票费）"
            )
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=True,
                rule_code="CN_RAIL_FREE_REFUND",
                rule_name=rule_name,
                estimated_recovery=recovery,
                currency="CNY",
                confidence="high",
                deadline_date=deadline_dt.isoformat(),
                reasoning=(
                    f"列车{'停运' if cancelled else f'晚点 {delay_min} 分钟'}，依铁路旅客运输规程可在 30 日内申请免手续费全额退票，"
                    f"预计可追回/免扣 {detail}。"
                ),
                required_evidence=cn_evidence,
            )
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="CN_RAIL_BELOW_THRESHOLD",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency="CNY",
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"列车晚点 {delay_min} 分钟且未停运，暂未触发免手续费全额退票条件。",
            required_evidence=cn_evidence,
        )

    is_sncf = any(k in provider_low for k in ("sncf", "tgv", "intercites", "ouigo"))
    is_eurostar = "eurostar" in provider_low
    is_db = any(k in provider_low for k in ("deutsche bahn", "db ", "db fernverkehr", "ice"))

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


def evaluate_cn_express(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate Mainland China express/courier claims (SF/JD/ZTO/YTO/EMS overtime, loss, or damage -> 12305)."""
    event_dt = _parse_iso_date(record.event_date)
    deadline_dt = event_dt + timedelta(days=30)
    issue_type = str(record.metadata.get("issue_type", "delay")).lower()
    overdue_hours = float(record.metadata.get("overdue_hours", 0))
    insured_value = float(record.metadata.get("insured_value", 0.0))
    shipping_fee = float(record.metadata.get("shipping_fee", record.paid_amount))
    rule_name = "中国快递延误/丢件/破损理赔规则（《快递暂行条例》/ 12305）"

    evidence = [
        "快递电子面单 / 运单号及运费支付凭证",
        "物流轨迹截图（显示超时送达或停滞异常）",
        "商品价值证明/购买发票及开箱破损照片（丢件或破损时必备）",
    ]

    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="CN_EXPRESS_EXPIRED",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency="CNY",
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"快递理赔建议申诉窗口（{deadline_dt.isoformat()}）已过。",
            required_evidence=evidence,
        )

    if issue_type in ("lost", "damaged"):
        if insured_value > 0:
            recovery = round(insured_value, 2)
            note = f"已保价 CNY {insured_value:.2f}，依《快递暂行条例》按保价金额全额/按损赔付。"
        else:
            recovery = round(record.paid_amount, 2)
            note = (
                f"未单独保价但有实际价值凭证（CNY {record.paid_amount:.2f}），可依据《民法典》与《快递暂行条例》主张按实际损失赔偿，"
                "如快递公司仅按 3-7 倍运费推诿，满 7 天可直接向国家邮政局 12305 申诉。"
            )
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CN_EXPRESS_LOSS_DAMAGE_ELIGIBLE",
            rule_name=rule_name,
            estimated_recovery=recovery,
            currency="CNY",
            confidence="high" if insured_value > 0 else "medium",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"快件发生{'遗失' if issue_type == 'lost' else '破损'}。{note}",
            required_evidence=evidence,
        )

    if overdue_hours >= 1:
        recovery = round(shipping_fee, 2)
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CN_EXPRESS_DELAY_ELIGIBLE",
            rule_name=rule_name,
            estimated_recovery=recovery,
            currency="CNY",
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=(
                f"快件超出承诺送达时效 {overdue_hours:.1f} 小时，可依据承运商时效承诺（如顺丰特快/京东特快超时退费）"
                f"申请退还基础运费 CNY {recovery:.2f} 或等额运费券。"
            ),
            required_evidence=evidence,
        )

    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=False,
        rule_code="CN_EXPRESS_NO_ISSUE",
        rule_name=rule_name,
        estimated_recovery=0.0,
        currency="CNY",
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning="未检测到超时（>=1小时）、丢件或破损异常。",
        required_evidence=evidence,
    )


def evaluate_cn_delivery(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate Mainland China food delivery claims (美团/饿了么 overtime or food-safety Law Art. 148)."""
    event_dt = _parse_iso_date(record.event_date)
    deadline_dt = event_dt + timedelta(days=15)
    issue_type = str(record.metadata.get("issue_type", "overtime")).lower()
    delay_min = int(record.metadata.get("delay_minutes", 0))
    rule_name = "国内即时配送超时 / 食品安全维权（美团/饿了么 / 《食品安全法》第148条）"

    evidence = [
        "外卖订单详情截图（含预计送达时间与实际送达时间）",
        "餐品异物/变质清晰照片或视频、就医记录（食安维权时必备）",
    ]

    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="CN_DELIVERY_EXPIRED",
            rule_name=rule_name,
            estimated_recovery=0.0,
            currency="CNY",
            confidence="high",
            deadline_date=deadline_dt.isoformat(),
            reasoning=f"外卖售后快速申诉参考期（{deadline_dt.isoformat()}）已过。",
            required_evidence=evidence,
        )

    if issue_type == "food_safety":
        statutory_min = round(max(1000.0, record.paid_amount * 10.0), 2)
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CN_DELIVERY_FOOD_SAFETY",
            rule_name=rule_name,
            estimated_recovery=statutory_min,
            currency="CNY",
            confidence="medium",
            deadline_date=deadline_dt.isoformat(),
            reasoning=(
                f"餐品存在食品安全问题（如异物/变质），依《食品安全法》第 148 条除要求退还餐费 CNY {record.paid_amount:.2f} 外，"
                f"还可主张价款十倍赔偿（不足 1000 元按 1000 元计，即最高 CNY {statutory_min:.2f}）。"
            ),
            required_evidence=evidence,
        )

    if delay_min >= 10:
        rate = 0.60 if delay_min >= 30 else (0.40 if delay_min >= 20 else 0.20)
        recovery = round(record.paid_amount * rate, 2)
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CN_DELIVERY_OVERTIME",
            rule_name=rule_name,
            estimated_recovery=recovery,
            currency="CNY",
            confidence="medium",
            deadline_date=deadline_dt.isoformat(),
            reasoning=(
                f"外卖超时 {delay_min} 分钟，若已含准时宝/慢必赔保障，预计可获约 {int(rate * 100)}% 餐费赔付"
                f"（CNY {recovery:.2f}）。"
            ),
            required_evidence=evidence,
        )

    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=False,
        rule_code="CN_DELIVERY_BELOW_THRESHOLD",
        rule_name=rule_name,
        estimated_recovery=0.0,
        currency="CNY",
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning=f"配送延迟 {delay_min} 分钟，未达准时宝 10 分钟起赔门槛。",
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
    """Evaluate E-Commerce Price Protection (保价) OR China 7-Day No-Reason Return (7天无理由退货)."""
    purchase_dt = _parse_iso_date(record.event_date)
    try:
        window_days = int(record.metadata.get("protection_window_days", 7))
    except (TypeError, ValueError):
        window_days = 7
    window_days = max(0, min(window_days, 365))
    deadline_dt = purchase_dt + timedelta(days=window_days)
    current_price = record.metadata.get("current_price")
    has_7d_return = bool(record.metadata.get("no_reason_return_7d", False))
    is_cn = record.currency.upper() in ("CNY", "RMB")

    evidence = [
        "原始订单号 / 购物凭证截图" if is_cn else "Original order invoice / order number",
        "同款同规格商品当前降价页面截图（含时间戳）"
        if is_cn
        else "Timestamped screenshot of the lower current listing price (same SKU)",
    ]

    # Check China 7-Day No-Reason Return when order explicitly carries "7天无理由退货" and no price drop is claimed
    if current_price is None and has_7d_return:
        return_deadline = purchase_dt + timedelta(days=7)
        return_evidence = [
            "平台订单详情截图（含订单号、实付金额与「7天无理由退货」服务保障标识）",
            "付款流水 / 微信或支付宝交易单号截图",
            "商品完好未使用或未激活的说明/截图",
        ]
        if as_of > return_deadline:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=False,
                rule_code="CN_7D_RETURN_EXPIRED",
                rule_name="中国网购 7 天无理由退货（《消法》第25条）",
                estimated_recovery=0.0,
                currency=record.currency,
                confidence="high",
                deadline_date=return_deadline.isoformat(),
                reasoning=f"7 天无理由退货参考期限（{return_deadline.isoformat()}）已过。",
                required_evidence=return_evidence,
            )
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="CN_7D_NO_REASON_RETURN",
            rule_name="中国网购 7 天无理由退货（《消法》第25条）",
            estimated_recovery=round(record.paid_amount, 2),
            currency=record.currency,
            confidence="high",
            deadline_date=return_deadline.isoformat(),
            reasoning=(
                f"订单明确载有「7天无理由退货」服务保障，且在 7 日退货窗口内（截止 {return_deadline.isoformat()}），"
                f"依据《中华人民共和国消费者权益保护法》第二十五条可申请全额退货退款 {record.currency} {record.paid_amount:.2f}。"
            ),
            required_evidence=return_evidence,
        )

    if current_price is None:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="PP_NO_CURRENT_PRICE",
            rule_name="E-Commerce Price Protection (电商保价)",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="low",
            deadline_date=deadline_dt.isoformat(),
            reasoning="No current_price provided to compare against paid_amount.",
            required_evidence=evidence,
        )

    try:
        current_val = float(current_price)
    except (TypeError, ValueError):
        current_val = float("nan")
    if isinstance(current_price, bool) or not math.isfinite(current_val) or current_val < 0:
        return EligibilityAssessment(voucher_id=record.voucher_id, eligible=False, rule_code="PP_INVALID_CURRENT_PRICE",
            rule_name="E-Commerce Price Protection (电商保价)", estimated_recovery=0.0, currency=record.currency,
            confidence="high", deadline_date=deadline_dt.isoformat(),
            reasoning="current_price must be a finite non-negative number.", required_evidence=evidence)
    if as_of > deadline_dt:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="PP_EXPIRED",
            rule_name="E-Commerce Price Protection (电商保价)",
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
            rule_name="E-Commerce Price Protection (电商保价)",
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
        rule_name="E-Commerce Price Protection (电商保价)",
        estimated_recovery=diff,
        currency=record.currency,
        confidence="high",
        deadline_date=deadline_dt.isoformat(),
        reasoning=(
            f"商品在 {window_days} 天保价期内降价 {record.currency} {diff:.2f}（截止 {deadline_dt.isoformat()}）。"
            if is_cn
            else f"Price dropped by {record.currency} {diff:.2f} within the {window_days}-day protection window (deadline {deadline_dt.isoformat()})."
        ),
        required_evidence=evidence,
    )


def evaluate_warranty(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    """Evaluate statutory/brand warranty; automatically applies China Sanbao (7d return / 15d exchange / 12m repair) for CNY."""
    purchase_dt = _parse_iso_date(record.event_date)
    is_cn = record.currency.upper() in ("CNY", "RMB") or bool(record.metadata.get("cn_sanbao", False))
    default_months = 12 if is_cn else 24
    warranty_months = int(record.metadata.get("warranty_months", default_months))
    reminder_window = int(record.metadata.get("reminder_window_days", 45))
    has_defect = bool(record.metadata.get("has_defect", False))
    expiry_dt = _add_months(purchase_dt, warranty_months)
    days_since_purchase = (as_of - purchase_dt).days
    days_remaining = (expiry_dt - as_of).days

    evidence = (
        ["购物发票 / 电商电子凭证", "设备序列号（SN 码）", "硬件性能故障照片或短视频"]
        if is_cn
        else [
            "Purchase invoice / receipt showing purchase date",
            "Device serial number (S/N)",
            "Photo or short video demonstrating the hardware defect (if claiming repair)",
        ]
    )

    if days_remaining < 0:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=False,
            rule_code="WARRANTY_EXPIRED",
            rule_name=f"{'国家三包质保' if is_cn else 'Statutory / Brand Warranty'} ({warranty_months}m)",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="high",
            deadline_date=expiry_dt.isoformat(),
            reasoning=f"Warranty expired on {expiry_dt.isoformat()}.",
            required_evidence=evidence,
        )

    if has_defect:
        if is_cn and days_since_purchase <= 7:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=True,
                rule_code="CN_SANBAO_7D_RETURN",
                rule_name="中国国家三包规定（7 日内性能故障免费退货）",
                estimated_recovery=round(record.paid_amount, 2),
                currency=record.currency,
                confidence="high",
                deadline_date=(purchase_dt + timedelta(days=7)).isoformat(),
                reasoning=(
                    f"购机仅 {days_since_purchase} 天即出现性能故障，依国家三包规定消费者有权直接选择"
                    f"**全额退货（CNY {record.paid_amount:.2f}）**、换货或免费修理。"
                ),
                required_evidence=evidence,
            )
        if is_cn and days_since_purchase <= 15:
            return EligibilityAssessment(
                voucher_id=record.voucher_id,
                eligible=True,
                rule_code="CN_SANBAO_15D_EXCHANGE",
                rule_name="中国国家三包规定（15 日内性能故障免费换新）",
                estimated_recovery=round(record.paid_amount, 2),
                currency=record.currency,
                confidence="high",
                deadline_date=(purchase_dt + timedelta(days=15)).isoformat(),
                reasoning=(
                    f"购机第 {days_since_purchase} 天出现性能故障，依国家三包规定有权要求商家**免费更换同型号全新机**"
                    f"（价值 CNY {record.paid_amount:.2f}）或免费修理。"
                ),
                required_evidence=evidence,
            )
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="WARRANTY_REPAIR_ELIGIBLE",
            rule_name=f"{'中国国家三包/品牌质保' if is_cn else 'Statutory / Brand Warranty'} ({warranty_months} Months)",
            estimated_recovery=round(record.paid_amount, 2),
            currency=record.currency,
            confidence="high",
            deadline_date=expiry_dt.isoformat(),
            reasoning=(
                f"设备仍在质保期内（剩余 {days_remaining} 天，截止 {expiry_dt.isoformat()}），可申请免费官方维修或换新（价值 {record.currency} {record.paid_amount:.2f}）。"
                if is_cn
                else f"Active defect reported with {days_remaining} days of warranty remaining (expires {expiry_dt.isoformat()}). Eligible for free repair, replacement, or refund up to {record.currency} {record.paid_amount:.2f}."
            ),
            required_evidence=evidence,
        )

    if days_remaining <= reminder_window:
        return EligibilityAssessment(
            voucher_id=record.voucher_id,
            eligible=True,
            rule_code="WARRANTY_EXPIRING_SOON",
            rule_name=f"{'质保到期前体检提醒' if is_cn else 'Pre-Expiry Warranty Checkup'} ({warranty_months} Months)",
            estimated_recovery=0.0,
            currency=record.currency,
            confidence="medium",
            deadline_date=expiry_dt.isoformat(),
            reasoning=(
                f"质保将于 {days_remaining} 天后（{expiry_dt.isoformat()}）到期，建议立即排查电池/屏幕/接口故障。"
                if is_cn
                else f"Warranty expires in {days_remaining} days ({expiry_dt.isoformat()}). Recommended to run a quick hardware/battery diagnostic before coverage ends."
            ),
            required_evidence=evidence,
        )

    return EligibilityAssessment(
        voucher_id=record.voucher_id,
        eligible=False,
        rule_code="WARRANTY_ACTIVE_OK",
        rule_name=f"{'中国国家三包/品牌质保' if is_cn else 'Statutory / Brand Warranty'} ({warranty_months} Months)",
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
    mode = str(record.metadata.get("subscription_mode", "trial")).lower()
    refund_window_days = int(record.metadata.get("refund_window_days", 14))
    reminder_window_days = int(record.metadata.get("reminder_window_days", 7))
    unused = bool(record.metadata.get("unused_after_renewal", True))
    is_cn = record.currency.upper() in ("CNY", "RMB")
    rule_name = "自动续费防坑（试用退订 / 误扣全额退款）" if is_cn else "Subscription Guard (Trial Cancel / Accidental Renewal Refund)"

    evidence = (
        ["微信/支付宝/App Store 自动扣款账单截图", "已关闭免密支付/自动续费的设置截图"]
        if is_cn
        else [
            "Subscription confirmation or renewal receipt",
            "Screenshot of cancellation action or account billing page",
        ]
    )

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
                f"{record.event_date} 发生的自动续费扣款 CNY {record.paid_amount:.2f} 尚未实际使用，处于 {refund_window_days} 天申诉窗口内（截止 {deadline_dt.isoformat()}），可联系客服全额退还。"
                if is_cn
                else f"Accidental auto-renewal of {record.currency} {record.paid_amount:.2f} on {record.event_date} is unused and within the {refund_window_days}-day withdrawal & refund window (deadline {deadline_dt.isoformat()})."
            ),
            required_evidence=evidence,
        )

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
                f"免费试用将在 {days_until_bill} 天后（{event_dt.isoformat()}）自动扣款 CNY {record.paid_amount:.2f}，请及时关闭免密续费。"
                if is_cn
                else f"Free trial auto-renews in {days_until_bill} day(s) on {event_dt.isoformat()} for {record.currency} {record.paid_amount:.2f}. Cancel before billing to avoid unwanted charge."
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


def _invalid(record, code, reasoning):
    return EligibilityAssessment(voucher_id=record.voucher_id, eligible=False, rule_code=code,
        rule_name="Invalid Voucher Data", estimated_recovery=0.0, currency=record.currency,
        confidence="high", deadline_date=None, reasoning=reasoning, required_evidence=[])

def evaluate_voucher(record: VoucherRecord, as_of: Optional[date] = None) -> EligibilityAssessment:
    """Dispatch voucher evaluation to the corresponding consumer-rights rule engine."""
    ref_date = as_of or date.today()
    # Adversarial-input guard: never let malformed amounts/dates produce a claim.
    if isinstance(record.paid_amount, bool) or not isinstance(record.paid_amount, (int, float)) or not math.isfinite(record.paid_amount) or record.paid_amount <= 0:
        return _invalid(record, "INVALID_AMOUNT", "paid_amount must be a finite positive number.")
    try:
        event_dt = _parse_iso_date(str(record.event_date))
    except Exception:
        return _invalid(record, "INVALID_DATE", "event_date must be ISO YYYY-MM-DD.")
    if event_dt > ref_date and (record.category.lower() in ("ecommerce", "warranty", "subscription", "cn_express", "cn_delivery") or record.category.lower() in _CN_SCENARIOS):
        return _invalid(record, "FUTURE_EVENT", "event_date is in the future for a purchase/shipment category.")
    cat = record.category.lower()
    if cat in _CN_SCENARIOS:
        return evaluate_cn_scenario(record, ref_date)
    if cat == "flight":
        return evaluate_eu261(record, ref_date)
    if cat == "rail":
        return evaluate_rail_delay(record, ref_date)
    if cat == "cn_express":
        return evaluate_cn_express(record, ref_date)
    if cat == "cn_delivery":
        return evaluate_cn_delivery(record, ref_date)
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
