# rights-recovery-agent

Local-first **Personal Rights Recovery Agent** — automatically turns forgotten receipts, train/flight tickets, PDF invoices, and order confirmations into **recoverable money, approval-gated claim packets, and `.ics` deadline reminders**.

## What It Solves

Most people leave hundreds of euros/yuan on the table every year because claiming is tedious:
- **Flight Delays (EU261 / EC 261/2004)**: 3h+ delays or cancellations worth **€250 – €600**.
- **Rail Delays (SNCF Garantie G30 / EU Rail 2021/782)**: 30–180+ min delays eligible for **25% – 75%** ticket refunds.
- **E-Commerce Price Protection (保价)**: Items dropping in price within 7 / 15 / 30 days of purchase.
- **Warranty Deadlines (法定/品牌保修)**: Active defect claims and proactive reminders before statutory/brand warranties expire.

## Agent Pipeline

1. **Ingest, Batch-Scan & PDF Extract (`parser.py`, `pdf_adapter.py`)**:
   - Reads single `.json`, `.txt`, `.md`, or `.pdf` files, or **batch-scans an entire local folder** (recursively by default).
   - Optional `pypdf` adapter extracts plain text from PDF invoices and e-tickets locally without uploading private receipts anywhere.
2. **Rule Engine Evaluation (`rules.py`)**: Deterministically checks eligibility, computes recoverable amounts, and calculates statutory/policy claim deadlines.
3. **Approval-Gated Claim Packets (`claims.py`)**: Drafts formal claim emails / customer-service scripts with regulation citations and evidence checklists. Enforces `approval_required=True, approved=False` so no external claim is ever submitted without human review.
4. **Calendar Reminder Export (`calendar_export.py`)**: Generates RFC 5545 `.ics` files (importable into Apple Calendar / Google Calendar / Outlook) for every claim or warranty deadline.
5. **Local Web UI (`app.py`) & MCP Server (`mcp_server.py`)**:
   - Drag-and-drop Streamlit dashboard for non-technical users to upload vouchers, inspect recoverable totals, confirm human review, and download claim letters / `.ics` / `.zip` bundles.
   - FastMCP server exposing parsing, evaluation, directory scanning, full-pipeline recovery, and `.ics` generation.

## Quickstart (CLI)

```bash
git clone https://github.com/haokunli-student/rights-recovery-agent.git
cd rights-recovery-agent

# Core install (zero runtime dependencies) + pytest
pip install -e ".[dev]"

# Optional: enable PDF invoice/ticket extraction via pypdf
pip install -e ".[pdf]"

# Run unit tests
pytest -q

# Run the built-in offline demo (4 realistic scenarios: EU261, SNCF G30, Price Protection, Warranty)
python -m rights_agent.cli --offline-demo --as-of 2027-01-01 --out outputs/demo

# Batch-scan a local folder containing mixed .json / .txt / .md / .pdf vouchers
python -m rights_agent.cli --input ./examples --as-of 2027-01-01 --out outputs/folder_scan
```

## Local Web UI (Streamlit)

```bash
pip install -e ".[ui,pdf]"
streamlit run app.py
```

In the local browser dashboard you can:
- Run the **Offline Demo (4 Scenarios)** in one click, or drag-and-drop `.pdf` / `.txt` / `.md` / `.json` vouchers.
- View estimated recoverable totals grouped by currency and per-voucher eligibility breakdown.
- Review each approval-gated claim letter, tick the human-review confirmation box, and download individual `.md` claim letters, `reminders.ics`, or a full `rights_recovery_bundle.zip`.

## MCP Server Usage

```bash
pip install -e ".[all]"
python -m rights_agent.mcp_server
```

Exposed MCP tools:
- `tool_parse_voucher_text(text, voucher_id="")`
- `tool_evaluate_voucher(voucher_json, as_of_date="")`
- `tool_run_rights_recovery(vouchers_json="", offline_demo=True, as_of_date="")`
- `tool_scan_voucher_directory(directory, recursive=True, as_of_date="")`
- `tool_export_reminders_ics(vouchers_json="", offline_demo=True, as_of_date="")`

## Disclaimer

This toolkit provides structured rule checks and draft templates for personal convenience and educational use. It is **not** legal advice; always verify carrier/merchant terms and review every claim packet before sending.
