# rights-recovery-agent (v0.5.0)

Local-first **Personal Rights Recovery Agent** — turns forgotten receipts, flight/rail tickets, PDF invoices, subscriptions, and credit card statements into **recoverable money, bilingual (ZH/EN) approval-gated claim packets, standalone PDF evidence binders, `.ics` deadline reminders, and regulatory escalations**.

## Supported Rights & Rule Engines

| Domain | Rules Implemented |
|---|---|
| **Flights** | **EU261** (€250–€600), **UK261** (£220–£520), **US DOT** automatic cash refund (3h domestic / 6h intl), **CAAC** China domestic delay compensation |
| **Rail & Commuter** | **SNCF Garantie G30** (25%–75%), **Eurostar**, **Deutsche Bahn (DB)**, **EU 2021/782**, **Navigo / IDFM** commuter pass punctuality refund |
| **Shopping & Subscriptions** | **E-Commerce Price Protection (保价)**, **Subscription Guard** (free-trial cancel alert + accidental renewal refund) |
| **Warranties & Card Perks** | **Statutory / Brand Warranty**, **Credit Card Extended Warranty** (with payout cap), **Baggage Delay Insurance**, **90-Day Purchase Protection**, **Rental Car CDW** |

## End-to-End Capabilities

1. **Multi-Channel Ingestion (`parser.py`, `pdf_adapter.py`, `adapters.py`)**:
   - Single-file & recursive **local folder batch scanning** (`.json`, `.txt`, `.md`, `.pdf`).
   - Optional `pypdf` local PDF extractor + pluggable **`MultimodalVoucherAdapter`** (OCR/Vision hook) + read-only **`ImapVoucherScanner`** + **`LiveVerificationService`** (delay & price enrichment hook).
2. **Bilingual Approval-Gated Claim Packets & PDF Evidence Binders (`claims.py`, `evidence_pdf.py`)**:
   - Auto-selects Chinese (`zh`) or English (`en`) templates based on currency/platform (or override via `--lang`).
   - Zero-dependency pure-Python PDF 1.4 generator (`build_evidence_binder_pdf`) compiles claim letters, evidence checklists, and metadata into downloadable `*_binder.pdf` files.
3. **SQLite Claim Tracker & 14-Day Overdue Escalation (`tracker.py`)**:
   - Tracks `draft → sent → follow_up → escalated / resolved / rejected` locally.
   - Automatically drafts formal escalation complaints (**MTV France**, **EU ECC-Net**, **US DOT**, **12315 China**) for rejected or 14-day overdue claims.
4. **Local Streamlit Dashboard (`app.py`) & FastMCP Server (`mcp_server.py`)**:
   - Drag-and-drop upload, local folder scanning, language selector, online claim editor, one-click `.ics` / `.pdf` / `.zip` export, and lifecycle tracker tab.

## Quickstart

```bash
git pull origin main
pip install -e ".[dev]"

# Run all 13 pytest suites
pytest -q

# Run the 8-scenario Extended Demo with PDF evidence binders and local SQLite tracking
python -m rights_agent.cli --extended-demo --as-of 2027-01-01 --export-pdf-binders --track-db outputs/claims_tracker.db --out outputs/extended_demo

# Launch the upgraded local Streamlit Web UI
pip install -e ".[ui,pdf]"
streamlit run app.py

# Launch the MCP Server
pip install -e ".[all]"
python -m rights_agent.mcp_server
```
