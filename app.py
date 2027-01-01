"""Local-first Streamlit UI for the Personal Rights Recovery Agent (v0.5.0).

Run locally with:
    pip install -e ".[ui,pdf]"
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
    build_evidence_binder_pdf,
    load_demo_vouchers,
    load_extended_demo_vouchers,
    scan_voucher_directory,
)
from rights_agent.ui_helpers import build_claims_zip_bytes, parse_uploaded_file_bytes


def _render_sidebar() -> Tuple[str, date, str, List[object], str, bool, str]:
    st.sidebar.title("Rights Recovery Agent")
    st.sidebar.caption("100% local execution — your receipts and tickets never leave your machine.")

    mode = st.sidebar.radio(
        "Input Source",
        options=[
            "Extended Demo (8 Full Scenarios)",
            "Offline Demo (4 Core Scenarios)",
            "Upload Vouchers (PDF / TXT / JSON)",
            "Scan Local Folder",
        ],
        index=0,
    )

    language = st.sidebar.selectbox(
        "Claim Draft Language",
        options=["auto", "zh", "en"],
        index=0,
        help="auto: Chinese for CNY / Chinese platforms, English for EUR / international.",
    )

    default_date = date(2027, 1, 1) if "Demo" in mode else date.today()
    as_of = st.sidebar.date_input("Evaluation Date (as-of)", value=default_date)

    uploaded_files: List[object] = []
    folder_path = ""
    recursive = True

    if mode.startswith("Upload"):
        uploaded_files = st.sidebar.file_uploader(
            "Drop PDF, TXT, MD, or JSON vouchers",
            type=["pdf", "txt", "md", "json"],
            accept_multiple_files=True,
        ) or []
    elif mode == "Scan Local Folder":
        folder_path = st.sidebar.text_input("Local Folder Path", value="./examples")
        recursive = st.sidebar.checkbox("Scan subdirectories recursively", value=True)

    tracker_db = st.sidebar.text_input(
        "Local Claim Tracker SQLite DB",
        value="outputs/claims_tracker.db",
    )

    return mode, as_of, language, uploaded_files, folder_path, recursive, tracker_db


def main() -> None:
    st.set_page_config(
        page_title="Rights Recovery Agent",
        page_icon="🧾",
        layout="wide",
    )

    st.title("Personal Rights Recovery Agent")
    st.caption(
        "EU261 / UK261 / US DOT / CAAC Flights · SNCF / Eurostar / DB Rail · Navigo · "
        "Price Protection · Statutory & Card Warranties · Subscription Guard · Card Perks"
    )

    mode, as_of, language, uploaded_files, folder_path, recursive, tracker_db = _render_sidebar()

    records: List[VoucherRecord] = []
    parse_errors: List[Tuple[str, str]] = []

    if mode.startswith("Extended Demo"):
        records = load_extended_demo_vouchers()
    elif mode.startswith("Offline Demo"):
        records = load_demo_vouchers()
    elif mode == "Scan Local Folder":
        if not folder_path.strip() or not Path(folder_path).is_dir():
            st.warning("Enter a valid local folder path in the sidebar to batch-scan.")
            return
        scan = scan_voucher_directory(folder_path, recursive=recursive, skip_errors=True)
        records = scan.records
        parse_errors = [(item["file"], item["reason"]) for item in scan.skipped_files]
    else:
        if not uploaded_files:
            st.info(
                "Upload one or more `.pdf`, `.txt`, `.md`, or `.json` files in the sidebar, "
                "or switch to **Extended Demo (8 Full Scenarios)** to explore all rules immediately."
            )
            return
        for up in uploaded_files:
            try:
                records.extend(parse_uploaded_file_bytes(up.name, up.getvalue()))
            except Exception as exc:
                parse_errors.append((up.name, str(exc)))

    if parse_errors:
        with st.expander(f"Skipped {len(parse_errors)} file(s) with parse errors", expanded=True):
            for fname, reason in parse_errors:
                st.warning(f"**{fname}**: {reason}")

    if not records:
        st.warning("No valid voucher records found to evaluate.")
        return

    agent = RightsRecoveryAgent(as_of=as_of, language=language)
    result = agent.run(records)
    record_map = {r.voucher_id: r for r in result.records}
    assess_map = {a.voucher_id: a for a in result.assessments}

    tab_claims, tab_tracker = st.tabs(["Claims & Evidence Binders", "Claim Lifecycle Tracker & Escalation"])

    with tab_claims:
        totals = result.total_recoverable_by_currency
        totals_label = (
            " + ".join(f"{curr} {amt:,.2f}" for curr, amt in sorted(totals.items()))
            if totals
            else "0.00"
        )

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Vouchers Scanned", len(result.records))
        col2.metric("Actionable Claims / Alerts", len(result.claim_packets))
        col3.metric("Calendar Reminders", len(result.reminders))
        col4.metric("Est. Recoverable Total", totals_label)

        st.subheader("Export Artifacts")
        dl1, dl2, dl3 = st.columns(3)
        dl1.download_button(
            label="Download reminders.ics",
            data=result.ics_content,
            file_name="reminders.ics",
            mime="text/calendar",
            use_container_width=True,
        )
        dl2.download_button(
            label="Download summary.md",
            data=result.summary_markdown,
            file_name="summary.md",
            mime="text/markdown",
            use_container_width=True,
        )
        dl3.download_button(
            label="Download All + PDF Binders (.zip)",
            data=build_claims_zip_bytes(result, include_pdf_binders=True),
            file_name="rights_recovery_bundle.zip",
            mime="application/zip",
            use_container_width=True,
        )

        st.divider()
        st.subheader("Eligibility Assessment")
        table_rows = []
        for assess in result.assessments:
            rec = record_map[assess.voucher_id]
            table_rows.append(
                {
                    "Voucher ID": assess.voucher_id,
                    "Category": rec.category.upper(),
                    "Provider": rec.provider,
                    "Item / Journey": rec.item_name,
                    "Rule": assess.rule_code,
                    "Status": "ELIGIBLE" if assess.eligible else "NO_ACTION",
                    "Est. Recovery": (
                        f"{assess.currency} {assess.estimated_recovery:,.2f}"
                        if assess.estimated_recovery > 0
                        else ("Alert Only" if assess.eligible else "-")
                    ),
                    "Deadline": assess.deadline_date or "-",
                }
            )
        st.dataframe(table_rows, use_container_width=True, hide_index=True)

        st.subheader("Approval-Gated Claim Packets (Editable)")
        for packet in result.claim_packets:
            title = (
                f"[{packet.language.upper()}] {packet.voucher_id} · {packet.provider} · "
                f"{packet.currency} {packet.estimated_recovery:,.2f}"
                if packet.estimated_recovery > 0
                else f"[{packet.language.upper()}] {packet.voucher_id} · {packet.provider} · Reminder"
            )
            with st.expander(title, expanded=False):
                st.caption(
                    f"Language: `{packet.language.upper()}` | "
                    f"Guardrail: `approval_required={packet.approval_required}`, `approved={packet.approved}`"
                )
                edited_body = st.text_area(
                    "Edit claim letter before exporting",
                    value=packet.body_markdown,
                    height=240,
                    key=f"edit_{packet.voucher_id}_{language}",
                )
                reviewed = st.checkbox(
                    "I have reviewed this draft and verified my personal details",
                    key=f"review_{packet.voucher_id}_{language}",
                )
                btn1, btn2 = st.columns(2)
                btn1.download_button(
                    label=f"Download {packet.voucher_id}.md",
                    data=f"# {packet.subject}\n\n{edited_body}\n",
                    file_name=f"{packet.voucher_id}.md",
                    mime="text/markdown",
                    disabled=not reviewed,
                    use_container_width=True,
                    key=f"dl_md_{packet.voucher_id}_{language}",
                )
                edited_packet = type(packet)(**{**packet.to_dict(), "body_markdown": edited_body})
                pdf_bytes = build_evidence_binder_pdf(
                    record_map[packet.voucher_id],
                    assess_map[packet.voucher_id],
                    edited_packet,
                )
                btn2.download_button(
                    label=f"Download {packet.voucher_id}_binder.pdf",
                    data=pdf_bytes,
                    file_name=f"{packet.voucher_id}_binder.pdf",
                    mime="application/pdf",
                    disabled=not reviewed,
                    use_container_width=True,
                    key=f"dl_pdf_{packet.voucher_id}_{language}",
                )

        with st.expander("Agent Execution Trace (Audit Log)", expanded=False):
            st.json(result.trace)

    with tab_tracker:
        st.subheader("Local SQLite Claim Tracker & 14-Day Overdue Escalation")
        tracker = ClaimTracker(tracker_db)

        if st.button("Sync Current Claims into Local Tracker DB"):
            for packet in result.claim_packets:
                tracker.upsert_from_packet(packet, assess_map[packet.voucher_id], today=as_of)
            st.success(f"Synced {len(result.claim_packets)} claim(s) into `{tracker_db}`.")

        tracked = tracker.list_claims()
        if not tracked:
            st.info("No claims tracked yet. Click **Sync Current Claims into Local Tracker DB** above.")
        else:
            st.dataframe([t.to_dict() for t in tracked], use_container_width=True, hide_index=True)

            selected_id = st.selectbox("Select Claim to Update", [t.voucher_id for t in tracked])
            new_status = st.selectbox(
                "New Status", ["draft", "sent", "follow_up", "escalated", "resolved", "rejected"]
            )
            notes = st.text_input("Notes (optional)", value="")
            if st.button("Update Claim Status"):
                tracker.update_status(selected_id, new_status, today=as_of, notes=notes or None)
                st.success(f"Updated `{selected_id}` -> `{new_status}`.")
                st.rerun()

            escalations = tracker.generate_escalations(as_of=as_of, overdue_days=14, language=language)
            if escalations:
                st.warning(f"Found {len(escalations)} overdue or rejected claim(s) ready for regulatory escalation:")
                for esc in escalations:
                    with st.expander(f"Escalation: {esc.voucher_id} -> {esc.authority}", expanded=True):
                        st.markdown(esc.body_markdown)
                        st.download_button(
                            label=f"Download {esc.voucher_id}_escalation.md",
                            data=f"# {esc.subject}\n\n{esc.body_markdown}\n",
                            file_name=f"{esc.voucher_id}_escalation.md",
                            mime="text/markdown",
                            key=f"dl_esc_{esc.voucher_id}",
                        )


if __name__ == "__main__":
    main()
