"""Bilingual (ZH / EN) approval-gated claim packet and executive summary builders."""

from __future__ import annotations

import re
from typing import List

from .models import AgentRunResult, ClaimPacket, EligibilityAssessment, VoucherRecord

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
    "suning",
    "alipay",
    "wechat",
    "air china",
    "china eastern",
    "china southern",
    "cmb",
    "icbc",
    "boc",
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
) -> tuple[str, str]:
    evidence_lines = "\n".join(f"- [ ] {item}" for item in assessment.required_evidence)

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
            ]
        )
        return subject, body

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
                "麻烦协助核实并办理保价退差（原路退回至支付账户），感谢处理！",
                "",
                "---",
                "### 提交前证据核对清单",
                evidence_lines,
                "",
                "> **人工审批护栏：** `approval_required=True`, `approved=False`。请核对订单号与当前降价截图后再发送给客服。",
            ]
        )
        return subject, body

    if assessment.rule_code in ("CC_WARRANTY_ELIGIBLE", "CC_WARRANTY_USE_BASE_FIRST"):
        card_name = str(record.metadata.get("card_name", record.provider))
        subject = (
            f"【信用卡延保理赔申请】{card_name} - {record.item_name} "
            f"（最高可赔 {assessment.currency} {assessment.estimated_recovery:.2f}）"
        )
        extra_note = (
            "注：当前仍在原厂质保期内，建议优先联系品牌官方免费维修；如遇拒保或超期，可直接启用本信用卡延保理赔。"
            if assessment.rule_code == "CC_WARRANTY_USE_BASE_FIRST"
            else "该商品已过原厂基础质保期，现处于本卡自带延长保修保障期内，特此申请维修/理赔赔付。"
        )
        body = "\n".join(
            [
                f"尊敬的 {card_name} 权益理赔中心：",
                "",
                f"本人于 `{record.event_date}` 使用贵行 **{card_name}** 全额购买了 **{record.item_name}**"
                f"（交易/序列号：`{ref_id}`，金额 **{record.currency} {record.paid_amount:.2f}**）。",
                "",
                f"{extra_note}",
                f"- **适用规则**：{assessment.rule_name}",
                f"- **申请理赔上限**：**{assessment.currency} {assessment.estimated_recovery:.2f}**",
                f"- **保障截止日期**：`{assessment.deadline_date}`",
                "",
                "烦请告知理赔受理编号及材料上传通道，并在 14 个工作日内反馈审核结果。",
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
        return subject, body

    # General Chinese formal claim letter (flight / rail / statutory warranty)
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
    return subject, body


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

    if assessment.rule_code in ("CC_WARRANTY_ELIGIBLE", "CC_WARRANTY_USE_BASE_FIRST"):
        card_name = str(record.metadata.get("card_name", record.provider))
        subject = (
            f"Credit Card Extended Warranty Claim ({card_name}) — Ref {ref_id} "
            f"[{assessment.currency} {assessment.estimated_recovery:.2f}]"
        )
        body = "\n".join(
            [
                f"Dear {card_name} Card Benefits & Claims Team,",
                "",
                f"I am submitting a claim under **{assessment.rule_name}** for the following purchase made with my eligible card:",
                f"- **Item**: {record.item_name}",
                f"- **Reference / Serial No.**: `{ref_id}`",
                f"- **Purchase Date**: `{record.event_date}`",
                f"- **Original Purchase Price**: {record.currency} {record.paid_amount:.2f}",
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
        record.metadata.get("booking_ref")
        or record.metadata.get("order_id")
        or record.metadata.get("serial_number")
        or record.voucher_id
    )
    resolved_lang = detect_claim_language(record, language=language)

    if resolved_lang == "zh":
        subject, body = _build_zh_packet(record, assessment, str(ref_id))
    else:
        subject, body = _build_en_packet(record, assessment, str(ref_id))

    return ClaimPacket(
        voucher_id=record.voucher_id,
        provider=record.provider,
        subject=subject,
        body_markdown=body,
        attachments_checklist=list(assessment.required_evidence),
        estimated_recovery=assessment.estimated_recovery,
        currency=assessment.currency,
        approval_required=True,
        approved=False,
        language=resolved_lang,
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
