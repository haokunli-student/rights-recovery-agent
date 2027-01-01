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
    # --- batch 4: food safety, transport fees, finance, auto/home ---
    Scenario("cn_food_safety", "CN_FOOD_SAFETY", "外卖/餐饮食品安全异物赔偿（食品安全法第一百四十八条）", 1095,
             ("foreign_object", "spoiled_food", "food_poisoning"), ("claim_amount",),
             ("异物/变质食品照片视频", "订单与付款凭证", "就医记录（如有）"), multiplier=10.0,
             claim_points=("食安法148条可主张价款十倍、不足一千按一千（估算按十倍保守计）", "保留食品实物与包装", "同步向市场监管投诉")),
    Scenario("cn_rail_refund_fee", "CN_RAIL_REFUND_FEE", "火车票停运/晚点退票费争议", 365,
             ("train_cancelled", "refund_fee_charged_on_cancel", "major_delay_refund"), ("refund_fee", "charged_fee"),
             ("12306 订单与退票记录", "停运/晚点公告", "退票费扣款凭证"),
             claim_points=("列车停运退票不应收退票费", "要求退还已扣费用", "保留车次与公告截图")),
    Scenario("cn_personal_training", "CN_PERSONAL_TRAINING_REFUND", "健身私教课未消课时退费（预付式消费）", 1095,
             ("refund_refused", "coach_left", "gym_closed"), ("unused_amount",),
             ("私教合同与付款凭证", "剩余课时记录", "教练离职/闭店证据"), ratio_keys=("used_lessons", "total_lessons"),
             claim_points=("未消课时按比例退还", "指定教练离职属服务重大变更", "合同概不退款条款可争议")),
    Scenario("cn_education_loan", "CN_EDUCATION_LOAN", "教育培训分期贷退费停贷争议", 1095,
             ("institution_closed", "course_not_delivered", "loan_without_consent"), ("unused_amount", "loan_balance"),
             ("培训合同与分期协议", "还款流水", "机构闭店/未开课证据"), ratio_keys=("used_lessons", "total_lessons"),
             claim_points=("未交付课程对应贷款应停止并退还已还部分", "要求机构与放贷方共同处理", "保留征信异议申诉权利")),
    Scenario("cn_mortgage_prepay", "CN_MORTGAGE_PREPAY_FEE", "房贷提前还款违约金争议", 1095,
             ("prepay_penalty_charged", "prepay_blocked"), ("penalty_amount", "charged_fee"),
             ("贷款合同提前还款条款", "违约金扣款凭证", "银行沟通记录"),
             claim_points=("违约金过高可请求调减", "合同未明确约定不得收取", "向金融监管投诉渠道同步反映")),
    Scenario("cn_credit_card_fee", "CN_CREDIT_CARD_FEE", "信用卡年费/分期手续费未告知退费", 1095,
             ("fee_without_notice", "annual_fee_not_waived_as_promised", "installment_fee_unclear"), ("fee_amount", "charged_amount"),
             ("信用卡账单明细", "开卡宣传/免年费承诺截图", "客服沟通记录"),
             claim_points=("收费前应明示费率与条件", "承诺免年费未兑现应退还", "要求退费并书面说明")),
    Scenario("cn_insurance_claim_denied", "CN_INSURANCE_CLAIM_DENIED", "保险理赔拒赔/拖延争议（保险法第二十三条）", 1095,
             ("claim_denied", "claim_delayed", "unreasonable_documents"), ("claim_amount", "denied_amount"),
             ("保险合同与理赔申请", "拒赔通知书", "医疗/事故证明材料"),
             claim_points=("保险人应在核定后及时赔付、拒赔须说明理由", "要求书面拒赔依据与条款对应", "可向金融监管投诉或诉讼")),
    Scenario("cn_auto_warranty", "CN_AUTO_WARRANTY", "汽车三包/保养套餐预付争议", 1095,
             ("repeated_repair", "warranty_refused", "maintenance_prepaid_unused"), ("unused_amount", "repair_amount"),
             ("购车发票与三包凭证", "维修记录", "保养套餐合同与剩余次数"),
             claim_points=("三包期内质量问题免费修理", "多次修理不好可主张更换退货（按三包规定）", "未用保养次数按比例退")),
    Scenario("cn_appliance_warranty", "CN_APPLIANCE_EXTENDED_WARRANTY", "家电延保服务未履行退费", 1095,
             ("warranty_service_refused", "provider_closed", "repair_charged_in_warranty"), ("unused_amount", "charged_amount"),
             ("延保合同与付款凭证", "报修记录", "收费凭证"), ratio_keys=("used_years", "total_years"),
             claim_points=("延保期内维修不应另收费", "服务商跑路按未用年限比例退", "保留报修工单号")),
    Scenario("cn_renovation_overcharge", "CN_RENOVATION_OVERCHARGE", "装修增项/多收费争议", 1095,
             ("unauthorized_addon", "overcharged", "work_not_done_charged"), ("overcharged_amount",),
             ("装修合同与预算清单", "增项确认单（或无确认证明）", "现场照片与结算单"),
             claim_points=("未经确认的增项不应收费", "未做项目不得结算", "要求逐项对账并退多收")),
    Scenario("cn_utility_prepaid", "CN_UTILITY_PREPAID_BALANCE", "水电燃气预付余额退还", 1095,
             ("balance_withheld", "account_closed_balance", "duplicate_charge"), ("unused_amount", "balance"),
             ("缴费账户与余额截图", "销户/过户记录", "缴费流水"),
             claim_points=("销户后预付余额应退还", "重复扣费应返还", "要求书面处理时限")),
    Scenario("cn_driving_school", "CN_DRIVING_SCHOOL_REFUND", "驾校退费（未培训课时退还）", 1095,
             ("refund_refused", "school_closed", "training_not_provided"), ("unused_amount",),
             ("驾校培训合同与收据", "培训进度记录", "退费沟通记录"), ratio_keys=("used_lessons", "total_lessons"),
             claim_points=("未培训部分按比例退还", "已发生考试费需驾校举证", "概不退款条款可争议")),

    # --- batch 5: education, elderly, digital, travel ---
    Scenario("cn_exam_training", "CN_EXAM_TRAINING_REFUND", "考公/考研培训退费（未消课时退还）", 1095,
             ("refund_refused", "institution_closed", "course_not_delivered"), ("unused_amount",),
             ("培训合同与付款凭证", "课时消耗记录", "退费沟通记录"), ratio_keys=("used_lessons", "total_lessons"),
             claim_points=("未消课时按比例退还", "保过承诺未兑现按合同主张", "协议班退费条款显失公平可争议")),
    Scenario("cn_early_education", "CN_EARLY_EDUCATION_PREPAID", "早教/托育预付退款", 1095,
             ("institution_closed", "refund_refused", "service_not_provided"), ("unused_amount", "balance"),
             ("入托/早教合同与付款凭证", "剩余课时/天数记录", "闭园公告或沟通记录"), ratio_keys=("used_lessons", "total_lessons"),
             claim_points=("未消费课时按比例退还", "机构闭园应全额退未用部分", "涉及未成年人服务更应诚信")),
    Scenario("cn_elderly_care", "CN_ELDERLY_CARE_PREPAID", "养老机构预付/押金退还", 1095,
             ("refund_refused", "institution_closed", "service_not_provided"), ("unused_amount", "deposit_amount"),
             ("入住合同与付款凭证", "退住结算单", "沟通记录"),
             claim_points=("退住后未消费预付与押金应退还", "扣费项目需合同依据", "老年人权益保护相关规定可援引")),
    Scenario("cn_game_account", "CN_GAME_ACCOUNT", "游戏账号封禁/抽卡纠纷退款主张", 1095,
             ("account_banned_unjustified", "gacha_probability_false", "service_terminated"), ("recharge_amount", "unused_amount"),
             ("账号充值流水", "封禁通知与申诉记录", "抽卡概率公示截图"),
             claim_points=("封禁需有依据并提供申诉渠道", "停服应退未消费虚拟货币对应金额", "概率公示与实际不符可向监管反映")),
    Scenario("cn_livestream_tip_minor", "CN_LIVESTREAM_TIP_MINOR", "未成年直播打赏退款（民法典限制民事行为能力）", 1095,
             ("minor_tipping",), ("tip_amount", "recharge_amount"),
             ("未成年身份证明（监护人）", "打赏/充值流水", "平台申诉记录"),
             claim_points=("限制民事行为能力人打赏超出年龄智力范围可撤销", "监护人未追认应返还", "保留设备与账号使用证据")),
    Scenario("cn_daigou", "CN_DAIGOU_REFUND", "代购/海淘假货或未发货退款", 1095,
             ("counterfeit", "not_shipped", "not_as_described"), ("claim_amount",),
             ("代购聊天与转账记录", "商品鉴定证据", "物流记录"),
             claim_points=("售假可主张退一赔三（消法55条，估算按一倍保守）", "未发货应全额退", "保留卖家身份信息")),
    Scenario("cn_visa_refusal", "CN_VISA_REFUSAL_REFUND", "签证拒签服务费退费争议", 1095,
             ("visa_refused", "refund_refused", "service_not_delivered"), ("unused_amount", "service_fee"),
             ("签证代办合同", "拒签通知", "费用明细与付款凭证"),
             claim_points=("使馆规费与服务费应区分", "未实际递交应退服务费", "合同拒签不退条款显失公平可争议")),
    Scenario("cn_scenic_ticket", "CN_SCENIC_TICKET_REFUND", "景区门票闭园/取消退票", 365,
             ("park_closed", "ticket_unused_refused", "event_cancelled"), ("ticket_amount",),
             ("购票订单", "闭园/取消公告", "付款凭证"),
             claim_points=("闭园取消应全额退票", "未使用门票主张退改", "保留公告截图")),
    Scenario("cn_phone_plan_upgrade", "CN_PHONE_PLAN_UPGRADE", "话费套餐擅自升档/捆绑扣费退费", 1095,
             ("unauthorized_upgrade", "bundled_charge", "cancel_blocked"), ("overcharged_amount", "charged_amount"),
             ("套餐变更记录", "话费账单明细", "客服沟通记录"),
             claim_points=("套餐变更须经用户同意", "擅自升档多收应退还并恢复原套餐", "向工信部申诉渠道同步反映")),
    Scenario("cn_data_overage", "CN_DATA_OVERAGE_FEE", "流量超额天价扣费争议", 1095,
             ("overage_without_warning", "overcharged"), ("overcharged_amount", "charged_amount"),
             ("流量使用与扣费明细", "提醒短信截图（或无提醒证明）", "客服沟通记录"),
             claim_points=("超额应及时提醒并可封顶", "未提醒产生的高额费用主张减免退还", "要求设置流量封顶")),
    Scenario("cn_cloud_subscription", "CN_CLOUD_SUBSCRIPTION_REFUND", "云服务/软件订阅自动续费退款", 1095,
             ("auto_renewed_without_notice", "service_terminated", "refund_refused"), ("renewal_amount", "unused_amount"),
             ("订阅扣款记录", "续费提醒截图", "未使用证明"),
             claim_points=("续费前应显著提醒", "停服未用期间按比例退", "要求关闭自动续费并原路退还")),
    Scenario("cn_homestay_cancel", "CN_HOMESTAY_CANCEL_FEE", "民宿/短租取消全额扣费争议", 365,
             ("full_charge_on_cancel", "host_cancelled", "not_as_described"), ("charged_amount", "cancel_fee"),
             ("预订订单与取消政策", "房东取消/房源不符证据", "扣款凭证"),
             claim_points=("房东取消应全额退并赔偿合理损失主张", "提前多日取消全额扣费显失公平可争议", "房源与描述不符可退")),

    # --- batch 6: remaining everyday domains ---
    Scenario("cn_charging_prepaid", "CN_CHARGING_PREPAID", "充电桩/充电卡预付余额退还", 1095,
             ("balance_withheld", "operator_closed", "refund_refused"), ("unused_amount", "balance"),
             ("充电账户余额截图", "充值凭证", "运营商闭店/拒退记录"),
             claim_points=("预付余额未消费应退还", "运营商退出应妥善清退", "要求原路退回")),
    Scenario("cn_shared_car", "CN_SHARED_CAR_DEPOSIT", "共享汽车押金/违章扣款争议", 1095,
             ("deposit_withheld", "unjustified_deduction"), ("withheld_amount", "deposit_amount"),
             ("用车订单与验车照片", "押金缴纳凭证", "扣款明细"),
             claim_points=("扣款需有违章或车损证据", "无依据应全额退押", "要求逐项说明")),
    Scenario("cn_property_parking", "CN_PROPERTY_PARKING_FEE", "小区车位费擅自涨价/重复收费", 1095,
             ("price_raised_without_procedure", "duplicate_charge", "overcharged"), ("overcharged_amount",),
             ("车位费缴费凭证", "涨价通知与公示照片", "业主大会决议（如有）"),
             claim_points=("收费调整应履行公示与业主程序", "多收部分应退还", "保留公示照片证据")),
    Scenario("cn_medbeauty_loan", "CN_MEDBEAUTY_LOAN", "医美分期贷未消费停贷退费", 1095,
             ("service_not_provided", "institution_closed", "loan_without_consent"), ("unused_amount", "loan_balance"),
             ("医美合同与分期协议", "还款流水", "未消费项目清单"),
             claim_points=("未消费项目对应贷款应停止", "诱导贷款可向监管反映", "要求机构与放贷方共同处理")),
    Scenario("cn_ticket_scalping", "CN_TICKET_SCALPING", "黄牛票加价/假票退款", 365,
             ("counterfeit_ticket", "ticket_not_delivered", "price_gouging"), ("claim_amount", "ticket_amount"),
             ("购票聊天与转账记录", "假票/未出票证据", "卖家信息"),
             claim_points=("假票未出票应全额退", "加价倒票可向监管举报", "保留卖家身份与流水")),
    Scenario("cn_home_cleaning", "CN_HOME_CLEANING_PREPAID", "家政保洁预付未服务退款", 1095,
             ("service_not_provided", "business_closed", "refund_refused"), ("unused_amount", "balance"),
             ("家政服务合同与付款凭证", "剩余次数记录", "沟通记录"), ratio_keys=("used_times", "total_times"),
             claim_points=("未服务次数按比例退还", "商家闭店应退未用部分", "赠送次数不影响本金主张")),
    Scenario("cn_photography_prepaid", "CN_PHOTOGRAPHY_PREPAID", "写真/婚纱摄影预付退款", 1095,
             ("service_not_provided", "business_closed", "refund_refused"), ("unused_amount", "deposit_amount"),
             ("摄影合同与付款凭证", "未拍摄证明", "沟通记录"),
             claim_points=("未拍摄应退预付款", "已选片等已发生费用需商家举证", "底片另收费应在合同明示")),
    Scenario("cn_pet_boarding", "CN_PET_BOARDING_PREPAID", "宠物寄养/洗护预付退款", 1095,
             ("service_not_provided", "refund_refused", "business_closed"), ("unused_amount", "balance"),
             ("寄养/洗护套餐合同", "剩余天数/次数记录", "沟通记录"), ratio_keys=("used_times", "total_times"),
             claim_points=("未消费部分按比例退还", "寄养期间宠物受伤另行主张", "保留交接照片")),
    Scenario("cn_moving_overcharge", "CN_MOVING_OVERCHARGE", "搬家服务坐地起价/多收费", 365,
             ("price_raised_onsite", "overcharged", "items_damaged"), ("overcharged_amount",),
             ("搬家报价单/订单", "实际收费凭证", "物品损坏照片"),
             claim_points=("报价后不得坐地起价", "多收部分应退还", "损坏物品按约赔偿主张")),
    Scenario("cn_funeral_prepaid", "CN_FUNERAL_PREPAID", "殡葬服务预付/多收费争议", 1095,
             ("overcharged", "service_not_provided", "refund_refused"), ("overcharged_amount", "unused_amount"),
             ("服务合同与收费明细", "付款凭证", "沟通记录"),
             claim_points=("收费项目应明示并与合同一致", "未提供服务不得收费", "可向民政/市场监管反映")),

]}


def _positive_amount(record: VoucherRecord, keys: tuple) -> Optional[float]:
    for k in keys:
        v = record.metadata.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0:
            return float(v)
    return None


def evaluate_cn_scenario(record: VoucherRecord, as_of: date) -> EligibilityAssessment:
    sc = SCENARIOS[record.category.lower()]
    try:
        event_dt = date.fromisoformat(str(record.event_date).strip()[:10])
    except (ValueError, TypeError):
        return EligibilityAssessment(
            voucher_id=record.voucher_id, eligible=False,
            rule_code=sc.rule_code + "_INVALID_DATE", rule_name=sc.rule_name,
            estimated_recovery=0.0, currency=record.currency, confidence="high",
            deadline_date=as_of.isoformat(),
            reasoning="事件日期无法解析，请核对凭证日期后重新评估。",
            required_evidence=list(sc.evidence))
    try:
        deadline = event_dt + timedelta(days=sc.window_days)
    except OverflowError:
        deadline = date.max
    evidence: List[str] = list(sc.evidence)

    def result(eligible: bool, code: str, amount: float, reasoning: str, confidence: str = "medium"):
        return EligibilityAssessment(
            voucher_id=record.voucher_id, eligible=eligible, rule_code=code,
            rule_name=sc.rule_name, estimated_recovery=round(amount, 2),
            currency=record.currency, confidence=confidence,
            deadline_date=deadline.isoformat(), reasoning=reasoning,
            required_evidence=evidence)

    if event_dt > as_of:
        return result(False, sc.rule_code + "_FUTURE_DATE", 0.0,
                      "事件日期在评估日之后，请核对凭证日期。", "high")
    paid = record.paid_amount
    if (not isinstance(paid, (int, float))) or isinstance(paid, bool) \
            or not math.isfinite(paid) or paid <= 0 or paid > 1e12:
        return result(False, sc.rule_code + "_INVALID_AMOUNT", 0.0,
                      "实付金额无效（非正数、非有限或超出合理范围），请核对凭证金额。", "high")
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

        ("CN-FOODSAFE-32", "cn_food_safety", "某外卖商家", "吃出异物餐品", 48.0, {"foreign_object": True}),
        ("CN-RAILFEE-33", "cn_rail_refund_fee", "中国铁路 12306", "停运退票费", 553.0, {"train_cancelled": True, "refund_fee": 55.3}),
        ("CN-PT-34", "cn_personal_training", "某健身房", "私教课", 12000.0, {"coach_left": True, "used_lessons": 8, "total_lessons": 24}),
        ("CN-EDULOAN-35", "cn_education_loan", "某培训机构", "分期贷课程", 19800.0, {"institution_closed": True, "used_lessons": 2, "total_lessons": 20}),
        ("CN-MORT-36", "cn_mortgage_prepay", "某银行", "提前还款违约金", 300000.0, {"prepay_penalty_charged": True, "penalty_amount": 6000.0}),
        ("CN-CCFEE-37", "cn_credit_card_fee", "某银行信用卡", "年费", 800.0, {"annual_fee_not_waived_as_promised": True, "fee_amount": 800.0}),
        ("CN-INSCLAIM-38", "cn_insurance_claim_denied", "某保险公司", "住院理赔", 20000.0, {"claim_denied": True, "denied_amount": 20000.0}),
        ("CN-AUTOW-39", "cn_auto_warranty", "某4S店", "保养套餐", 6000.0, {"maintenance_prepaid_unused": True, "unused_amount": 4000.0}),
        ("CN-APPL-40", "cn_appliance_warranty", "某延保服务商", "冰箱延保", 899.0, {"provider_closed": True, "used_years": 1, "total_years": 5}),
        ("CN-RENOV-41", "cn_renovation_overcharge", "某装修公司", "未经确认增项", 85000.0, {"unauthorized_addon": True, "overcharged_amount": 12000.0}),
        ("CN-UTIL-42", "cn_utility_prepaid", "某燃气公司", "预付余额", 500.0, {"balance_withheld": True, "balance": 386.0}),
        ("CN-DRIVE-43", "cn_driving_school", "某驾校", "C1培训", 4500.0, {"refund_refused": True, "used_lessons": 5, "total_lessons": 20}),

        ("CN-EXAM-44", "cn_exam_training", "某考公培训", "协议班", 26800.0, {"refund_refused": True, "used_lessons": 10, "total_lessons": 60}),
        ("CN-EARLY-45", "cn_early_education", "某托育机构", "托育年付", 36000.0, {"institution_closed": True, "used_lessons": 40, "total_lessons": 200}),
        ("CN-ELDER-46", "cn_elderly_care", "某养老院", "入住押金", 50000.0, {"refund_refused": True, "deposit_amount": 50000.0}),
        ("CN-GACC-47", "cn_game_account", "某游戏公司", "账号封禁", 3000.0, {"account_banned_unjustified": True, "unused_amount": 1200.0}),
        ("CN-TIP-48", "cn_livestream_tip_minor", "某直播平台", "未成年打赏", 5000.0, {"minor_tipping": True, "tip_amount": 5000.0}),
        ("CN-DAIGOU-49", "cn_daigou", "某代购", "代购包", 6800.0, {"counterfeit": True}),
        ("CN-VISA-50", "cn_visa_refusal", "某签证代办", "签证服务费", 1500.0, {"visa_refused": True, "service_fee": 800.0}),
        ("CN-SCENIC-51", "cn_scenic_ticket", "某景区", "门票", 240.0, {"park_closed": True, "ticket_amount": 240.0}),
        ("CN-PLAN-52", "cn_phone_plan_upgrade", "某运营商", "套餐升档多收", 199.0, {"unauthorized_upgrade": True, "overcharged_amount": 100.0}),
        ("CN-DATA-53", "cn_data_overage", "某运营商", "流量超额扣费", 600.0, {"overage_without_warning": True, "overcharged_amount": 550.0}),
        ("CN-CLOUD-54", "cn_cloud_subscription", "某云服务商", "云盘年费续费", 298.0, {"auto_renewed_without_notice": True, "renewal_amount": 298.0}),
        ("CN-HOME-55", "cn_homestay_cancel", "某民宿平台", "民宿取消扣费", 900.0, {"host_cancelled": True, "charged_amount": 900.0}),

        ("CN-CHARGE-56", "cn_charging_prepaid", "某充电运营商", "充电卡余额", 300.0, {"operator_closed": True, "balance": 212.0}),
        ("CN-SHARECAR-57", "cn_shared_car", "某共享汽车", "押金扣款", 1000.0, {"unjustified_deduction": True, "withheld_amount": 500.0}),
        ("CN-PPARK-58", "cn_property_parking", "某物业公司", "车位费涨价多收", 3600.0, {"price_raised_without_procedure": True, "overcharged_amount": 1200.0}),
        ("CN-MEDLOAN-59", "cn_medbeauty_loan", "某医美机构", "医美分期", 24000.0, {"service_not_provided": True, "unused_amount": 18000.0}),
        ("CN-SCALP-60", "cn_ticket_scalping", "票务黄牛", "假票", 2560.0, {"counterfeit_ticket": True}),
        ("CN-CLEAN-61", "cn_home_cleaning", "某家政公司", "保洁年卡", 4800.0, {"business_closed": True, "used_times": 10, "total_times": 48}),
        ("CN-PHOTO-62", "cn_photography_prepaid", "某摄影工作室", "写真预付", 2999.0, {"business_closed": True, "unused_amount": 2999.0}),
        ("CN-PETB-63", "cn_pet_boarding", "某宠物店", "寄养套餐", 2000.0, {"refund_refused": True, "used_times": 2, "total_times": 10}),
        ("CN-MOVE-64", "cn_moving_overcharge", "某搬家公司", "坐地起价", 1800.0, {"price_raised_onsite": True, "overcharged_amount": 800.0}),
        ("CN-FUN-65", "cn_funeral_prepaid", "某殡葬服务公司", "服务多收费", 12000.0, {"overcharged": True, "overcharged_amount": 3000.0}),
    ]
    return [VoucherRecord(voucher_id=v, category=c, provider=p, item_name=i, currency="CNY",
                          paid_amount=a, event_date="2026-12-20", metadata=m)
            for v, c, p, i, a, m in rows]


# Parser keyword hints: category -> (strong keywords, {trigger word: trigger_key}).
# Strong keywords must be specific phrases; generic words like 退款/押金 alone
# never classify (parser falls back instead of guessing).
PARSER_HINTS = {
    "cn_prepaid_card": (("健身房年卡", "健身卡预付", "预付卡余额"), {"闭店": "business_closed", "跑路": "business_closed", "拒退": "refund_refused"}),
    "cn_training": (("培训课程退费", "培训机构退费", "课时费退"), {"拒退": "refund_refused", "闭店": "institution_closed", "未开课": "course_not_delivered"}),
    "cn_property_fee": (("物业费重复", "物业多收", "物业费多收"), {"重复扣": "duplicate_charge", "多收": "overcharged"}),
    "cn_rental_deposit": (("租房押金", "退房押金", "房东扣押金"), {"不退": "deposit_withheld", "扣押金": "deposit_withheld"}),
    "cn_livestream": (("直播间虚假宣传", "直播带货售假", "直播间买到假"), {"虚假宣传": "false_advertising", "假货": "counterfeit", "货不对板": "not_as_described"}),
    "cn_telecom": (("增值业务扣费", "擅自开通套餐", "话费乱扣"), {"未告知": "unauthorized_charge", "擅自开通": "unauthorized_charge"}),
    "cn_parking": (("停车费多收", "停车乱收费"), {"多收": "overcharged", "未公示": "no_price_display"}),
    "cn_medical_beauty": (("医美预付", "医疗美容预付", "医美机构闭店"), {"闭店": "institution_closed", "拒退": "refund_refused", "未消费": "service_not_provided"}),
    "cn_game_minor": (("未成年游戏充值", "孩子游戏充值", "未成年人充值游戏"), {"未成年": "minor_recharge"}),
    "cn_secondhand": (("闲鱼售假", "二手平台售假", "转转买到假"), {"假货": "counterfeit", "售假": "counterfeit", "货不对板": "not_as_described"}),
    "cn_restaurant_prepaid": (("餐厅储值卡", "餐饮储值", "饭店储值卡"), {"闭店": "business_closed", "拒退": "refund_refused"}),
    "cn_auto_repair": (("汽修多收", "修车多收费", "维修厂乱收费"), {"多收": "overcharged", "未修": "charged_not_repaired"}),
    "cn_insurance_hesitation": (("保险犹豫期", "犹豫期退保"), {"犹豫期": "within_hesitation", "误导": "sales_misleading"}),
    "cn_event_ticket": (("演唱会取消退票", "演出取消退票", "赛事取消退票"), {"取消": "event_cancelled", "延期": "event_postponed_refused"}),
    "cn_hotel_cancel": (("酒店取消全额扣", "订房取消扣全款"), {"全额扣": "full_charge_on_cancel", "不可抗力": "force_majeure_cancel"}),
    "cn_agency_fee": (("中介费退还", "租房中介费", "购房中介费退"), {"未成交": "deal_not_closed", "违规收费": "illegal_charge"}),
    "cn_auto_renewal": (("自动续费扣款", "免密续费", "连续包月扣费", "自动续费未提醒"), {"未提醒": "auto_renewed_without_notice", "没提醒": "auto_renewed_without_notice", "未使用": "renewal_not_used", "无法取消": "no_cancel_option"}),
    "cn_broadband_cancel": (("宽带注销被拒", "携号转网被拒", "宽带退网难"), {"注销被拒": "cancel_blocked", "转网被拒": "port_blocked", "余额不退": "prepaid_balance_withheld"}),
    "cn_flight_refund_fee": (("非自愿退票手续费", "航班取消退票费", "航司取消扣退票费"), {"航班取消": "flight_cancelled_by_airline", "非自愿": "involuntary_refund_fee_charged"}),
    "cn_ride_hailing": (("网约车绕路", "打车绕路多收"), {"绕路": "detour", "多收": "overcharged"}),
    "cn_shared_deposit": (("共享充电宝押金", "共享单车押金不退", "充电宝押金"), {"不退": "deposit_withheld", "超时未退": "refund_timeout", "闭店": "business_closed"}),
    "cn_etc_duplicate": (("etc重复扣费", "ETC重复扣费", "etc多扣"), {"重复扣": "duplicate_charge", "多扣": "overcharged"}),
    "cn_wedding_deposit": (("婚庆定金", "婚宴定金退"), {"闭店": "business_closed", "违约": "merchant_breach", "未提供服务": "service_not_provided"}),
    "cn_renovation_deposit": (("装修定金退", "装修预付款退"), {"未开工": "service_not_provided", "违约": "merchant_breach", "闭店": "business_closed"}),
    "cn_study_abroad": (("留学中介退费", "签证中介退费"), {"拒退": "refund_refused", "未交付": "service_not_delivered"}),
    "cn_pet_medical": (("宠物医院预付", "宠物医疗多收"), {"拒退": "refund_refused", "多收": "overcharged"}),
    "cn_car_rental_deposit": (("租车押金扣款", "租车押金不退"), {"扣款": "unjustified_deduction", "不退": "deposit_withheld"}),
    "cn_movie_ticket": (("影院取消退票", "电影票退票被拒"), {"影院取消": "cinema_cancelled", "未取票": "refund_refused_unused"}),
    "cn_topup_missing": (("充值未到账", "话费充值没到账", "游戏充值未到账"), {"未到账": "not_credited", "没到账": "not_credited"}),
    "cn_beauty_card": (("美容年卡", "美发年卡", "洗车年卡"), {"闭店": "business_closed", "拒退": "refund_refused"}),
    "cn_maternity_center": (("月子中心预付", "月子套餐退费"), {"拒退": "refund_refused", "未入住": "service_not_provided"}),
    "cn_food_safety": (("外卖吃出异物", "餐品异物", "食品变质赔偿", "吃出头发索赔"), {"异物": "foreign_object", "变质": "spoiled_food", "食物中毒": "food_poisoning"}),
    "cn_rail_refund_fee": (("火车票退票费", "高铁停运退票费", "12306退票费"), {"停运": "train_cancelled", "退票费": "refund_fee_charged_on_cancel"}),
    "cn_personal_training": (("私教课退费", "私教课程退款"), {"教练离职": "coach_left", "拒退": "refund_refused", "闭店": "gym_closed"}),
    "cn_education_loan": (("培训分期贷", "教育分期贷款退费", "培训贷"), {"闭店": "institution_closed", "未开课": "course_not_delivered", "不知情贷款": "loan_without_consent"}),
    "cn_mortgage_prepay": (("提前还款违约金", "房贷提前还款罚息"), {"违约金": "prepay_penalty_charged", "不让提前还": "prepay_blocked"}),
    "cn_credit_card_fee": (("信用卡年费退还", "分期手续费未告知", "信用卡乱收费"), {"未告知": "fee_without_notice", "承诺免年费": "annual_fee_not_waived_as_promised"}),
    "cn_insurance_claim_denied": (("保险拒赔", "理赔被拒", "保险公司拒赔"), {"拒赔": "claim_denied", "拖延理赔": "claim_delayed"}),
    "cn_auto_warranty": (("汽车三包", "保养套餐预付", "4s店保养套餐"), {"反复维修": "repeated_repair", "拒绝保修": "warranty_refused", "未用保养": "maintenance_prepaid_unused"}),
    "cn_appliance_warranty": (("家电延保退费", "延保服务商跑路", "延保不维修"), {"跑路": "provider_closed", "拒绝维修": "warranty_service_refused", "保修期收费": "repair_charged_in_warranty"}),
    "cn_renovation_overcharge": (("装修增项收费", "装修多收费", "装修增项"), {"增项": "unauthorized_addon", "多收": "overcharged", "未做收费": "work_not_done_charged"}),
    "cn_utility_prepaid": (("燃气预付余额", "水电预付余额退", "电费余额不退"), {"余额不退": "balance_withheld", "销户": "account_closed_balance", "重复扣": "duplicate_charge"}),
    "cn_driving_school": (("驾校退费", "驾校学费退"), {"拒退": "refund_refused", "闭店": "school_closed", "未培训": "training_not_provided"}),
}

PARSER_HINTS.update({
    "cn_exam_training": (("考公培训退费", "考研培训退费", "协议班退费"), {"拒退": "refund_refused", "闭店": "institution_closed"}),
    "cn_early_education": (("早教预付退费", "托育退费", "幼儿园预付退"), {"闭园": "institution_closed", "拒退": "refund_refused"}),
    "cn_elderly_care": (("养老院押金退", "养老机构预付退"), {"拒退": "refund_refused", "闭院": "institution_closed"}),
    "cn_game_account": (("游戏账号封禁申诉", "游戏停服退款", "抽卡概率造假"), {"封禁": "account_banned_unjustified", "停服": "service_terminated", "概率造假": "gacha_probability_false"}),
    "cn_livestream_tip_minor": (("未成年直播打赏", "孩子直播打赏"), {"未成年": "minor_tipping"}),
    "cn_daigou": (("代购售假", "海淘假货", "代购未发货"), {"假货": "counterfeit", "未发货": "not_shipped", "货不对板": "not_as_described"}),
    "cn_visa_refusal": (("签证拒签退费", "拒签服务费退"), {"拒签": "visa_refused", "拒退": "refund_refused"}),
    "cn_scenic_ticket": (("景区闭园退票", "景区门票退票"), {"闭园": "park_closed", "取消": "event_cancelled"}),
    "cn_phone_plan_upgrade": (("套餐擅自升档", "话费套餐被升级", "捆绑套餐扣费"), {"擅自升档": "unauthorized_upgrade", "捆绑": "bundled_charge"}),
    "cn_data_overage": (("流量超额扣费", "流量天价扣费"), {"未提醒": "overage_without_warning", "超额扣费": "overcharged"}),
    "cn_cloud_subscription": (("云盘自动续费", "软件订阅自动续费", "云服务续费退款"), {"未提醒": "auto_renewed_without_notice", "停服": "service_terminated", "拒退": "refund_refused"}),
    "cn_homestay_cancel": (("民宿取消扣全款", "房东取消订单扣费", "短租取消扣费"), {"房东取消": "host_cancelled", "全额扣": "full_charge_on_cancel"}),
})

PARSER_HINTS.update({
    "cn_charging_prepaid": (("充电卡余额退", "充电桩预付退"), {"闭店": "operator_closed", "余额不退": "balance_withheld", "拒退": "refund_refused"}),
    "cn_shared_car": (("共享汽车押金", "分时租赁押金扣"), {"扣款": "unjustified_deduction", "不退": "deposit_withheld"}),
    "cn_property_parking": (("车位费涨价", "小区停车费涨价"), {"涨价": "price_raised_without_procedure", "重复收": "duplicate_charge", "多收": "overcharged"}),
    "cn_medbeauty_loan": (("医美分期贷", "美容贷退费"), {"未消费": "service_not_provided", "闭店": "institution_closed", "不知情贷款": "loan_without_consent"}),
    "cn_ticket_scalping": (("黄牛假票", "买到假票", "黄牛票未出票"), {"假票": "counterfeit_ticket", "未出票": "ticket_not_delivered"}),
    "cn_home_cleaning": (("保洁年卡退费", "家政预付退费"), {"闭店": "business_closed", "拒退": "refund_refused", "未服务": "service_not_provided"}),
    "cn_photography_prepaid": (("写真预付退费", "婚纱摄影退费", "摄影工作室跑路"), {"跑路": "business_closed", "未拍摄": "service_not_provided", "拒退": "refund_refused"}),
    "cn_pet_boarding": (("宠物寄养退费", "宠物洗护预付退"), {"拒退": "refund_refused", "闭店": "business_closed"}),
    "cn_moving_overcharge": (("搬家坐地起价", "搬家多收费"), {"坐地起价": "price_raised_onsite", "多收": "overcharged", "损坏": "items_damaged"}),
    "cn_funeral_prepaid": (("殡葬服务多收费", "殡葬预付退费"), {"多收": "overcharged", "拒退": "refund_refused"}),
})
