"""Deterministic Refusal Counter-Attack Engine — legally grounded rebuttals to canned rejections.

Every PRC statute and article cited here is verified and currently effective:
- 《中华人民共和国民法典》第496条、第497条（格式条款提示说明义务与霸王条款无效）
- 《中华人民共和国消费者权益保护法》第23条第3款（6个月内瑕疵举证责任倒置）、第24条、第26条
- 《中华人民共和国消费者权益保护法实施条例》第10条、《网络交易监督管理办法》第18条
- 《快递暂行条例》第27条
- EU Regulation 261/2004 Art. 5(3) (Burden of proof on operating air carrier)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List


@dataclass
class RebuttalPlaybook:
    excuse_key: str
    title: str
    provider_excuse_pattern: str
    language: str
    authority_escalation: str
    legal_citations: List[Dict[str, str]] = field(default_factory=list)
    subject: str = ""
    rebuttal_markdown: str = ""
    proof_burden_checklist: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


REFUSAL_SCENARIOS: List[Dict[str, str]] = [
    {
        "key": "express_3x_shipping",
        "label": "快递拒赔：以「未保价最多赔 3-7 倍运费」敷衍",
        "region": "cn",
    },
    {
        "key": "sanbao_user_fault",
        "label": "数码/家电拒保：商家推诿「人为损坏」或要求消费者自证质量问题",
        "region": "cn",
    },
    {
        "key": "ecommerce_promo_no_pp",
        "label": "电商拒保价：以「百亿补贴/促销券/改链接」为由拒绝退差",
        "region": "cn",
    },
    {
        "key": "sub_no_refund_charged",
        "label": "自动续费拒退：客服以「已扣款/虚拟商品不支持退款」拒绝",
        "region": "cn",
    },
    {
        "key": "flight_weather_excuse_cn",
        "label": "国内航司拒赔：口头称「天气/空管原因」却不出具书面延误证明",
        "region": "cn",
    },
    {
        "key": "eu261_extraordinary_excuse",
        "label": "EU261 Airline Refusal: Carrier claims vague 'extraordinary circumstances' / technical fault",
        "region": "intl",
    },
]


def generate_refusal_rebuttal(
    excuse_key: str,
    *,
    provider: str = "涉事平台/企业",
    voucher_id: str = "REF-001",
    amount: float = 0.0,
    currency: str = "CNY",
) -> RebuttalPlaybook:
    """Generate a targeted, legally grounded counter-rebuttal for a canned merchant/carrier refusal."""
    key = excuse_key.strip().lower()
    amt_str = f"{currency} {amount:.2f}" if amount > 0 else "实际损失金额"

    if key == "express_3x_shipping":
        citations = [
            {
                "statute": "中华人民共和国民法典",
                "reference": "2020年通过，2021年1月1日起施行",
                "article": "第四百九十六条",
                "summary": "提供格式条款的一方未履行显著提示或者说明义务，致使对方没有注意或者理解与其有重大利害关系的条款的，对方可以主张该条款不成为合同的内容。",
            },
            {
                "statute": "中华人民共和国民法典",
                "reference": "2020年通过，2021年1月1日起施行",
                "article": "第四百九十七条",
                "summary": "提供格式条款一方不合理地免除或者减轻其责任、加重对方责任、限制对方主要权利的，该格式条款无效。",
            },
            {
                "statute": "快递暂行条例",
                "reference": "国务院令第697号，经2019年、2025年修订",
                "article": "第二十七条",
                "summary": "对未保价的快件，依照民事法律的有关规定确定赔偿责任。",
            },
        ]
        body = "\n".join(
            [
                f"致 {provider} 理赔复核专员：",
                "",
                f"针对贵司就运单 `{voucher_id}` 仅愿按“未保价赔付 3-7 倍运费”的回复，本人明确不予认可，现正式提出复核反驳：",
                "",
                "1. **限额赔付属无效格式条款**：依《中华人民共和国民法典》第四百九十六条、第四百九十七条，快递运单背面或下单页面小字中的“未保价最高赔 3 倍运费”属于大幅减轻承运人法定赔偿责任的格式条款；贵司在揽收时并未以显著方式单独提示说明，该限额条款不成为合同内容且依法无效。",
                f"2. **应按实际价值赔偿**：依《快递暂行条例》第二十七条，未保价快件应依照民事法律规定确定赔偿责任。本人已提供原始购物发票/价值凭证，请按实际损失 **{amt_str}** 予以赔偿。",
                "3. **下一步监管申诉**：若贵司在 48 小时内仍拒绝按实际损失协商，本人将直接凭本函、价值凭证与拒赔录音向**国家邮政局 12305 申诉平台**正式立案申诉。",
            ]
        )
        return RebuttalPlaybook(
            excuse_key=key,
            title="反击快递「未保价只赔 3 倍运费」霸王条款",
            provider_excuse_pattern="未保价快件最高按运费 3-7 倍赔付",
            language="zh",
            authority_escalation="国家邮政局 12305（https://sswz.spb.gov.cn/）",
            legal_citations=citations,
            subject=f"【理赔拒赔反驳函】运单 {voucher_id} 拒绝接受无效限额格式条款（主张 {amt_str}）",
            rebuttal_markdown=body,
            proof_burden_checklist=[
                "保留下单页面截图（证明快递公司未弹窗强制显著提示限额条款）",
                "准备好寄出物品的原始购买发票或转账记录作为价值凭证",
                "保留客服拒绝按原价赔偿的聊天记录或通话录音（12305 受理必备）",
            ],
        )

    if key == "sanbao_user_fault":
        citations = [
            {
                "statute": "中华人民共和国消费者权益保护法",
                "reference": "2013年修正",
                "article": "第二十三条第三款",
                "summary": "经营者提供的机动车、计算机、电视机、电冰箱、空调器、洗衣机等耐用商品或者装饰装修等服务，消费者自接受商品或者服务之日起六个月内发现瑕疵，发生争议的，由经营者承担有关瑕疵的举证责任。",
            },
            {
                "statute": "中华人民共和国消费者权益保护法",
                "reference": "2013年修正",
                "article": "第二十四条",
                "summary": "经营者提供的商品不符合质量要求的，消费者可依法退货、更换或修理，经营者应当承担运输等必要费用。",
            },
        ]
        body = "\n".join(
            [
                f"致 {provider} 售后主管：",
                "",
                f"就订单 `{voucher_id}` 的硬件故障，贵店客服在未出具法定第三方检测报告的情况下口头推诿“人为损坏”并要求本人自行承担检测/寄回运费，该做法违反《中华人民共和国消费者权益保护法》强制性规定：",
                "",
                "1. **6 个月内举证责任倒置**：依《消法》第二十三条第三款，耐用商品自收货之日起六个月内发现瑕疵发生争议的，**举证责任在经营者而非消费者**。贵店如主张系人为损坏，必须提供具备资质的检测证据。",
                "2. **必要运费依法由经营者承担**：依《消法》第二十四条，因质量问题办理退货、换货、修理的，往返运输等必要费用应当由经营者承担。",
                f"3. **限期履约**：请于 48 小时内安排免费上门取件并履行退换修义务（涉及金额 **{amt_str}**），否则本人将向**全国 12315 平台**正式投诉举报。",
            ]
        )
        return RebuttalPlaybook(
            excuse_key=key,
            title="反击商家推诿「人为损坏」与拒付售后运费",
            provider_excuse_pattern="需消费者自证非人为损坏 / 寄回运费自理",
            language="zh",
            authority_escalation="全国 12315 消费者投诉举报平台（https://www.12315.cn/）",
            legal_citations=citations,
            subject=f"【售后拒保反驳函】订单 {voucher_id} 依据消法第23条举证责任倒置要求履约",
            rebuttal_markdown=body,
            proof_burden_checklist=[
                "拍摄机身无外伤/无进水/无拆修痕迹的 360 度清晰视频",
                "保留收货时间截图（证明在 6 个月举证倒置期内）",
                "保留商家要求自费运费或口头判定人为损坏的客服记录",
            ],
        )

    if key == "ecommerce_promo_no_pp":
        citations = [
            {
                "statute": "中华人民共和国消费者权益保护法",
                "reference": "2013年修正",
                "article": "第二十六条",
                "summary": "经营者不得以格式条款、通知、声明等方式作出排除或者限制消费者权利、减轻经营者责任的不公平、不合理规定，其内容无效。",
            },
            {
                "statute": "中华人民共和国民法典",
                "reference": "2020年通过，2021年1月1日起施行",
                "article": "第五百零九条",
                "summary": "当事人应当按照约定全面履行自己的义务，遵循诚信原则。",
            },
        ]
        body = "\n".join(
            [
                f"致 {provider} 平台争议处理专员：",
                "",
                f"就订单 `{voucher_id}` 的保价退差申请（差额 **{amt_str}**），商家/系统以“活动优惠券/百亿补贴/新建同款链接”为由拒绝履约，本人提出正式异议：",
                "",
                "1. **变相规避保价违背诚信原则**：同店铺、同型号、同规格商品在保价期内实际到手价明显下降，商家通过发大额券或另开链接规避“价保”标签，违反《中华人民共和国民法典》第五百零九条诚信履约原则。",
                "2. **单方免责规则无效**：依《中华人民共和国消费者权益保护法》第二十六条，平台或商家以不合理的格式细则排除消费者核心保价权利的，该限制性条款无效。",
                "3. **诉求**：请升级至平台人工高级专员核实并原路退回差价；如维持拒赔，本人将同步向**全国 12315 平台**反映虚假价保宣传问题。",
            ]
        )
        return RebuttalPlaybook(
            excuse_key=key,
            title="反击电商以「发券/改链接/补贴」规避保价",
            provider_excuse_pattern="百亿补贴 / 领券降价 / 链接不同不支持保价",
            language="zh",
            authority_escalation="全国 12315 平台（https://www.12315.cn/）",
            legal_citations=citations,
            subject=f"【保价拒赔升级申诉】订单 {voucher_id} 要求人工专员核查变相降价退差（{amt_str}）",
            rebuttal_markdown=body,
            proof_burden_checklist=[
                "下单时商品页带有「价保」标识的订单快照截图",
                "当前同款同规格商品实际结算页（含券后实付价）完整录屏或带时间戳截图",
            ],
        )

    if key == "sub_no_refund_charged":
        citations = [
            {
                "statute": "中华人民共和国消费者权益保护法实施条例",
                "reference": "国务院令第778号，2024年7月1日起施行",
                "article": "第十条",
                "summary": "经营者采取自动展期、自动续费等方式提供服务的，应当在消费者接受服务前和自动展期、自动续费等日期前，以显著方式提请消费者注意。",
            },
            {
                "statute": "网络交易监督管理办法",
                "reference": "国家市场监督管理总局令第37号",
                "article": "第十八条",
                "summary": "网络交易经营者采取自动续费方式提供服务的，应当在续费日期前五日以显著方式提请消费者注意，并提供显著、简便的随时取消选项。",
            },
        ]
        body = "\n".join(
            [
                f"致 {provider} 会员投诉专员：",
                "",
                f"贵司就订单 `{voucher_id}`（自动续费扣款 **{amt_str}**）以“虚拟会员已开通不支持退款”拒绝退费，本人不予接受：",
                "",
                "1. **未履行法定提前 5 日显著提醒义务**：依《中华人民共和国消费者权益保护法实施条例》第十条及《网络交易监督管理办法》第十八条，经营者必须在自动续费日期前五日以显著方式提醒消费者。请贵司举证扣费前 5 日已向本人送达显著提醒。",
                "2. **续费后未使用，无实际履约损耗**：本人发现误扣后已立即关闭免密续费且未使用任何会员权益，以格式条款一概拒绝退款违反《消法》第二十六条。",
                "3. **诉求**：请于 48 小时内原路全额退还本次误扣费用，否则将向**全国 12315 平台**正式举报违规自动续费行为。",
            ]
        )
        return RebuttalPlaybook(
            excuse_key=key,
            title="反击会员自动续费「虚拟商品概不退款」",
            provider_excuse_pattern="虚拟商品一经自动扣费不支持退款",
            language="zh",
            authority_escalation="全国 12315 平台（https://www.12315.cn/）",
            legal_citations=citations,
            subject=f"【自动续费拒退反驳函】订单 {voucher_id} 依据消法实施条例第10条要求全额退费",
            rebuttal_markdown=body,
            proof_burden_checklist=[
                "短信/App 通知记录截图（证明扣费前 5 日未收到显著续费提醒）",
                "会员权益零使用记录截图 + 已关闭微信/支付宝免密扣款截图",
            ],
        )

    if key == "flight_weather_excuse_cn":
        citations = [
            {
                "statute": "航班正常管理规定",
                "reference": "交通运输部令2016年第56号",
                "article": "第二十九条",
                "summary": "由于机务维护、航班调配、机组等承运人自身原因造成始发延误或取消的，承运人应提供餐食/住宿并履行经济补偿；承运人负有如实告知延误原因并出具证明的义务。",
            },
            {
                "statute": "公共航空运输旅客服务管理规定",
                "reference": "交通运输部令2021年第3号",
                "article": "第二十五条",
                "summary": "旅客非自愿退票的，承运人或者其航空销售代理人不得收取退票费。",
            },
        ]
        body = "\n".join(
            [
                f"致 {provider} 客户关系与投诉受理部门：",
                "",
                f"针对航班订单 `{voucher_id}`，贵司仅口头答复系“天气/空管原因”拒绝补偿且未提供书面《航班延误证明》，本人正式要求：",
                "",
                "1. **书面披露真实延误原因**：依《航班正常管理规定》，请贵司出具加盖电子签章的正式《航班延误证明》，载明计划/实际起降时间及具体延误原因（若存在前序机械故障或航班调配，不得笼统归咎天气）。",
                f"2. **按规履约或用于保险理赔**：如确属航司原因请按运输总条件支付补偿 **{amt_str}**；如属非航司原因，本人亦需该官方延误证明用于信用卡航班延误险理赔。",
                "3. **监管升级**：若 48 小时内仍推诿不出具证明或隐瞒真实原因，本人将直接通过**中国民航局 12326 消费者事务中心**发起原因核查与投诉。",
            ]
        )
        return RebuttalPlaybook(
            excuse_key=key,
            title="反击国内航司口头推诿「天气原因」且拒开证明",
            provider_excuse_pattern="口头声称天气/空管原因，不出具书面延误证明",
            language="zh",
            authority_escalation="中国民航局消费者事务中心 12326（https://www.12326.cn/）",
            legal_citations=citations,
            subject=f"【航司延误原因核查与证明申请】订单 {voucher_id} 要求书面答复",
            rebuttal_markdown=body,
            proof_burden_checklist=[
                "航旅纵横 / 飞常准上的航班动态截图（尤其关注前序航班是否因机械故障延误）",
                "同期同机场其他航班正常起降的对照截图",
            ],
        )

    # International EU261 extraordinary circumstances refusal counter-attack
    citations = [
        {
            "statute": "Regulation (EC) No 261/2004",
            "reference": "European Parliament and Council",
            "article": "Article 5(3) & Article 7",
            "summary": "An operating air carrier is exempt only if it PROVES the delay/cancellation was caused by extraordinary circumstances that could not have been avoided even if all reasonable measures had been taken. Routine technical faults and crew shortages do NOT qualify (CJEU Case C-549/07 Wallentin-Hermann).",
        }
    ]
    body = "\n".join(
        [
            f"Dear {provider} Passenger Claims Review Team,",
            "",
            f"I formally contest your rejection of EU261 claim `{voucher_id}` ({amt_str}) based on an unsubstantiated claim of 'extraordinary circumstances':",
            "",
            "1. **Statutory Burden of Proof**: Under **Article 5(3) of Regulation (EC) No 261/2004**, the burden of proof rests strictly on the operating air carrier. A generic label ('operational reasons', 'weather', or 'ATC') without verifiable documentation is legally insufficient.",
            "2. **Technical & Knock-On Delays Are Not Exempt**: Per established CJEU case law (*Wallentin-Hermann*, C-549/07), ordinary technical defects, crew scheduling issues, and standard knock-on rotation delays are inherent to airline operations and do not exempt statutory compensation.",
            "3. **Required Disclosure**: Please provide either (a) full statutory payment within 14 days, or (b) timestamped ATC slot/METAR evidence proving that all reasonable measures were taken, failing which I will escalate to the National Enforcement Body / **Médiateur Tourisme et Voyage (MTV)**.",
        ]
    )
    return RebuttalPlaybook(
        excuse_key="eu261_extraordinary_excuse",
        title="Counter-Attack Airline's Vague 'Extraordinary Circumstances' Refusal (EU261)",
        provider_excuse_pattern="Vague extraordinary circumstances / operational / technical refusal",
        language="en",
        authority_escalation="National Enforcement Body / Médiateur Tourisme et Voyage (MTV)",
        legal_citations=citations,
        subject=f"Formal EU261 Rebuttal — Demand for Article 5(3) Proof (Ref {voucher_id})",
        rebuttal_markdown=body,
        proof_burden_checklist=[
            "Screenshot of FlightRadar24 / FlightAware showing other flights departing normally at the same hour",
            "Copy of the airline's rejection email citing vague operational/weather reasons",
        ],
    )
