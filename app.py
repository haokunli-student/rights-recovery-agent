"""Lightweight local Streamlit UI for the Personal Rights Recovery Agent.

Run locally with:
    pip install -e ".[ui,pdf]"
    streamlit run app.py
"""

from __future__ import annotations

from datetime import date
from typing import List, Tuple

import streamlit as st

from rights_agent import RightsRecoveryAgent, VoucherRecord
from rights_agent.parser import load_demo_vouchers
from rights_agent.ui_helpers import build_claims_zip_bytes, parse_uploaded_file_bytes


def _render_sidebar() -> Tuple[str, date, List[object]]:
    st.sidebar.title("Rights Recovery Agent")
    st.sidebar.caption("100% local execution — your receipts and tickets never leave your machine.")

    mode = st.sidebar.radio(
        "Input Source",
        options=["Offline Demo (4 Scenarios)", "Upload Vouchers (PDF / TXT / JSON)"],
        index=0,
    )

    default_date = date(2027, 1, 1) if mode.startswith("Offline Demo") else date.today()
    as_of = st.sidebar.date_input("Evaluation Date (as-of)", value=default_date)

    uploaded_files: List[object] = []
    if mode.startswith("Upload"):
        uploaded_files = st.sidebar.file_uploader(
            "Drop PDF, TXT, MD, or JSON vouchers",
            type=["pdf", "txt", "md", "json"],
            accept_multiple_files=True,
        ) or []
        st.sidebar.info(
            "Tip: Install optional PDF support via `pip install -e \".[pdf]\"` to parse PDF invoices/tickets."
        )

    return mode, as_of, uploaded_files


def main() -> None:
    st.set_page_config(
        page_title="Rights Recovery Agent",
        page_icon="🧾",
        layout="wide",
    )

    st.title("Personal Rights Recovery Agent")
    st.caption(
        "EU261 Flight Delays · SNCF G30 & EU Rail Delays · E-Commerce Price Protection · Warranty Deadlines"
    )

    mode, as_of, uploaded_files = _render_sidebar()

    records: List[VoucherRecord] = []
    parse_errors: List[Tuple[str, str]] = []

    if mode.startswith("Offline Demo"):
        records = load_demo_vouchers()
    else:
        if not uploaded_files:
            st.info(
                "Upload one or more `.pdf`, `.txt`, `.md`, or `.json` files in the sidebar, "
                "or switch to **Offline Demo (4 Scenarios)** to try it immediately."
            )
            return

        for up in uploaded_files:
            try:
                parsed = parse_uploaded_file_bytes(up.name, up.getvalue())
                records.extend(parsed)
            except Exception as exc:
                parse_errors.append((up.name, str(exc)))

    if parse_errors:
        with st.expander(f"Skipped {len(parse_errors)} file(s) with parse errors", expanded=True):
            for fname, reason in parse_errors:
                st.warning(f"**{fname}**: {reason}")

    if not records:
        st.warning("No valid voucher records found to evaluate.")
        return

    agent = RightsRecoveryAgent(as_of=as_of)
    result = agent.run(records)

    # Top KPI row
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

    # Bulk download bar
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
        label="Download All (claims_bundle.zip)",
        data=build_claims_zip_bytes(result),
        file_name="rights_recovery_bundle.zip",
        mime="application/zip",
        use_container_width=True,
    )

    st.divider()

    # Assessment Table
    st.subheader("Eligibility Assessment")
    record_map = {r.voucher_id: r for r in result.records}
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

    # Approval-Gated Claim Packets
    st.subheader("Approval-Gated Claim Packets")
    if not result.claim_packets:
        st.info("No eligible claims or alerts were generated for the current evaluation date.")
    else:
        for packet in result.claim_packets:
            title = (
                f"{packet.voucher_id} · {packet.provider} · "
                f"{packet.currency} {packet.estimated_recovery:,.2f}"
                if packet.estimated_recovery > 0
                else f"{packet.voucher_id} · {packet.provider} · Pre-Expiry Reminder"
            )
            with st.expander(title, expanded=False):
                st.caption(
                    f"Guardrail: `approval_required={packet.approval_required}` | "
                    f"`approved={packet.approved}` — Review all details before sending."
                )
                reviewed = st.checkbox(
                    "I have reviewed this draft and verified my personal details",
                    key=f"review_{packet.voucher_id}",
                )
                st.markdown(f"**Subject:** `{packet.subject}`")
                st.markdown(packet.body_markdown)
                st.download_button(
                    label=f"Download {packet.voucher_id}.md",
                    data=f"# {packet.subject}\n\n{packet.body_markdown}\n",
                    file_name=f"{packet.voucher_id}.md",
                    mime="text/markdown",
                    disabled=not reviewed,
                    help="Check the review confirmation box above to unlock download.",
                    key=f"dl_{packet.voucher_id}",
                )

    with st.expander("Agent Execution Trace (Audit Log)", expanded=False):
        st.json(result.trace)


if __name__ == "__main__":
    main()
