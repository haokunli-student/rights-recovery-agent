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
    claim_points: tuple = ()  # 索赔话术要点, appended to reasoning/claim packet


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
    # --- batch 3 (2027-01-01): 15 more everyday scenarios ---
    Scenario("cn_auto_renewal", "CN_AUTO_RENEWAL_REFUND", "会员自动续费未显著提醒退费（消法实施条例第十条）", 1095,
             ("auto_renewed_without_notice", "no_cancel_option", "renewal_not_used"), ("renewal_amount", "charged_amount"),
             ("自动续费扣款记录", "开通页/续费提醒截图", "取消入口截图与未使用证明"),
             claim_points=("强调续费前未以显著方式提醒", "续费后未实际使用服务", "要求原路退还并关闭免密")),
    Scenario("cn_broadband_cancel", "CN_BROADBAND_CANCEL", "宽带注销/携号转网被阻拦退费", 1095,
             ("cancel_blocked", "port_blocked", "prepaid_balance_withheld"), ("unused_amount", "prepaid_balance"),
             ("宽带/号码套餐合同", "注销或转网申请记录", "客服阻拦沟通记录与余额截图"),
             claim_points=("注销/转网是用户权利不得设置障碍", "预存余额应退还或抵扣", "要求给出书面处理时限")),
    Scenario("cn_flight_refund_fee", "CN_FLIGHT_REFUND_FEE", "机票非自愿退票手续费退还（民航旅客服务规定）", 1095,
             ("airline_caused_change", "involuntary_refund_fee_charged", "flight_cancelled_by_airline"), ("refund_fee", "charged_fee"),
             ("机票订单与退票记录", "航司航班变动/取消通知", "手续费扣款凭证"),
             claim_points=("非自愿退票不得收取退票费", "变动系航司原因", "要求退还已扣手续费")),
    Scenario("cn_ride_hailing", "CN_RIDE_HAILING_OVERCHARGE", "网约车绕路/多收费退还", 365,
             ("detour", "overcharged", "toll_double_charged"), ("overcharged_amount",),
             ("行程单与实际路线截图", "预估价与实付价对比", "平台客服沟通记录"),
             claim_points=("实际路线明显偏离导航推荐", "多收部分无依据", "要求退还差价")),
    Scenario("cn_shared_deposit", "CN_SHARED_DEPOSIT", "共享充电宝/单车押金不退", 1095,
             ("deposit_withheld", "business_closed", "refund_timeout"), ("deposit_amount", "balance"),
             ("押金缴纳凭证", "退押申请记录", "商家闭店/超时未退截图"),
             claim_points=("押金非消费款应全额退还", "已超承诺退款时限", "要求原路退回")),
    Scenario("cn_etc_duplicate", "CN_ETC_DUPLICATE", "ETC 重复扣费/多扣退还", 1095,
             ("duplicate_charge", "overcharged"), ("duplicate_amount", "overcharged_amount"),
             ("ETC 扣费流水", "通行记录", "银行/支付账单对比"),
             claim_points=("同一通行记录重复扣款", "要求核对流水并退还多扣", "保留申诉工单号")),
    Scenario("cn_wedding_deposit", "CN_WEDDING_DEPOSIT", "婚庆定金退还（民法典定金罚则）", 1095,
             ("service_not_provided", "business_closed", "merchant_breach"), ("deposit_amount",),
             ("婚庆合同与定金收据", "商家违约/闭店证据", "沟通记录"),
             claim_points=("商家未按约提供服务", "定金罚则下可主张双倍返还（估算按一倍保守计）", "先协商后 12315")),
    Scenario("cn_renovation_deposit", "CN_RENOVATION_DEPOSIT", "装修定金/预付款退还", 1095,
             ("service_not_provided", "merchant_breach", "business_closed"), ("deposit_amount", "unused_amount"),
             ("装修合同与付款凭证", "未施工/违约证据", "沟通记录"),
             claim_points=("未开工或商家违约应退定金预付款", "已发生费用需商家举证", "要求书面退款时限")),
    Scenario("cn_study_abroad", "CN_STUDY_ABROAD_REFUND", "留学/签证中介未履约退费", 1095,
             ("service_not_delivered", "refund_refused", "application_failed_by_agency"), ("unused_amount",),
             ("中介合同与付款凭证", "服务进度/未交付证明", "退费沟通记录"),
             ratio_keys=("used_milestones", "total_milestones"),
             claim_points=("未交付服务部分按比例退还", "已完成节点需中介举证", "合同退费条款如显失公平可争议")),
    Scenario("cn_pet_medical", "CN_PET_MEDICAL_REFUND", "宠物医疗预付/过度诊疗退费", 1095,
             ("refund_refused", "overcharged", "service_not_provided"), ("unused_amount", "overcharged_amount"),
             ("诊疗单与收费明细", "预付套餐合同", "沟通记录"),
             claim_points=("未消费预付应退", "无依据检查项目要求说明", "保留病历与处方")),
    Scenario("cn_car_rental_deposit", "CN_CAR_RENTAL_DEPOSIT", "租车押金无依据扣款退还", 1095,
             ("deposit_withheld", "unjustified_deduction"), ("withheld_amount", "deposit_amount"),
             ("租车合同", "取还车验车照片", "扣款明细与违章记录"),
             claim_points=("扣款需有合同依据与证据", "无违章无车损应全额退押", "要求逐项说明扣款")),
    Scenario("cn_movie_ticket", "CN_MOVIE_TICKET_REFUND", "电影票影院取消/未取票退票争议", 365,
             ("cinema_cancelled", "refund_refused_unused"), ("ticket_amount",),
             ("购票订单", "影院取消通知或未取票证明", "退票沟通记录"),
             claim_points=("影院取消应全额退票", "未取票未观影主张退改", "平台规则与消法冲突时以消法为准争议")),
    Scenario("cn_topup_missing", "CN_TOPUP_NOT_ARRIVED", "话费/游戏充值未到账退款", 1095,
             ("not_credited", "charged_no_delivery"), ("topup_amount", "charged_amount"),
             ("充值订单与扣款凭证", "到账查询截图", "客服工单记录"),
             claim_points=("已扣款未到账属未履行", "要求补到账或原路退款", "保留订单号与流水号")),
    Scenario("cn_beauty_card", "CN_BEAUTY_CARD_PREPAID", "美容美发/洗车年卡预付退款", 1095,
             ("business_closed", "refund_refused", "service_not_provided"), ("unused_amount", "balance"),
             ("年卡/会员合同与付款凭证", "剩余次数记录", "闭店或拒退沟通记录"),
             ratio_keys=("used_times", "total_times"),
             claim_points=("未消费次数按比例退还", "商家闭店或拒退", "赠送项目不影响本金退还主张")),
    Scenario("cn_maternity_center", "CN_MATERNITY_PREPAID", "月子中心/产后康复预付退款", 1095,
             ("refund_refused", "service_not_provided", "institution_closed"), ("unused_amount", "balance"),
             ("服务合同与付款凭证", "未入住/未消费证明", "退费沟通记录"),
             claim_points=("未实际入住消费应退预付款", "扣除合理费用需商家举证", "涉及人身健康服务更应诚信履行")),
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
    def _triggered(v) -> bool:
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return math.isfinite(v) and v > 0
        if isinstance(v, str):
            return v.strip().lower() in ("true", "yes", "1", "是")
        return False

    if not any(_triggered(record.metadata.get(k)) for k in sc.trigger_keys):
        return result(False, sc.rule_code + "_NO_TRIGGER", 0.0,
                      f"未检测到触发条件（{'/'.join(sc.trigger_keys)}），补充事实后可重新评估。")
    basis = _positive_amount(record, sc.amount_keys)
    if basis is None and sc.ratio_keys:
        used, total = (record.metadata.get(k) for k in sc.ratio_keys)
        if (isinstance(used, (int, float)) and not isinstance(used, bool)
                and isinstance(total, (int, float)) and not isinstance(total, bool)
                and math.isfinite(used) and math.isfinite(total) and total > 0):
            # Fully/over-used prepaid: nothing left to refund. Do NOT fall
            # back to the full paid amount (RSI round 1 bug).
            basis = record.paid_amount * max(total - used, 0) / total if used >= 0 else None
    if basis is None:
        # Explicit zero/negative amount in metadata means no claim basis;
        # only fall back to paid_amount when no amount was supplied at all.
        supplied = [record.metadata.get(k) for k in sc.amount_keys]
        if any(isinstance(v, (int, float)) and not isinstance(v, bool) for v in supplied):
            basis = 0.0
        else:
            basis = record.paid_amount
    if basis <= 0:
        return result(False, sc.rule_code + "_NO_BASIS", 0.0,
                      "触发条件成立但可主张基数为 0（已消费完毕或金额为零），无可退金额。")
    recovery = min(basis, record.paid_amount) * sc.multiplier
    points = ("索赔话术要点：" + "；".join(sc.claim_points) + "。") if sc.claim_points else ""
    return result(True, sc.rule_code, recovery,
                  f"{sc.rule_name}：触发条件成立，估算可主张 {record.currency} {recovery:.2f}"
                  f"（基数 {min(basis, record.paid_amount):.2f} × {sc.multiplier:g}），需人工审批后提交。{points}")


def load_cn_extended_demo_vouchers():
    """China scenario demo vouchers (batch 2 + batch 3, one per category)."""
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
        ("CN-RENEW-17", "cn_auto_renewal", "某视频会员", "自动续费年费", 298.0, {"auto_renewed_without_notice": True, "renewal_amount": 298.0}),
        ("CN-BB-18", "cn_broadband_cancel", "某运营商", "宽带预存余额", 600.0, {"cancel_blocked": True, "unused_amount": 420.0}),
        ("CN-FLT-19", "cn_flight_refund_fee", "某航司", "退票手续费", 1180.0, {"flight_cancelled_by_airline": True, "refund_fee": 236.0}),
        ("CN-RIDE-20", "cn_ride_hailing", "某网约车平台", "绕路多收费", 96.0, {"detour": True, "overcharged_amount": 38.0}),
        ("CN-SHARE-21", "cn_shared_deposit", "某共享充电宝", "押金", 99.0, {"refund_timeout": True, "deposit_amount": 99.0}),
        ("CN-ETC-22", "cn_etc_duplicate", "ETC 发行方", "重复扣费", 145.0, {"duplicate_charge": True, "duplicate_amount": 72.5}),
        ("CN-WED-23", "cn_wedding_deposit", "某婚庆公司", "婚庆定金", 10000.0, {"business_closed": True, "deposit_amount": 10000.0}),
        ("CN-RENO-24", "cn_renovation_deposit", "某装修公司", "装修定金", 20000.0, {"service_not_provided": True, "deposit_amount": 20000.0}),
        ("CN-ABROAD-25", "cn_study_abroad", "某留学中介", "申请服务费", 30000.0, {"refund_refused": True, "used_milestones": 1, "total_milestones": 4}),
        ("CN-PET-26", "cn_pet_medical", "某宠物医院", "绝育套餐预付", 1800.0, {"refund_refused": True, "unused_amount": 1200.0}),
        ("CN-RENTALCAR-27", "cn_car_rental_deposit", "某租车平台", "租车押金扣款", 3000.0, {"unjustified_deduction": True, "withheld_amount": 800.0}),
        ("CN-MOVIE-28", "cn_movie_ticket", "某影院", "电影票", 90.0, {"cinema_cancelled": True, "ticket_amount": 90.0}),
        ("CN-TOPUP-29", "cn_topup_missing", "某充值平台", "话费充值", 100.0, {"not_credited": True, "topup_amount": 100.0}),
        ("CN-BEAUTY-30", "cn_beauty_card", "某美容院", "美容年卡", 5000.0, {"business_closed": True, "used_times": 3, "total_times": 12}),
        ("CN-MAT-31", "cn_maternity_center", "某月子中心", "月子套餐预付", 42800.0, {"refund_refused": True, "unused_amount": 42800.0}),
    ]
    return [VoucherRecord(voucher_id=v, category=c, provider=p, item_name=i, currency="CNY",
                          paid_amount=a, event_date="2026-12-20", metadata=m)
            for v, c, p, i, a, m in rows]
