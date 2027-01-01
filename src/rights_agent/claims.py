"""Bilingual (ZH / EN) approval-gated claim packets with verified PRC legal citations, escalation letters, and summaries."""

from __future__ import annotations

import re
from typing import Dict, List

from .privacy import redact_pii
from .cn_laws import format_cn_legal_basis, get_cn_legal_citations
from .models import (
    AgentRunResult,
    ClaimPacket,
    ClaimTrackingRecord,
    EligibilityAssessment,
    EscalationLetter,
    VoucherRecord,
)

_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")
_CHINESE_PROVIDER_HINTS = (
    "jd.com",
    "jingdong",
    "taobao",
    "tmall",
    "pinduoduo",
    "ctrip",
    "12306",
    "meituan",
    "eleme",
    "suning",
    "alipay",
    "wechat",
    "sf express",
    "air china",
    "china eastern",
    "china southern",
    "cmb",
    "icbc",
    "boc",
    "wps",
)


def detect_claim_language(record: VoucherRecord, language: str = "auto") -> str:
    """Choose 'zh' or 'en' based on explicit override, metadata, currency, or platform."""
    req = language.strip().lower()
    if req in ("zh", "en"):
        return req

    meta_lang = str(record.metadata.get("language", "")).strip().lower()
    if meta_lang in ("zh", "en"):
        return meta_lang

    if record.currency.upper() in ("CNY", "RMB"):
        return "zh"

    provider_low = record.provider.lower()
    if any(hint in provider_low for hint in _CHINESE_PROVIDER_HINTS):
        return "zh"

    if _CJK_PATTERN.search(record.provider) or _CJK_PATTERN.search(record.item_name):
        return "zh"

    return "en"


def _build_zh_packet(
    record: VoucherRecord, assessment: EligibilityAssessment, ref_id: str
) -> tuple[str, str, List[Dict[str, str]]]:
    evidence_lines = "\n".join(f"- [ ] {item}" for item in assessment.required_evidence)
    citations = get_cn_legal_citations(assessment.rule_code)
    citation_dicts = [c.to_dict() for c in citations]
    legal_block = format_cn_legal_basis(assessment.rule_code)

    if assessment.rule_code in ("WARRANTY_EXPIRING_SOON", "CC_WARRANTY_EXPIRING_SOON"):
        subject = f"【到期前体检提醒】{record.item_name} 保修即将到期（截止 {assessment.deadline_date}）"
        body = "\n".join(
            [
                f"### 保修到期前 5 分钟自检清单（{record.item_name}）",
                "",
                f"- **服务商 / 发卡行**：{record.provider}",
                f"- **参考号 / 序列号**：`{ref_id}`",
                f"- **保障截止日期**：`{assessment.deadline_date}`",
                "",
                "**建议立即排查以下高频硬件项：**",
                "1. 检查电池健康度、续航衰减与充电接口稳定性。",
                "2. 检查屏幕坏点/烧屏、转轴、按键、扬声器及 Wi-Fi/蓝牙连接。",
                "3. 如发现任何异常，请在截止日期前保存故障视频并提交正式保修/延保理赔。",
                "",
                legal_block,
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code == "SUB_TRIAL_CANCEL_ALERT":
        subject = f"【自动续费防坑提醒】{record.provider} 试用即将扣费（{assessment.deadline_date}）"
        body = "\n".join(
            [
                f"### 免费试用退订提醒（{record.item_name}）",
                "",
                f"- **服务商**：{record.provider}",
                f"- **即将扣费日期**：`{assessment.deadline_date}`",
                f"- **预计扣费金额**：**{assessment.currency} {assessment.estimated_recovery:.2f}**",
                "",
                "如不再需要该服务，请立即前往微信支付分 / 支付宝免密支付 / Apple ID 订阅页关闭自动续费，并截图留存取消确认页。",
                "",
                legal_block,
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code == "SUB_RENEWAL_REFUND_ELIGIBLE":
        subject = (
            f"【误扣自动续费退款申请】{record.provider} - {record.item_name} "
            f"（申请退还 {assessment.currency} {assessment.estimated_recovery:.2f}）"
        )
        body = "\n".join(
            [
                f"您好，{record.provider} 客服：",
                "",
                f"我的账户在 `{record.event_date}` 被自动续费扣款 **{assessment.currency} {assessment.estimated_recovery:.2f}**"
                f"（订单/订阅号：`{ref_id}`）。本人并未打算继续订阅，且续费后未实际使用该服务，目前已关闭后续免密续费。",
                "",
                "依据《中华人民共和国消费者权益保护法实施条例》第十条及《网络交易监督管理办法》第十八条关于自动续费显著提醒及简便取消之规定，"
                "请协助原路全额退还本次误扣的续费款项，非常感谢！",
                "",
                legal_block,
                "",
                "---",
                "### 提交前证据核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请核对账号信息后再发送。",
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code == "CN_7D_NO_REASON_RETURN":
        subject = (
            f"【7天无理由退货退款申请】{record.provider} - {record.item_name} "
            f"（订单 {ref_id}，退还 {assessment.currency} {assessment.estimated_recovery:.2f}）"
        )
        body = "\n".join(
            [
                f"您好，{record.provider} 客服：",
                "",
                f"本人于 `{record.event_date}` 购买了 **{record.item_name}**（订单号：`{ref_id}`，"
                f"实付 **{assessment.currency} {record.paid_amount:.2f}**）。",
                f"该订单明确享有「7天无理由退货」服务保障，目前处于 7 日退货期内（截止 `{assessment.deadline_date}`）。",
                "",
                "依据《中华人民共和国消费者权益保护法》第二十五条及第十六条，特申请依法办理七日无理由退货并原路全额退款，"
                "烦请尽快审核通过，感谢配合！",
                "",
                legal_block,
                "",
                "---",
                "### 提交前证据核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请核对订单号与商品完好状态后再发送给客服。",
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code == "PP_ELIGIBLE":
        subject = (
            f"【保价差额申请】订单 {ref_id} - {record.item_name} "
            f"（预计退差 {assessment.currency} {assessment.estimated_recovery:.2f}）"
        )
        body = "\n".join(
            [
                f"您好，{record.provider} 客服：",
                "",
                f"我在 `{record.event_date}` 购买了 **{record.item_name}**（订单号：`{ref_id}`），"
                f"实付 **{record.currency} {record.paid_amount:.2f}**。",
                f"目前该商品仍在平台保价期内（截止 `{assessment.deadline_date}`），同款商品当前页面价格已下降，"
                f"差价为 **{assessment.currency} {assessment.estimated_recovery:.2f}**。",
                "",
                "依据《中华人民共和国消费者权益保护法》第十六条及《中华人民共和国民法典》第五百零九条，"
                "经营者应当按照与消费者的约定全面履行保价承诺。麻烦协助核实并原路退回差价，感谢处理！",
                "",
                legal_block,
                "",
                "---",
                "### 提交前证据核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请核对订单号与当前降价截图后再发送给客服。",
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code.startswith("CN_EXPRESS_"):
        subject = (
            f"【快递理赔申请】{record.provider} 运单 {ref_id} "
            f"（申请赔付 {assessment.currency} {assessment.estimated_recovery:.2f}）"
        )
        body = "\n".join(
            [
                f"您好，{record.provider} 客服/理赔专员：",
                "",
                f"本人于 `{record.event_date}` 寄出/收取的快件（运单号：`{ref_id}`，物品：{record.item_name}）出现异常：",
                f"- **依据规则**：{assessment.rule_name}",
                f"- **理赔说明**：{assessment.reasoning}",
                f"- **申请赔付金额**：**{assessment.currency} {assessment.estimated_recovery:.2f}**",
                "",
                "依据《快递暂行条例》第二十七条及《中华人民共和国民法典》第五百零九条，"
                "请贵司在 7 日内核实并给出书面理赔方案；如逾期未妥善处理，本人将依法向国家邮政局 12305 申诉平台反映。",
                "",
                legal_block,
                "",
                "---",
                "### 提交前证据核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请补全运单号与物流截图后再提交。",
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code.startswith("CN_RAIL_"):
        subject = f"【12306 晚点/停运免手续费退票申请】{record.item_name}（订单 {ref_id}）"
        body = "\n".join(
            [
                "您好，中国铁路 12306 客服：",
                "",
                f"本人购买的 `{record.event_date}` **{record.item_name}**（订单号：`{ref_id}`）因列车晚点/停运导致行程受阻。",
                f"依据《中国国家铁路集团有限公司铁路旅客运输规程》第五十条、第五十一条，特申请免手续费全额退票/退还已扣手续费，"
                f"涉及金额 **{assessment.currency} {assessment.estimated_recovery:.2f}**。",
                "",
                f"- **核验说明**：{assessment.reasoning}",
                "",
                legal_block,
                "",
                "请协助在 12306 渠道或车站退票窗口办理，谢谢！",
                "",
                "---",
                "### 提交前证据核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请核对车次与订单号后再提交。",
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code.startswith("CN_SANBAO_"):
        subject = f"【国家三包售后维权】{record.provider} - {record.item_name}（订单 {ref_id}）"
        body = "\n".join(
            [
                f"您好，{record.provider} 售后客服：",
                "",
                f"本人于 `{record.event_date}` 在贵店购买了 **{record.item_name}**（订单号：`{ref_id}`，金额 **{record.currency} {record.paid_amount:.2f}**）。",
                f"该商品目前出现性能故障，依据《中华人民共和国消费者权益保护法》第二十四条及《部分商品修理更换退货责任规定》（国家“三包”规定），"
                "特申请依法办理免费退货/换新处理，并由经营者承担必要运输费用：",
                f"- **事实与依据**：{assessment.reasoning}",
                "",
                legal_block,
                "",
                "烦请尽快安排上门取件或官方检测换新，感谢配合！",
                "",
                "---",
                "### 提交前证据核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请附故障视频与订单截图后再发送。",
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code == "CN_DELIVERY_FOOD_SAFETY":
        subject = (
            f"【食品安全赔偿申诉】{record.provider} - {record.item_name}（订单 {ref_id}，"
            f"依食安法第148条主张 CNY {assessment.estimated_recovery:.2f}）"
        )
        body = "\n".join(
            [
                f"您好，{record.provider} 食品安全售后专员：",
                "",
                f"本人于 `{record.event_date}` 订购的 **{record.item_name}**（订单号：`{ref_id}`，实付 **{record.currency} {record.paid_amount:.2f}**）"
                "存在不符合食品安全标准的问题（混有异物/变质等）。",
                "",
                f"依据《中华人民共和国食品安全法》第三十四条第六项及第一百四十八条，特要求退还餐费并依法支付法定惩罚性赔偿金 "
                f"**{assessment.currency} {assessment.estimated_recovery:.2f}**（价款十倍，不足一千元按一千元计）。",
                "",
                legal_block,
                "",
                "---",
                "### 提交前证据核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请附清晰餐品异常照片/视频后再提交。",
            ]
        )
        return subject, body, citation_dicts

    if assessment.rule_code.startswith("CC_"):
        card_name = str(record.metadata.get("card_name", record.provider))
        subject = (
            f"【信用卡权益理赔申请】{card_name} - {record.item_name} "
            f"（最高可赔 {assessment.currency} {assessment.estimated_recovery:.2f}）"
        )
        body = "\n".join(
            [
                f"尊敬的 {card_name} 权益理赔中心：",
                "",
                f"本人于 `{record.event_date}` 使用贵行 **{card_name}** 完成了相关支付"
                f"（参考号/序列号：`{ref_id}`，金额 **{record.currency} {record.paid_amount:.2f}**）。",
                "",
                f"- **适用权益规则**：{assessment.rule_name}",
                f"- **申请理赔上限**：**{assessment.currency} {assessment.estimated_recovery:.2f}**",
                f"- **理赔截止日期**：`{assessment.deadline_date}`",
                "",
                f"**情况说明：**\n{assessment.reasoning}",
                "",
                legal_block,
                "",
                "烦请告知理赔受理编号及材料上传通道，并在法定期限内反馈核定结果。",
                "",
                "持卡人姓名：[请填写姓名]",
                "联系电话 / 邮箱：[请填写联系方式]",
                "",
                "---",
                "### 理赔材料核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请补全个人信息并附带账单/发票后再提交。",
            ]
        )
        return subject, body, citation_dicts

    subject = (
        f"【正式权益索赔申请】{assessment.rule_name} - 参考号 {ref_id} "
        f"（{assessment.currency} {assessment.estimated_recovery:.2f}）"
    )
    body = "\n".join(
        [
            f"尊敬的 {record.provider} 客户关系团队：",
            "",
            f"本人现依据 **{assessment.rule_name}**，就以下订单/行程提交正式补偿/售后申请：",
            f"- **商品 / 行程**：{record.item_name}",
            f"- **订单 / 预订参考号**：`{ref_id}`",
            f"- **发生 / 购买日期**：`{record.event_date}`",
            f"- **申请金额**：**{assessment.currency} {assessment.estimated_recovery:.2f}**",
            "",
            f"**事实与依据说明：**\n{assessment.reasoning}",
            "",
            legal_block,
            "",
            "请核实后在 14 个工作日内将款项原路退回或给出书面处理方案，谢谢。",
            "",
            "申请人：[请填写姓名]",
            "联系方式：[请填写邮箱 / 手机号]",
            "",
            "---",
            "### 证据材料清单（发送前请勾选确认）",
            evidence_lines,
            "",
            "> **人工审批护栏：** `approval_required=True`, `approved=False`。请人工核验全部信息后再发送。",
        ]
    )
    return subject, body, citation_dicts


def _build_en_packet(
    record: VoucherRecord, assessment: EligibilityAssessment, ref_id: str
) -> tuple[str, str]:
    evidence_lines = "\n".join(f"- [ ] {item}" for item in assessment.required_evidence)

    if assessment.rule_code in ("WARRANTY_EXPIRING_SOON", "CC_WARRANTY_EXPIRING_SOON"):
        subject = f"[Action Reminder] Pre-Expiry Hardware Check — {record.item_name}"
        body = "\n".join(
            [
                f"### Pre-Expiry Warranty Checklist ({record.item_name})",
                "",
                f"- **Provider / Card Issuer**: {record.provider}",
                f"- **Reference / S/N**: `{ref_id}`",
                f"- **Coverage Expiry**: `{assessment.deadline_date}`",
                "",
                "**Suggested 5-Minute Inspection Before Expiry:**",
                "1. Check battery health / charging port stability.",
                "2. Check screen dead pixels, hinges, speakers, and Wi-Fi/Bluetooth.",
                "3. If any issue is found, submit a formal warranty or card benefit claim before the expiry date.",
            ]
        )
        return subject, body

    if assessment.rule_code == "SUB_TRIAL_CANCEL_ALERT":
        subject = f"[Subscription Guard] Cancel {record.provider} Trial Before {assessment.deadline_date}"
        body = "\n".join(
            [
                f"### Free Trial Cancellation Alert ({record.item_name})",
                "",
                f"- **Provider**: {record.provider}",
                f"- **Scheduled Billing Date**: `{assessment.deadline_date}`",
                f"- **Amount at Risk**: **{assessment.currency} {assessment.estimated_recovery:.2f}**",
                "",
                "Cancel auto-renewal in your account billing settings (or App Store / Google Play) before the billing date and save a confirmation screenshot.",
            ]
        )
        return subject, body

    if assessment.rule_code.startswith("CC_"):
        card_name = str(record.metadata.get("card_name", record.provider))
        label = (
            "Credit Card Extended Warranty Claim"
            if "WARRANTY" in assessment.rule_code
            else "Credit Card Benefit Claim"
        )
        subject = (
            f"{label} ({card_name}) — Ref {ref_id} "
            f"[{assessment.currency} {assessment.estimated_recovery:.2f}]"
        )
        body = "\n".join(
            [
                f"Dear {card_name} Card Benefits & Claims Team,",
                "",
                f"I am submitting a claim under **{assessment.rule_name}** for the following transaction paid with my eligible card:",
                f"- **Item / Service**: {record.item_name}",
                f"- **Reference / Serial No.**: `{ref_id}`",
                f"- **Date**: `{record.event_date}`",
                f"- **Claimed Coverage (up to)**: **{assessment.currency} {assessment.estimated_recovery:.2f}**",
                "",
                f"**Basis of Claim:**\n{assessment.reasoning}",
                "",
                "Please confirm receipt of this claim and advise on any additional documentation required to complete reimbursement.",
                "",
                "Best regards,",
                "[Your Full Name]",
                "[Last 4 Digits of Card / Contact Email]",
                "",
                "---",
                "### Evidence Checklist (Attach Before Sending)",
                evidence_lines,
                "",
                "> **Guardrail Notice:** `approval_required=True`, `approved=False`. Review and confirm all personal details before sending.",
            ]
        )
        return subject, body

    subject = (
        f"Formal Claim Request ({assessment.rule_name}) — Ref {ref_id} "
        f"[{assessment.currency} {assessment.estimated_recovery:.2f}]"
    )
    body = "\n".join(
        [
            f"Dear {record.provider} Customer Relations Team,",
            "",
            f"I am writing to submit a formal claim under **{assessment.rule_name}** regarding:",
            f"- **Item / Journey**: {record.item_name}",
            f"- **Reference / Order ID**: `{ref_id}`",
            f"- **Date**: {record.event_date}",
            f"- **Claimed Amount**: **{assessment.currency} {assessment.estimated_recovery:.2f}**",
            "",
            f"**Basis of Claim:**\n{assessment.reasoning}",
            "",
            "Please process this reimbursement/remediation to my original payment method or provide confirmation within 14 days.",
            "",
            "Best regards,",
            "[Your Full Name]",
            "[Your Contact Email / IBAN if required]",
            "",
            "---",
            "### Evidence Checklist (Attach Before Sending)",
            evidence_lines,
            "",
            "> **Guardrail Notice:** `approval_required=True`, `approved=False`. Review and confirm all personal details before sending.",
        ]
    )
    return subject, body


def build_claim_packet(
    record: VoucherRecord,
    assessment: EligibilityAssessment,
    language: str = "auto",
) -> ClaimPacket:
    """Generate a bilingual (ZH/EN) human-reviewable claim packet (never auto-sent)."""
    ref_id = (
        record.metadata.get("waybill_no")
        or record.metadata.get("booking_ref")
        or record.metadata.get("order_id")
        or record.metadata.get("serial_number")
        or record.voucher_id
    )
    resolved_lang = detect_claim_language(record, language=language)

    citations: List[Dict[str, str]] = []
    if resolved_lang == "zh":
        subject, body, citations = _build_zh_packet(record, assessment, str(ref_id))
    else:
        subject, body = _build_en_packet(record, assessment, str(ref_id))

    # PII patterns (phone/ID/bank card) must not leak into packets even when
    # provider/item fields contain them; order/waybill numbers are preserved
    # by redact_pii. Direct callers get the same protection as orchestrator.
    subject = redact_pii(subject).redacted_text
    body = redact_pii(body).redacted_text
    return ClaimPacket(
        voucher_id=record.voucher_id,
        provider=redact_pii(str(record.provider)).redacted_text,
        subject=subject,
        body_markdown=body,
        attachments_checklist=list(assessment.required_evidence),
        estimated_recovery=assessment.estimated_recovery,
        currency=assessment.currency,
        approval_required=True,
        approved=False,
        language=resolved_lang,
        legal_citations=citations,
    )


def build_escalation_letter(
    tracking: ClaimTrackingRecord,
    *,
    reason: str = "No response after 14 days",
    language: str = "auto",
) -> EscalationLetter:
    """Generate a formal regulatory/ombudsman escalation draft with verified PRC legal citations."""
    curr = tracking.currency.upper()
    code = tracking.rule_code.upper()
    prov_low = tracking.provider.lower()

    if code.startswith("CN_EXPRESS") or any(k in prov_low for k in ("顺丰", "sf ", "中通", "圆通", "申通", "韵达", "ems", "京东物流")):
        authority = "国家邮政局申诉网站（12305 邮政业消费者申诉中心）"
        channel = "https://sswz.spb.gov.cn/ 或拨打 010-12305"
        lang = "zh" if language == "auto" else language
    elif code.startswith("CAAC") or any(k in prov_low for k in ("国航", "东航", "南航", "air china", "china eastern", "china southern")):
        authority = "中国民航局消费者事务中心（12326）"
        channel = "https://www.12326.cn/ 或拨打 12326"
        lang = "zh" if language == "auto" else language
    elif code.startswith("CN_RAIL") or "12306" in prov_low:
        authority = "中国铁路 12306 客服投诉 / 国家铁路局履职反馈渠道"
        channel = "拨打 12306 转人工投诉或通过国家铁路局官网提交"
        lang = "zh" if language == "auto" else language
    elif curr in ("CNY", "RMB") or any(h in prov_low for h in _CHINESE_PROVIDER_HINTS) or _CJK_PATTERN.search(tracking.provider):
        authority = "全国 12315 消费者投诉举报平台（市场监管总局）"
        channel = "https://www.12315.cn/ 或微信/支付宝搜索“12315”小程序"
        lang = "zh" if language == "auto" else language
    elif "sncf" in prov_low or "air france" in prov_low or "navigo" in prov_low or "COMMUTER" in code:
        authority = "Médiateur Tourisme et Voyage (MTV) / Médiateur SNCF"
        channel = "https://www.mtv.travel/ or https://mediation.sncf-voyageurs.com/"
        lang = "en" if language == "auto" else language
    elif code.startswith("USDOT") or curr == "USD":
        authority = "U.S. Department of Transportation (DOT) Aviation Consumer Protection"
        channel = "https://secure.dot.gov/air-travel-complaint"
        lang = "en" if language == "auto" else language
    else:
        authority = "European Consumer Centre (ECC-Net) / National Enforcement Body"
        channel = "https://commission.europa.eu/live-work-travel-eu/consumer-rights-and-complaints"
        lang = "en" if language == "auto" else language

    citations: List[Dict[str, str]] = []
    if lang == "zh":
        citations = [c.to_dict() for c in get_cn_legal_citations(tracking.rule_code)]
        legal_block = format_cn_legal_basis(tracking.rule_code)
        subject = f"【升级投诉申诉】{tracking.provider} 逾期未妥善处理索赔（单号 {tracking.voucher_id}）"
        body = "\n".join(
            [
                f"致 {authority}：",
                "",
                f"本人此前已于 `{tracking.sent_date or tracking.created_date}` 向 **{tracking.provider}** 提交正式权益索赔"
                f"（内部单号：`{tracking.voucher_id}`，规则：`{tracking.rule_code}`，涉及金额 **{tracking.currency} {tracking.estimated_recovery:.2f}**）。",
                "",
                f"**升级事由**：{reason}",
                "",
                "鉴于经营者未在合理期限内履行法定/约定补偿义务，特向贵机构提交书面投诉与调解申请，并随附原始凭证、沟通记录及逾期证明。",
                "",
                legal_block,
                "",
                f"- **建议提交渠道**：{channel}",
                "- **申请人**：[请填写姓名与联系方式]",
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请核验事实与附件后再正式提交。",
            ]
        )
    else:
        subject = (
            f"Formal Escalation Complaint Against {tracking.provider} — "
            f"Ref {tracking.voucher_id} ({tracking.currency} {tracking.estimated_recovery:.2f})"
        )
        body = "\n".join(
            [
                f"To: {authority}",
                "",
                f"I am escalating an unresolved consumer claim against **{tracking.provider}** "
                f"(Reference: `{tracking.voucher_id}`, Rule: `{tracking.rule_code}`, Amount: **{tracking.currency} {tracking.estimated_recovery:.2f}**).",
                "",
                f"- **Initial Claim Submitted**: `{tracking.sent_date or tracking.created_date}`",
                f"- **Escalation Trigger**: {reason}",
                f"- **Official Filing Portal**: {channel}",
                "",
                "Despite providing complete documentation, the provider has failed to resolve or honor this statutory/contractual obligation. "
                "I respectfully request formal mediation/enforcement review.",
                "",
                "Sincerely,",
                "[Your Full Name & Contact Details]",
                "",
                "> **Guardrail Notice:** `approval_required=True`, `approved=False`. Verify all dates and attach your initial claim PDF before filing.",
            ]
        )

    return EscalationLetter(
        voucher_id=tracking.voucher_id,
        authority=authority,
        channel_hint=channel,
        language=lang,
        subject=subject,
        body_markdown=body,
        approval_required=True,
        approved=False,
        legal_citations=citations,
    )


def build_summary_markdown(result: AgentRunResult) -> str:
    """Render an executive Markdown dashboard of recoverable rights."""
    totals = ", ".join(
        f"**{curr} {amt:.2f}**" for curr, amt in sorted(result.total_recoverable_by_currency.items())
    ) or "**0.00**"

    lines: List[str] = [
        "# Personal Rights Recovery Report",
        "",
        f"- **Evaluation Date**: `{result.as_of_date}`",
        f"- **Vouchers Scanned**: `{len(result.records)}`",
        f"- **Actionable Claims / Alerts**: `{len(result.claim_packets)}`",
        f"- **Estimated Recoverable Total**: {totals}",
        "",
        "## Assessment Breakdown",
        "",
        "| Voucher | Provider | Rule | Status | Est. Recovery | Deadline |",
        "|---|---|---|---|---:|---|",
    ]

    record_map = {r.voucher_id: r for r in result.records}
    for assess in result.assessments:
        rec = record_map[assess.voucher_id]
        status = "ELIGIBLE" if assess.eligible else "NO_ACTION"
        recovery_str = (
            f"{assess.currency} {assess.estimated_recovery:.2f}"
            if assess.estimated_recovery > 0
            else "Alert Only" if assess.eligible else "-"
        )
        lines.append(
            f"| `{assess.voucher_id}` | {rec.provider} | {assess.rule_code} | "
            f"**{status}** | {recovery_str} | `{assess.deadline_date or '-'}` |"
        )

    lines.extend(["", "## Next Steps (Human Approval Required)"])
    for idx, packet in enumerate(result.claim_packets, start=1):
        lines.append(
            f"{idx}. **`{packet.voucher_id}` ({packet.provider}) [{packet.language.upper()}]**: "
            f"{packet.subject} (`approved={packet.approved}`)"
        )

    return "\n".join(lines) + "\n"
