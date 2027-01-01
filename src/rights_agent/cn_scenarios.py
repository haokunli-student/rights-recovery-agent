"""China-mainland consumer scenarios (batch 2): prepaid, training, deposits, livestream, telecom, etc.

Metadata-driven, deterministic, approval-gated like the rest of the engine.
Recovery amounts are estimates capped at paid_amount unless a statute-based
multiplier applies (livestream false advertising: Consumer Law Art.55 treble).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional

from .models import EligibilityAssessment, VoucherRecord


@dataclass(frozen=True)
class Scenario:
    category: str
    rule_code: str
    rule_name: str
    window_days: int
    trigger_keys: tuple  # any truthy metadata key triggers eligibility
    amount_keys: tuple   # first positive metadata amount = claim basis
    evidence: tuple
    multiplier: float = 1.0
    ratio_keys: tuple = ()  # (used, total) -> unused ratio of paid


SCENARIOS: Dict[str, Scenario] = {s.category: s for s in [
    Scenario("cn_prepaid_card", "CN_PREPAID_REFUND", "预付卡/健身房预付退款（消法实施条例预付式消费）", 1095,
             ("business_closed", "refund_refused", "service_not_provided"), ("unused_amount", "balance"),
             ("预付卡/会员合同与付款凭证", "余额截图", "商家闭店/拒退沟通记录")),
    Scenario("cn_training", "CN_TRAINING_REFUND", "培训机构退费（未消课时按比例退还）", 1095,
             ("refund_refused", "institution_closed", "course_not_delivered"), ("unused_amount",),
             ("培训合同与发票", "课时消耗记录", "退费沟通记录"), ratio_keys=("used_lessons", "total_lessons")),
    Scenario("cn_property_fee", "CN_PROPERTY_OVERCHARGE", "物业费多收/重复收费退还", 1095,
             ("overcharged", "duplicate_charge"), ("overcharged_amount", "duplicate_amount"),
             ("物业费账单与缴费凭证", "收费标准公示照片", "重复扣款流水")),
    Scenario("cn_rental_deposit", "CN_RENTAL_DEPOSIT", "租房押金退还（民法典租赁合同）", 1095,
             ("deposit_withheld", "landlord_refused"), ("deposit_amount", "withheld_amount"),
             ("租赁合同", "押金收据/转账记录", "退房交接单与房屋照片")),
    Scenario("cn_livestream", "CN_LIVESTREAM_FRAUD", "直播购物虚假宣传三倍赔偿（消法第五十五条）", 1095,
             ("false_advertising", "counterfeit", "not_as_described"), ("claim_amount",),
             ("直播回放/截图与宣传承诺", "订单与付款凭证", "商品与宣传不符证据"), multiplier=3.0),
    Scenario("cn_telecom", "CN_TELECOM_UNAUTHORIZED", "电信套餐未告知扣费/擅自开通增值业务退费", 1095,
             ("unauthorized_charge", "auto_renewed_without_notice"), ("unauthorized_amount", "charged_amount"),
             ("话费账单明细", "套餐开通记录截图", "客服沟通记录")),
    Scenario("cn_parking", "CN_PARKING_OVERCHARGE", "停车收费多收/无依据收费退还", 365,
             ("overcharged", "no_price_display"), ("overcharged_amount",),
             ("停车缴费凭证", "收费标准公示照片", "进出场时间记录")),
    Scenario("cn_medical_beauty", "CN_MEDBEAUTY_PREPAID", "医疗美容预付未消费退款", 1095,
             ("service_not_provided", "refund_refused", "institution_closed"), ("unused_amount", "balance"),
             ("医美合同与付款凭证", "未消费项目清单", "机构资质/闭店信息")),
    Scenario("cn_game_minor", "CN_GAME_MINOR_RECHARGE", "未成年游戏充值退款（民法典限制民事行为能力）", 1095,
             ("minor_recharge",), ("recharge_amount",),
             ("未成年身份证明（监护人）", "充值流水", "游戏账号与设备使用记录")),
    Scenario("cn_secondhand", "CN_SECONDHAND_FRAUD", "二手平台欺诈/售假退款", 365,
             ("counterfeit", "fraud", "not_as_described"), ("claim_amount",),
             ("平台交易记录与聊天记录", "商品鉴定/验货报告", "付款凭证")),
    Scenario("cn_restaurant_prepaid", "CN_RESTAURANT_PREPAID", "餐饮预付/储值卡退款", 1095,
             ("business_closed", "refund_refused"), ("unused_amount", "balance"),
             ("储值卡与充值凭证", "余额截图", "闭店公告/沟通记录")),
    Scenario("cn_auto_repair", "CN_AUTO_REPAIR_OVERCHARGE", "汽车维修多收/未修收费退还", 1095,
             ("overcharged", "charged_not_repaired"), ("overcharged_amount",),
             ("维修工单与结算单", "报价单", "旧件/维修照片")),
    Scenario("cn_insurance_hesitation", "CN_INSURANCE_HESITATION", "保险犹豫期全额退保", 15,
             ("within_hesitation", "sales_misleading"), ("premium_amount",),
             ("保险合同与回执签收日期", "保费付款凭证", "销售误导证据（如有）")),
    Scenario("cn_event_ticket", "CN_EVENT_TICKET_REFUND", "演出/赛事取消退票", 365,
             ("event_cancelled", "event_postponed_refused"), ("ticket_amount",),
             ("购票订单", "取消/延期公告", "付款凭证")),
    Scenario("cn_hotel_cancel", "CN_HOTEL_CANCEL_FEE", "酒店取消全额扣费争议", 365,
             ("full_charge_on_cancel", "force_majeure_cancel"), ("charged_amount", "cancel_fee"),
             ("预订订单与取消政策截图", "扣款凭证", "不可抗力证明（如有）")),
    Scenario("cn_agency_fee", "CN_AGENCY_FEE_REFUND", "中介费退还（未促成/违规收费）", 1095,
             ("deal_not_closed", "illegal_charge"), ("agency_fee",),
             ("中介合同与收费凭证", "未促成交易证明", "沟通记录")),
]}


def _positive_amount(record: VoucherRecord, keys: tuple) -> Optional[float]:
    for k in keys:
        v = record.metadata.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0:
            return float(v)
    return None


def evaluate_cn_scenario(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    sc = SCENARIOS[record.category.lower()]
    event_dt = date.fromisoformat(str(record.event_date).strip()[:10])
    deadline = event_dt + timedelta(days=sc.window_days)
    evidence: List[str] = list(sc.evidence)

    def result(eligible: bool, code: str, amount: float, reasoning: str, confidence: str = "medium"):
        return EligibilityAssessment(
            voucher_id=record.voucher_id, eligible=eligible, rule_code=code,
            rule_name=sc.rule_name, estimated_recovery=round(amount, 2),
            currency=record.currency, confidence=confidence,
            deadline_date=deadline.isoformat(), reasoning=reasoning,
            required_evidence=evidence)

    if as_of > deadline:
        return result(False, sc.rule_code + "_EXPIRED", 0.0,
                      f"主张窗口已于 {deadline.isoformat()} 届满（{sc.window_days} 天），建议咨询 12315/律师确认时效中断事由。", "high")
    if not any(bool(record.metadata.get(k)) for k in sc.trigger_keys):
        return result(False, sc.rule_code + "_NO_TRIGGER", 0.0,
                      f"未检测到触发条件（{'/'.join(sc.trigger_keys)}），补充事实后可重新评估。")
    basis = _positive_amount(record, sc.amount_keys)
    if basis is None and sc.ratio_keys:
        used, total = (record.metadata.get(k) for k in sc.ratio_keys)
        if isinstance(used, (int, float)) and isinstance(total, (int, float)) and total > 0 and 0 <= used < total:
            basis = record.paid_amount * (total - used) / total
    if basis is None:
        basis = record.paid_amount
    recovery = min(basis, record.paid_amount) * sc.multiplier
    return result(True, sc.rule_code, recovery,
                  f"{sc.rule_name}：触发条件成立，估算可主张 {record.currency} {recovery:.2f}"
                  f"（基数 {min(basis, record.paid_amount):.2f} × {sc.multiplier:g}），需人工审批后提交。")


def load_cn_extended_demo_vouchers():
    """16 China scenario demo vouchers (one per new category)."""
    rows = [
        ("CN-GYM-01", "cn_prepaid_card", "某健身房", "年卡预付", 3600.0, {"business_closed": True, "unused_amount": 2400.0}),
        ("CN-TRAIN-02", "cn_training", "某培训机构", "Python 课程", 8000.0, {"refund_refused": True, "used_lessons": 10, "total_lessons": 40}),
        ("CN-PROP-03", "cn_property_fee", "某物业公司", "物业费重复扣款", 1200.0, {"duplicate_charge": True, "duplicate_amount": 600.0}),
        ("CN-RENT-04", "cn_rental_deposit", "房东", "租房押金", 4500.0, {"deposit_withheld": True, "deposit_amount": 4500.0}),
        ("CN-LIVE-05", "cn_livestream", "直播间商家", "宣称纯羊绒大衣", 899.0, {"false_advertising": True}),
        ("CN-TEL-06", "cn_telecom", "某运营商", "增值业务扣费", 30.0, {"unauthorized_charge": True, "unauthorized_amount": 30.0}),
        ("CN-PARK-07", "cn_parking", "某停车场", "停车多收费", 80.0, {"overcharged": True, "overcharged_amount": 50.0}),
        ("CN-MED-08", "cn_medical_beauty", "某医美机构", "光子嫩肤预付", 6000.0, {"refund_refused": True, "unused_amount": 4000.0}),
        ("CN-GAME-09", "cn_game_minor", "某游戏公司", "未成年充值", 2000.0, {"minor_recharge": True, "recharge_amount": 2000.0}),
        ("CN-USED-10", "cn_secondhand", "二手平台卖家", "售假耳机", 1200.0, {"counterfeit": True}),
        ("CN-FOOD-11", "cn_restaurant_prepaid", "某餐厅", "储值卡", 1000.0, {"business_closed": True, "balance": 650.0}),
        ("CN-CAR-12", "cn_auto_repair", "某汽修厂", "维修多收费", 3000.0, {"overcharged": True, "overcharged_amount": 800.0}),
        ("CN-INS-13", "cn_insurance_hesitation", "某保险公司", "重疾险首期保费", 5000.0, {"within_hesitation": True, "premium_amount": 5000.0}),
        ("CN-TICKET-14", "cn_event_ticket", "票务平台", "演唱会门票", 880.0, {"event_cancelled": True, "ticket_amount": 880.0}),
        ("CN-HOTEL-15", "cn_hotel_cancel", "某酒店", "取消全额扣费", 1200.0, {"full_charge_on_cancel": True, "charged_amount": 1200.0}),
        ("CN-AGENCY-16", "cn_agency_fee", "某中介", "租房中介费", 2250.0, {"deal_not_closed": True, "agency_fee": 2250.0}),
    ]
    return [VoucherRecord(voucher_id=v, category=c, provider=p, item_name=i, currency="CNY",
                          paid_amount=a, event_date="2026-12-20", metadata=m)
            for v, c, p, i, a, m in rows]
