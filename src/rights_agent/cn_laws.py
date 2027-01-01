"""Verified PRC legal statutes and regulatory citations for Chinese claim & escalation letters."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, List


@dataclass(frozen=True)
class LegalCitation:
    statute: str
    reference: str
    article: str
    summary: str

    def to_dict(self) -> Dict[str, str]:
        return asdict(self)

    def format_bullet(self) -> str:
        return f"- **《{self.statute}》{self.article}**（{self.reference}）：{self.summary}"


_CONSUMER_LAW_ART16 = LegalCitation(
    statute="中华人民共和国消费者权益保护法",
    reference="2013年修正",
    article="第十六条",
    summary="经营者和消费者有约定的，应当按照约定履行义务；不得设定不公平、不合理的交易条件，不得强制交易。",
)

_CONSUMER_LAW_ART24 = LegalCitation(
    statute="中华人民共和国消费者权益保护法",
    reference="2013年修正",
    article="第二十四条",
    summary="经营者提供的商品或者服务不符合质量要求的，消费者可以依照国家规定、当事人约定退货，或者要求经营者履行更换、修理等义务；依照规定进行退货、更换、修理的，经营者应当承担运输等必要费用。",
)

_CONSUMER_LAW_ART25 = LegalCitation(
    statute="中华人民共和国消费者权益保护法",
    reference="2013年修正",
    article="第二十五条",
    summary="经营者采用网络、电视、电话、邮购等方式销售商品，消费者有权自收到商品之日起七日内退货，且无需说明理由（法定四类除外）；经营者应当自收到退回商品之日起七日内返还消费者支付的商品价款。",
)

_CIVIL_CODE_ART509 = LegalCitation(
    statute="中华人民共和国民法典",
    reference="2020年通过，2021年1月1日起施行",
    article="第五百零九条",
    summary="当事人应当按照约定全面履行自己的义务，并遵循诚信原则履行通知、协助等义务。",
)

_SANBAO_ART9 = LegalCitation(
    statute="部分商品修理更换退货责任规定",
    reference="国家“三包”规定，国经贸〔1995〕458号",
    article="第九条",
    summary="产品自售出之日起 7 日内，发生性能故障，消费者可以选择退货、换货或修理；退货时，销售者应当按发票价格一次退清货款。",
)

_SANBAO_ART10 = LegalCitation(
    statute="部分商品修理更换退货责任规定",
    reference="国家“三包”规定，国经贸〔1995〕458号",
    article="第十条",
    summary="产品自售出之日起 15 日内，发生性能故障，消费者可选择换货或者修理；换货时，销售者应当免费为消费者调换同型号同规格的产品。",
)

_CAAC_SERVICE_ART25 = LegalCitation(
    statute="公共航空运输旅客服务管理规定",
    reference="交通运输部令2021年第3号",
    article="第二十五条",
    summary="旅客非自愿退票的，承运人或者其航空销售代理人不得收取退票费。",
)

_FLIGHT_REGULARITY_ART29 = LegalCitation(
    statute="航班正常管理规定",
    reference="交通运输部令2016年第56号",
    article="第二十九条",
    summary="由于机务维护、航班调配、机组等承运人自身原因，造成航班在始发地出港延误或者取消，承运人应当向旅客提供餐食或者住宿等服务，并按其公布的运输总条件履行相应经济补偿承诺。",
)

_RAIL_REGULATION_ART50 = LegalCitation(
    statute="中国国家铁路集团有限公司铁路旅客运输规程",
    reference="国铁集团现行客规",
    article="第五十条",
    summary="因铁路运输企业责任或自然灾害等其他不能正常运输情形导致旅客退票的，不收退票费；在车票发站退还全部票款，在中途站退还未乘区间票款。",
)

_RAIL_REGULATION_ART51 = LegalCitation(
    statute="中国国家铁路集团有限公司铁路旅客运输规程",
    reference="国铁集团现行客规",
    article="第五十一条",
    summary="因列车晚点导致未乘车旅客退票时，在车票发站列车实际开车前办理，退还全部票款，不收退票费；晚点信息公布前购买的联程车票可一并免退票费办理。",
)

_EXPRESS_REGULATION_ART27 = LegalCitation(
    statute="快递暂行条例",
    reference="国务院令第697号，经2019年、2025年修订",
    article="第二十七条",
    summary="快件延误、丢失、损毁或者内件短少的，对保价的快件，应当按照经营快递业务的企业与寄件人约定的保价规则确定赔偿责任；对未保价的快件，依照民事法律的有关规定确定赔偿责任。",
)

_FOOD_SAFETY_ART34 = LegalCitation(
    statute="中华人民共和国食品安全法",
    reference="2021年修正",
    article="第三十四条第六项",
    summary="禁止生产经营腐败变质、油脂酸败、霉变生虫、污秽不洁、混有异物、掺假掺杂或者感官性状异常的食品。",
)

_FOOD_SAFETY_ART148 = LegalCitation(
    statute="中华人民共和国食品安全法",
    reference="2021年修正",
    article="第一百四十八条",
    summary="生产不符合食品安全标准的食品或者经营明知是不符合食品安全标准的食品，消费者除要求赔偿损失外，还可以向生产者或者经营者要求支付价款十倍或者损失三倍的赔偿金；增加赔偿的金额不足一千元的，为一千元。",
)

_CONSUMER_IMPL_ART10 = LegalCitation(
    statute="中华人民共和国消费者权益保护法实施条例",
    reference="国务院令第778号，2024年7月1日起施行",
    article="第十条",
    summary="经营者采取自动展期、自动续费等方式提供服务的，应当在消费者接受服务前和自动展期、自动续费等日期前，以显著方式提请消费者注意。",
)

_ONLINE_TRADING_ART18 = LegalCitation(
    statute="网络交易监督管理办法",
    reference="国家市场监督管理总局令第37号，2021年5月1日起施行",
    article="第十八条",
    summary="网络交易经营者采取自动展期、自动续费等方式提供服务的，应当在消费者接受服务前和自动展期、自动续费等日期前五日，以显著方式提请消费者注意，由消费者自主选择；在服务期间内，应当为消费者提供显著、简便的随时取消或者变更的选项。",
)

_INSURANCE_LAW_ART23 = LegalCitation(
    statute="中华人民共和国保险法",
    reference="2015年修正",
    article="第二十三条",
    summary="保险人收到被保险人或者受益人的赔偿或者给付保险金的请求后，应当及时作出核定；情形复杂的，应当在三十日内作出核定，但合同另有约定的除外。对属于保险责任的，应在达成赔偿协议后十日内履行赔付义务。",
)

_CONSUMER_LAW_ART53 = LegalCitation("中华人民共和国消费者权益保护法","2013年修正","第五十三条","经营者以预收款方式提供商品或者服务的，应当按照约定提供；未按照约定提供的，应当按照消费者的要求履行约定或者退回预付款，并应当承担预付款的利息、消费者必须支付的合理费用。")
_CONSUMER_LAW_ART55 = LegalCitation("中华人民共和国消费者权益保护法","2013年修正","第五十五条","经营者提供商品或者服务有欺诈行为的，应当按照消费者的要求增加赔偿其受到的损失，增加赔偿的金额为消费者购买商品的价款或者接受服务的费用的三倍；增加赔偿的金额不足五百元的，为五百元。")
_CIVIL_CODE_ART19 = LegalCitation("中华人民共和国民法典","2020年通过","第十九条","八周岁以上的未成年人为限制民事行为能力人，实施民事法律行为由其法定代理人代理或者经其法定代理人同意、追认；但是，可以独立实施纯获利益的民事法律行为或者与其年龄、智力相适应的民事法律行为。")
_CIVIL_CODE_ART703 = LegalCitation("中华人民共和国民法典","2020年通过","第七百零三条","租赁合同是出租人将租赁物交付承租人使用、收益，承租人支付租金的合同。")
_CIVIL_CODE_ART587 = LegalCitation("中华人民共和国民法典","2020年通过","第五百八十七条","债务人履行债务的，定金应当抵作价款或者收回；给付定金的一方不履行债务或者履行债务不符合约定，致使不能实现合同目的的，无权请求返还定金；收受定金的一方不履行债务或者履行债务不符合约定，致使不能实现合同目的的，应当双倍返还定金。")
_CIVIL_CODE_ART577 = LegalCitation("中华人民共和国民法典","2020年通过","第五百七十七条","当事人一方不履行合同义务或者履行合同义务不符合约定的，应当承担继续履行、采取补救措施或者赔偿损失等违约责任。")

_RULE_TO_CITATIONS: Dict[str, List[LegalCitation]] = {
    "PP_ELIGIBLE": [_CONSUMER_LAW_ART16, _CIVIL_CODE_ART509],
    "CN_7D_NO_REASON_RETURN": [_CONSUMER_LAW_ART25, _CONSUMER_LAW_ART16],
    "CN_SANBAO_7D_RETURN": [_CONSUMER_LAW_ART24, _SANBAO_ART9],
    "CN_SANBAO_15D_EXCHANGE": [_CONSUMER_LAW_ART24, _SANBAO_ART10],
    "WARRANTY_REPAIR_ELIGIBLE": [_CONSUMER_LAW_ART24, _CIVIL_CODE_ART509],
    "WARRANTY_EXPIRING_SOON": [_CONSUMER_LAW_ART24],
    "CAAC_FREE_REFUND_ELIGIBLE": [_CAAC_SERVICE_ART25, _FLIGHT_REGULARITY_ART29],
    "CAAC_ELIGIBLE": [_FLIGHT_REGULARITY_ART29, _CONSUMER_LAW_ART16],
    "CN_RAIL_FREE_REFUND": [_RAIL_REGULATION_ART50, _RAIL_REGULATION_ART51],
    "CN_EXPRESS_DELAY_ELIGIBLE": [_EXPRESS_REGULATION_ART27, _CIVIL_CODE_ART509],
    "CN_EXPRESS_LOSS_DAMAGE_ELIGIBLE": [_EXPRESS_REGULATION_ART27, _CIVIL_CODE_ART509],
    "CN_DELIVERY_FOOD_SAFETY": [_FOOD_SAFETY_ART148, _FOOD_SAFETY_ART34],
    "CN_DELIVERY_OVERTIME": [_CONSUMER_LAW_ART16, _CIVIL_CODE_ART509],
    "SUB_RENEWAL_REFUND_ELIGIBLE": [_CONSUMER_IMPL_ART10, _ONLINE_TRADING_ART18],
    "SUB_TRIAL_CANCEL_ALERT": [_CONSUMER_IMPL_ART10, _ONLINE_TRADING_ART18],
    "CC_WARRANTY_ELIGIBLE": [_INSURANCE_LAW_ART23, _CIVIL_CODE_ART509],
    "CC_WARRANTY_USE_BASE_FIRST": [_CONSUMER_LAW_ART24, _INSURANCE_LAW_ART23],
    "CC_WARRANTY_EXPIRING_SOON": [_INSURANCE_LAW_ART23],
    "CC_BAGGAGE_DELAY_ELIGIBLE": [_INSURANCE_LAW_ART23, _CIVIL_CODE_ART509],
    "CC_PURCHASE_PROT_ELIGIBLE": [_INSURANCE_LAW_ART23, _CIVIL_CODE_ART509],
    "CC_RENTAL_CDW_ELIGIBLE": [_INSURANCE_LAW_ART23, _CIVIL_CODE_ART509],
    "CN_PREPAID_REFUND": [_CONSUMER_LAW_ART53, _CIVIL_CODE_ART577],
    "CN_TRAINING_REFUND": [_CONSUMER_LAW_ART53, _CIVIL_CODE_ART577],
    "CN_MEDBEAUTY_PREPAID": [_CONSUMER_LAW_ART53, _CONSUMER_LAW_ART16],
    "CN_RESTAURANT_PREPAID": [_CONSUMER_LAW_ART53],
    "CN_LIVESTREAM_FRAUD": [_CONSUMER_LAW_ART55, _CONSUMER_LAW_ART24],
    "CN_SECONDHAND_FRAUD": [_CONSUMER_LAW_ART55, _CIVIL_CODE_ART577],
    "CN_GAME_MINOR_RECHARGE": [_CIVIL_CODE_ART19, _CONSUMER_LAW_ART16],
    "CN_RENTAL_DEPOSIT": [_CIVIL_CODE_ART703, _CIVIL_CODE_ART509],
    "CN_PROPERTY_OVERCHARGE": [_CONSUMER_LAW_ART16, _CIVIL_CODE_ART509],
    "CN_TELECOM_UNAUTHORIZED": [_CONSUMER_IMPL_ART10, _CONSUMER_LAW_ART16],
    "CN_PARKING_OVERCHARGE": [_CONSUMER_LAW_ART16],
    "CN_AUTO_REPAIR_OVERCHARGE": [_CONSUMER_LAW_ART24, _CIVIL_CODE_ART577],
    "CN_INSURANCE_HESITATION": [_INSURANCE_LAW_ART23, _CONSUMER_LAW_ART16],
    "CN_EVENT_TICKET_REFUND": [_CIVIL_CODE_ART577, _CONSUMER_LAW_ART16],
    "CN_HOTEL_CANCEL_FEE": [_CONSUMER_LAW_ART16, _CIVIL_CODE_ART509],
    "CN_AGENCY_FEE_REFUND": [_CIVIL_CODE_ART577, _CONSUMER_LAW_ART16],
    "CN_AUTO_RENEWAL_REFUND": [_CONSUMER_IMPL_ART10, _ONLINE_TRADING_ART18],
    "CN_BROADBAND_CANCEL": [_CONSUMER_LAW_ART16, _CIVIL_CODE_ART509],
    "CN_FLIGHT_REFUND_FEE": [_CAAC_SERVICE_ART25, _CONSUMER_LAW_ART16],
    "CN_RIDE_HAILING_OVERCHARGE": [_CONSUMER_LAW_ART16, _CIVIL_CODE_ART509],
    "CN_SHARED_DEPOSIT": [_CONSUMER_LAW_ART53, _CIVIL_CODE_ART577],
    "CN_ETC_DUPLICATE": [_CIVIL_CODE_ART509, _CIVIL_CODE_ART577],
    "CN_WEDDING_DEPOSIT": [_CIVIL_CODE_ART587, _CIVIL_CODE_ART577],
    "CN_RENOVATION_DEPOSIT": [_CIVIL_CODE_ART587, _CONSUMER_LAW_ART53],
    "CN_STUDY_ABROAD_REFUND": [_CONSUMER_LAW_ART53, _CIVIL_CODE_ART577],
    "CN_PET_MEDICAL_REFUND": [_CONSUMER_LAW_ART53, _CONSUMER_LAW_ART16],
    "CN_CAR_RENTAL_DEPOSIT": [_CIVIL_CODE_ART703, _CIVIL_CODE_ART509],
    "CN_MOVIE_TICKET_REFUND": [_CIVIL_CODE_ART577, _CONSUMER_LAW_ART16],
    "CN_TOPUP_NOT_ARRIVED": [_CIVIL_CODE_ART577, _CONSUMER_LAW_ART16],
    "CN_BEAUTY_CARD_PREPAID": [_CONSUMER_LAW_ART53, _CIVIL_CODE_ART577],
    "CN_MATERNITY_PREPAID": [_CONSUMER_LAW_ART53, _CONSUMER_LAW_ART16],

}


def get_cn_legal_citations(rule_code: str) -> List[LegalCitation]:
    """Return verified PRC legal citations for a given rule_code."""
    code = rule_code.strip().upper()
    if code in _RULE_TO_CITATIONS:
        return list(_RULE_TO_CITATIONS[code])
    return [_CONSUMER_LAW_ART16, _CIVIL_CODE_ART509]


def format_cn_legal_basis(rule_code: str) -> str:
    """Format verified PRC legal citations as a Markdown section for claim & escalation letters."""
    citations = get_cn_legal_citations(rule_code)
    lines = ["### 适用中国法律法规与规范依据（真实条文核验）"]
    lines.extend(c.format_bullet() for c in citations)
    return "\n".join(lines)