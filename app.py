"""Local-first Streamlit UI for Personal Rights Recovery Agent (v0.6.1).

Defaults to China Mainland (中国境内), with one-click switch to International (国外 / 国际).
Includes UTF-8 printable HTML & optional ReportLab CJK PDF evidence binder exports.

Run locally with:
    pip install -e ".[ui,pdf,pdf-cjk]"
    streamlit run app.py
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import List, Tuple

import streamlit as st

from rights_agent import (
    ClaimTracker,
    RightsRecoveryAgent,
    VoucherRecord,
    build_evidence_binder_html,
    build_evidence_binder_pdf,
    has_reportlab_cjk_support,
    load_cn_demo_vouchers,
    load_demo_vouchers,
    load_extended_demo_vouchers,
    scan_voucher_directory,
)
from rights_agent.ui_helpers import build_claims_zip_bytes, parse_uploaded_file_bytes


def _render_sidebar() -> Tuple[str, str, date, str, List[object], str, bool, str]:
    region_choice = st.sidebar.radio(
        "使用地区 / Region",
        options=["🇨🇳 中国境内（默认）", "🌍 国外 / 国际（欧美等）"],
        index=0,
    )
    is_cn = region_choice.startswith("🇨🇳")

    if is_cn:
        st.sidebar.title("个人隐形权益追回助手")
        st.sidebar.caption("100% 本地运行 — 发票、订单与车票绝不上传任何外部服务器。")
        mode = st.sidebar.radio(
            "凭证来源",
            options=[
                "中国境内示例（6 大高频场景）",
                "拖拽上传凭证（PDF / TXT / JSON）",
                "扫描本地文件夹",
            ],
            index=0,
        )
        language = st.sidebar.selectbox(
            "话术 / 索赔函语言",
            options=["zh", "auto", "en"],
            index=0,
            help="默认中文客服话术/正式函；选 auto 按币种和平台自动判断。",
        )
        default_date = date(2027, 1, 1) if "示例" in mode else date.today()
        as_of = st.sidebar.date_input("评估日期（as-of）", value=default_date)
    else:
        st.sidebar.title("Rights Recovery Agent")
        st.sidebar.caption("100% local execution — your receipts and tickets never leave your machine.")
        mode = st.sidebar.radio(
            "Input Source",
            options=[
                "International Extended Demo (8 Scenarios)",
                "Core International Demo (4 Scenarios)",
                "Upload Vouchers (PDF / TXT / JSON)",
                "Scan Local Folder",
            ],
            index=0,
        )
        language = st.sidebar.selectbox(
            "Claim Draft Language",
            options=["auto", "en", "zh"],
            index=0,
            help="auto: English for EUR/USD/GBP, Chinese for CNY/Chinese platforms.",
        )
        default_date = date(2027, 1, 1) if "Demo" in mode else date.today()
        as_of = st.sidebar.date_input("Evaluation Date (as-of)", value=default_date)

    uploaded_files: List[object] = []
    folder_path = ""
    recursive = True

    if "上传" in mode or mode.startswith("Upload"):
        uploaded_files = st.sidebar.file_uploader(
            "拖入 PDF 发票、TXT 订单文本或 JSON 凭证" if is_cn else "Drop PDF, TXT, MD, or JSON vouchers",
            type=["pdf", "txt", "md", "json"],
            accept_multiple_files=True,
        ) or []
    elif "文件夹" in mode or mode == "Scan Local Folder":
        folder_path = st.sidebar.text_input(
            "本地文件夹路径" if is_cn else "Local Folder Path",
            value="./examples",
        )
        recursive = st.sidebar.checkbox(
            "递归扫描子文件夹" if is_cn else "Scan subdirectories recursively",
            value=True,
        )

    tracker_db = st.sidebar.text_input(
        "本地理赔追踪数据库 (SQLite)" if is_cn else "Local Claim Tracker SQLite DB",
        value="outputs/claims_tracker.db",
    )

    return ("cn" if is_cn else "intl"), mode, as_of, language, uploaded_files, folder_path, recursive, tracker_db


def main() -> None:
    st.set_page_config(
        page_title="个人隐形权益追回助手 · Rights Recovery Agent",
        page_icon="🧾",
        layout="wide",
    )

    region, mode, as_of, language, uploaded_files, folder_path, recursive, tracker_db = _render_sidebar()
    is_cn = region == "cn"
    cjk_pdf_ready = has_reportlab_cjk_support()

    if is_cn:
        st.title("🧾 个人隐形权益追回助手（中国境内版）")
        st.caption(
            "京东/淘宝保价 · 国内航班延误（CAAC / 12326） · 12306 高铁晚点/停运免手续费退票 · "
            "顺丰/快递超时破损（12305） · 国家三包 7/15 天退换 · 外卖超时/食安 · 自动续费误扣退款"
        )
    else:
        st.title("🧾 Personal Rights Recovery Agent (International)")
        st.caption(
            "EU261 / UK261 / US DOT Flights · SNCF / Eurostar / DB Rail · Navigo · "
            "Price Protection · Statutory & Card Extended Warranties · Subscription Guard · Card Perks"
        )

    records: List[VoucherRecord] = []
    parse_errors: List[Tuple[str, str]] = []

    if mode.startswith("中国境内示例"):
        records = load_cn_demo_vouchers()
    elif mode.startswith("International Extended Demo"):
        records = load_extended_demo_vouchers()
    elif mode.startswith("Core International Demo"):
        records = load_demo_vouchers()
    elif "文件夹" in mode or mode == "Scan Local Folder":
        if not folder_path.strip() or not Path(folder_path).is_dir():
            st.warning("请在左侧输入有效的本地文件夹路径。" if is_cn else "Enter a valid local folder path in the sidebar.")
            return
        scan = scan_voucher_directory(folder_path, recursive=recursive, skip_errors=True)
        records = scan.records
        parse_errors = [(item["file"], item["reason"]) for item in scan.skipped_files]
    else:
        if not uploaded_files:
            st.info(
                "请在左侧拖入 `.pdf` / `.txt` / `.md` / `.json` 凭证文件，或直接切回 **中国境内示例（6 大高频场景）** 立即体验。"
                if is_cn
                else "Upload one or more `.pdf`, `.txt`, `.md`, or `.json` files in the sidebar, or switch to a built-in Demo."
            )
            return
        for up in uploaded_files:
            try:
                records.extend(parse_uploaded_file_bytes(up.name, up.getvalue()))
            except Exception as exc:
                parse_errors.append((up.name, str(exc)))

    if parse_errors:
        title = f"已跳过 {len(parse_errors)} 个无法解析的文件" if is_cn else f"Skipped {len(parse_errors)} file(s) with parse errors"
        with st.expander(title, expanded=True):
            for fname, reason in parse_errors:
                st.warning(f"**{fname}**: {reason}")

    if not records:
        st.warning("未找到可评估的有效凭证。" if is_cn else "No valid voucher records found to evaluate.")
        return

    agent = RightsRecoveryAgent(as_of=as_of, language=language)
    result = agent.run(records)
    record_map = {r.voucher_id: r for r in result.records}
    assess_map = {a.voucher_id: a for a in result.assessments}

    tab_labels = (
        ["💰 权益评估与索赔材料", "📋 理赔进度追踪与超期升级（12315 / 12305 / 12326）"]
        if is_cn
        else ["💰 Claims & Evidence Binders", "📋 Claim Lifecycle Tracker & Escalation"]
    )
    tab_claims, tab_tracker = st.tabs(tab_labels)

    with tab_claims:
        totals = result.total_recoverable_by_currency
        totals_label = (
            " + ".join(f"{curr} {amt:,.2f}" for curr, amt in sorted(totals.items()))
            if totals
            else "0.00"
        )

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("已扫描凭证" if is_cn else "Vouchers Scanned", len(result.records))
        col2.metric("可维权 / 提醒项" if is_cn else "Actionable Claims / Alerts", len(result.claim_packets))
        col3.metric("日历截止提醒" if is_cn else "Calendar Reminders", len(result.reminders))
        col4.metric("预计可追回总额" if is_cn else "Est. Recoverable Total", totals_label)

        if not cjk_pdf_ready and any(p.language == "zh" for p in result.claim_packets):
            st.info(
                "提示：当前环境未安装可选中文字体 PDF 引擎 `reportlab`，已自动附带 **UTF-8 可打印 HTML 证据本**（浏览器打开即可无损打印/另存为 PDF）；"
                "如需原生中文 PDF 导出，可运行 `pip install -e \".[pdf-cjk]\"`。"
                if is_cn
                else "Tip: Optional `reportlab` is not installed for native Chinese PDF rendering. Use the companion UTF-8 printable HTML binder or install `pip install -e \".[pdf-cjk]\"`."
            )

        st.subheader("一键导出材料" if is_cn else "Export Artifacts")
        dl1, dl2, dl3 = st.columns(3)
        dl1.download_button(
            label="导出日历提醒 (reminders.ics)" if is_cn else "Download reminders.ics",
            data=result.ics_content,
            file_name="reminders.ics",
            mime="text/calendar",
            use_container_width=True,
        )
        dl2.download_button(
            label="导出汇总报告 (summary.md)" if is_cn else "Download summary.md",
            data=result.summary_markdown,
            file_name="summary.md",
            mime="text/markdown",
            use_container_width=True,
        )
        dl3.download_button(
            label="打包全部索赔函 + HTML/PDF 证据本 (.zip)" if is_cn else "Download All + HTML/PDF Binders (.zip)",
            data=build_claims_zip_bytes(result, include_pdf_binders=True, include_html_binders=True),
            file_name="rights_recovery_bundle.zip",
            mime="application/zip",
            use_container_width=True,
        )

        st.divider()
        st.subheader("逐条权益核验结果" if is_cn else "Eligibility Assessment")
        table_rows = []
        for assess in result.assessments:
            rec = record_map[assess.voucher_id]
            table_rows.append(
                {
                    ("凭证号" if is_cn else "Voucher ID"): assess.voucher_id,
                    ("类别" if is_cn else "Category"): rec.category.upper(),
                    ("平台 / 服务商" if is_cn else "Provider"): rec.provider,
                    ("商品 / 行程" if is_cn else "Item / Journey"): rec.item_name,
                    ("命中规则" if is_cn else "Rule"): assess.rule_code,
                    ("判定" if is_cn else "Status"): (
                        ("可维权" if assess.eligible else "暂不满足")
                        if is_cn
                        else ("ELIGIBLE" if assess.eligible else "NO_ACTION")
                    ),
                    ("预计可追回" if is_cn else "Est. Recovery"): (
                        f"{assess.currency} {assess.estimated_recovery:,.2f}"
                        if assess.estimated_recovery > 0
                        else (("仅提醒" if is_cn else "Alert Only") if assess.eligible else "-")
                    ),
                    ("截止日期" if is_cn else "Deadline"): assess.deadline_date or "-",
                }
            )
        st.dataframe(table_rows, use_container_width=True, hide_index=True)

        st.subheader("人工审批制索赔话术 / 函件（支持在线编辑）" if is_cn else "Approval-Gated Claim Packets (Editable)")
        for packet in result.claim_packets:
            title = (
                f"[{packet.language.upper()}] {packet.voucher_id} · {packet.provider} · "
                f"{packet.currency} {packet.estimated_recovery:,.2f}"
                if packet.estimated_recovery > 0
                else f"[{packet.language.upper()}] {packet.voucher_id} · {packet.provider} · {'提醒' if is_cn else 'Reminder'}"
            )
            with st.expander(title, expanded=False):
                st.caption(
                    f"语言：`{packet.language.upper()}` | 审批护栏：`approval_required={packet.approval_required}`，`approved={packet.approved}`"
                    if is_cn
                    else f"Language: `{packet.language.upper()}` | Guardrail: `approval_required={packet.approval_required}`, `approved={packet.approved}`"
                )
                edited_body = st.text_area(
                    "导出前可直接修改正文（补全姓名、订单号、收款账号等）" if is_cn else "Edit claim letter before exporting",
                    value=packet.body_markdown,
                    height=240,
                    key=f"edit_{region}_{packet.voucher_id}_{language}",
                )
                reviewed = st.checkbox(
                    "我已人工核对以上草稿及个人订单信息" if is_cn else "I have reviewed this draft and verified my personal details",
                    key=f"review_{region}_{packet.voucher_id}_{language}",
                )
                edited_packet = type(packet)(**{**packet.to_dict(), "body_markdown": edited_body})
                html_str = build_evidence_binder_html(
                    record_map[packet.voucher_id],
                    assess_map[packet.voucher_id],
                    edited_packet,
                )
                pdf_bytes = build_evidence_binder_pdf(
                    record_map[packet.voucher_id],
                    assess_map[packet.voucher_id],
                    edited_packet,
                )

                btn1, btn2, btn3 = st.columns(3)
                btn1.download_button(
                    label=f"下载话术 ({packet.voucher_id}.md)" if is_cn else f"Download {packet.voucher_id}.md",
                    data=f"# {packet.subject}\n\n{edited_body}\n",
                    file_name=f"{packet.voucher_id}.md",
                    mime="text/markdown",
                    disabled=not reviewed,
                    use_container_width=True,
                    key=f"dl_md_{region}_{packet.voucher_id}_{language}",
                )
                btn2.download_button(
                    label=f"下载中文可打印 HTML ({packet.voucher_id}_binder.html)" if is_cn else f"Download {packet.voucher_id}_binder.html",
                    data=html_str,
                    file_name=f"{packet.voucher_id}_binder.html",
                    mime="text/html",
                    disabled=not reviewed,
                    use_container_width=True,
                    key=f"dl_html_{region}_{packet.voucher_id}_{language}",
                )
                btn3.download_button(
                    label=f"下载 PDF 证据本 ({packet.voucher_id}_binder.pdf)" if is_cn else f"Download {packet.voucher_id}_binder.pdf",
                    data=pdf_bytes,
                    file_name=f"{packet.voucher_id}_binder.pdf",
                    mime="application/pdf",
                    disabled=not reviewed,
                    use_container_width=True,
                    key=f"dl_pdf_{region}_{packet.voucher_id}_{language}",
                )

        with st.expander("Agent 执行轨迹审计日志" if is_cn else "Agent Execution Trace (Audit Log)", expanded=False):
            st.json(result.trace)

    with tab_tracker:
        st.subheader(
            "本地 SQLite 理赔追踪与 14 天超期自动升级"
            if is_cn
            else "Local SQLite Claim Tracker & 14-Day Overdue Escalation"
        )
        tracker = ClaimTracker(tracker_db)

        if st.button("将当前索赔同步至本地追踪库" if is_cn else "Sync Current Claims into Local Tracker DB"):
            for packet in result.claim_packets:
                tracker.upsert_from_packet(packet, assess_map[packet.voucher_id], today=as_of)
            st.success(
                f"已将 {len(result.claim_packets)} 条记录同步至 `{tracker_db}`。"
                if is_cn
                else f"Synced {len(result.claim_packets)} claim(s) into `{tracker_db}`."
            )

        tracked = tracker.list_claims()
        if not tracked:
            st.info(
                "当前追踪库为空，点击上方按钮即可一键同步。"
                if is_cn
                else "No claims tracked yet. Click the button above to sync."
            )
        else:
            st.dataframe([t.to_dict() for t in tracked], use_container_width=True, hide_index=True)

            selected_id = st.selectbox("选择要更新的单号" if is_cn else "Select Claim to Update", [t.voucher_id for t in tracked])
            new_status = st.selectbox(
                "更新状态" if is_cn else "New Status",
                ["draft", "sent", "follow_up", "escalated", "resolved", "rejected"],
            )
            notes = st.text_input("备注（可选）" if is_cn else "Notes (optional)", value="")
            if st.button("保存状态" if is_cn else "Update Claim Status"):
                tracker.update_status(selected_id, new_status, today=as_of, notes=notes or None)
                st.success(f"已更新 `{selected_id}` -> `{new_status}`。")
                st.rerun()

            escalations = tracker.generate_escalations(as_of=as_of, overdue_days=14, language=language)
            if escalations:
                st.warning(
                    f"检测到 {len(escalations)} 条被拒或超 14 天未解决的案件，已自动生成升级投诉函："
                    if is_cn
                    else f"Found {len(escalations)} overdue or rejected claim(s) ready for escalation:"
                )
                for esc in escalations:
                    with st.expander(f"{'升级投诉' if is_cn else 'Escalation'}: {esc.voucher_id} -> {esc.authority}", expanded=True):
                        st.markdown(esc.body_markdown)
                        st.download_button(
                            label=f"下载升级投诉函 ({esc.voucher_id}_escalation.md)" if is_cn else f"Download {esc.voucher_id}_escalation.md",
                            data=f"# {esc.subject}\n\n{esc.body_markdown}\n",
                            file_name=f"{esc.voucher_id}_escalation.md",
                            mime="text/markdown",
                            key=f"dl_esc_{region}_{esc.voucher_id}",
                        )


if __name__ == "__main__":
    main()
