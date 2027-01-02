# 个人隐形权益追回助手 · Rights Recovery Agent (`v0.9.0`)

[![Build Windows EXE](https://github.com/haokunli-student/rights-recovery-agent/actions/workflows/build-exe.yml/badge.svg)](https://github.com/haokunli-student/rights-recovery-agent/actions/workflows/build-exe.yml)
[![Release v0.9.0](https://img.shields.io/badge/Release-v0.9.0%20Windows%20EXE-2563eb.svg)](https://github.com/haokunli-student/rights-recovery-agent/releases/tag/v0.9.0)
[![Tests](https://img.shields.io/badge/tests-70%20automated-brightgreen.svg)](tests/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**中文** | [English](#english)

> **English Summary:** A **100% local-first consumer rights recovery agent** (65 Mainland China statutory scenarios + one-click EU/UK/US international mode: EU261, UK261, US DOT, SNCF G30, Navigo, credit-card warranties). Parses e-invoices, order screenshots (RapidOCR + optional PII-redacted local Ollama), and WeChat/Alipay CSV bills into recoverable-amount estimates, statute-backed approval-gated claim letters, merged PDF evidence binders, `.ics` reminders, and 14-day regulatory escalation drafts (12315/12305/12326/MTV/ECC) — with **70 automated tests** and a **standalone Windows `.exe` release ([Download `v0.9.0` →](https://github.com/haokunli-student/rights-recovery-agent/releases/download/v0.9.0/RightsRecovery-Windows.zip))**.

> **⬇️ Windows 免安装双击版下载（`v0.9.0`，无需 Python 环境）：**
> - **直接下载安装包**：[`RightsRecovery-Windows.zip`（v0.9.0，含 `.exe` 主程序）](https://github.com/haokunli-student/rights-recovery-agent/releases/download/v0.9.0/RightsRecovery-Windows.zip)
> - **发布说明与校验信息**：[GitHub Release `v0.9.0`](https://github.com/haokunli-student/rights-recovery-agent/releases/tag/v0.9.0)（解压后双击运行 `.exe` 即可自动打开本地工作台 `http://127.0.0.1:8765`）

**100% 本地离线优先、默认适配中国境内（可一键切换国外/国际）**的个人消费维权 Agent —— 自动把平时忘掉的电子发票、淘宝/京东截图、微信/支付宝 CSV 账单、12306 车票、机票与顺丰快递单，转化为**可追回金额、附真实法律条文的人工审批制索赔函、原件物理合订 PDF/HTML 证据本、`.ics` 日历提醒与 14 天超期监管升级投诉函**。

## ✨ v0.9 核心能力

- **65 个中国消费维权场景 + 国际模式一键切换**：覆盖预付卡/健身房闭店、租房押金拒退、直播虚假宣传三倍赔偿、微信/支付宝自动续费误扣、培训/医美未消课时退费、航班/高铁延误与快递超时；右上角可一键切换 **EU261 / UK261 / US DOT / SNCF G30 / 巴黎 Navigo / 信用卡延保**。
- **微信支付 & 支付宝 CSV 账单扫描器** (`bills_cn.py`)：自动识别 `utf-8-sig` / `GB18030`，过滤红包、转账与已退款记录，精准揪出自动续费等隐形可退款项。
- **本地 RapidOCR + 可选脱敏 Ollama 兜底** (`ocr_adapter.py` / `llm_fallback.py`)：支持 JPG/PNG/WEBP 订单截图与扫描版 PDF 本地识别；低置信度时可开启**先本机脱敏、再调用本机 Ollama** 补全字段。
- **65 场景速查填表 & 台账行内重算**：前端通过 `GET /api/scenarios` 实时检索 65 个场景并生成索赔材料，台账每行支持「修改金额/日期/场景并重算」（`POST /api/evaluate-records`），并配有实时筛选框与一键复制正文按钮。
- **原件物理合订 PDF 证据本 & 人工审批护栏** (`image_binder.py`)：导出 PDF 或 ZIP 时通过 `merge_claim_with_media()` 自动把原始 PDF 发票与 JPG/PNG 截图合订在索赔函之后；所有导出与复制均须人工勾选核对确认。
- **本地 SQLite 追踪库、拒赔反击剧本与可逆隐私脱敏**：超 14 天未解决或被拒赔自动起草 **12315 / 12305 / 12326 / MTV / ECC** 升级投诉函；内置套路拒赔反击剧本与纯内存可逆身份证/手机号/银行卡/IBAN 脱敏器。

## 🇨🇳 中国境内默认规则（+ 🌍 国外/国际）

| 场景 | 🇨🇳 中国境内（默认，含真实中国法条） | 🌍 国外 / 国际（右上角一键切换） |
|---|---|---|
| **航空** | 国内航司延误补偿与非自愿免手续费退票（《公共航空运输旅客服务管理规定》第25条、《航班正常管理规定》第29条，升级 **12326**） | **EU261** (€250–€600)、**UK261** (£220–£520)、**US DOT** 自动现金退款 |
| **铁路与通勤** | **12306** 列车停运/晚点免手续费退票（国铁客规第50、51条） | **SNCF Garantie G30**、**Eurostar**、**Deutsche Bahn**、**巴黎 Navigo** |
| **电商、预付与三包** | 京东/淘宝/拼多多保价退差、国家三包、预付卡/健身房/培训/医美退费、租房押金、直播三倍赔偿（**65 场景**） | 电商保价 + 欧盟 24 个月法定质保与到期前体检提醒 |
| **快递与外卖** | **顺丰/京东/三通一达/EMS** 超时与丢件破损（《快递暂行条例》第27条，升级 **12305**）；**美团/饿了么** 食安十倍赔偿 | — |
| **订阅与信用卡** | 微信/支付宝/App Store 自动续费误扣退款（《消法实施条例》第10条、《网络交易监督管理办法》第18条，升级 **12315**）、信用卡延保 | 免费试用退订提醒、信用卡自带延保、行李延误险、90 天购物保障、租车 CDW |

## 🚀 快速启动

### 方式零：Windows 一键免安装版（推荐非开发者 / 快速体验）

从 [GitHub Releases `v0.9.0`](https://github.com/haokunli-student/rights-recovery-agent/releases/tag/v0.9.0) 直接下载 [`RightsRecovery-Windows.zip`](https://github.com/haokunli-student/rights-recovery-agent/releases/download/v0.9.0/RightsRecovery-Windows.zip)，解压后双击 `.exe` 即可在浏览器中启动完整本地工作台（无需安装 Python）。

### 方式一：本地精致 HTML 工作台（源码运行）

```bash
git pull origin main
pip install -e ".[dev,pdf,pdf-cjk]"

# 启动本地工作台并自动打开浏览器（默认 http://127.0.0.1:8765）
python -m rights_agent.web_server --open
```

### 方式二：命令行 CLI & 单元测试

```bash
# 运行全部 70 项单元测试（含 Web API、CSV 账单、OCR、媒体合订与追踪器端到端测试）
pytest -q

# 运行默认中国境内 Demo（含真实法条、HTML/PDF 证据本）
python -m rights_agent.cli --offline-demo --as-of 2027-01-01 --export-pdf-binders --out outputs/cn_demo
```

### 方式三：Streamlit 控制台 / MCP Server

```bash
pip install -e ".[all]"
streamlit run app.py
# 或启动 MCP Server：
python -m rights_agent.mcp_server
```

## 📄 开源协议

本项目基于 [MIT License](LICENSE) 免费开源。本工具仅提供结构化规则核验与真实法条索引参考，不构成正式法律意见；所有维权函件与证据材料均须人工核对确认后再导出或提交。

---

<a id="english"></a>

# Rights Recovery Agent (`v0.9.0`)

A **100% local-first consumer rights recovery agent** (Mainland China rules by default, with one-click switching to EU/UK/US international rules). It turns forgotten e-invoices, Taobao/JD screenshots, WeChat Pay/Alipay CSV bills, rail/flight confirmations, and courier receipts into **estimated recoverable amounts, statute-backed approval-gated claim letters, PDF/HTML evidence binders with merged originals, `.ics` calendar reminders, and 14-day regulatory escalation drafts**.

## ✨ What's New in v0.9

- **65 Mainland China Consumer Scenarios + International Switch**: Covers prepaid gym/merchant closures, withheld rental deposits, livestream false-advertising treble damages, unauthorized auto-renewals, training/beauty refunds, flight/rail delays, and courier SLA breaches — plus **EU261 / UK261 / US DOT / SNCF G30 / Navigo / Credit Card Extended Warranty**.
- **WeChat Pay & Alipay CSV Bill Scanner** (`bills_cn.py`): Auto-detects `utf-8-sig` / `GB18030` exports, skips transfers/red packets/refunded rows, and flags actionable charges such as forgotten auto-renewals.
- **Local RapidOCR + Optional Privacy-Preserving Ollama Fallback** (`ocr_adapter.py` / `llm_fallback.py`): Parses JPG/PNG/WEBP screenshots and scanned PDFs fully offline. Optionally redacts PII locally before invoking a local Ollama model on low-confidence parses.
- **65-Scenario Quick Entry & Inline Ledger Recalculation**: Searchable form backed by `GET /api/scenarios`, per-row inline edit & recalculate (`POST /api/evaluate-records`), live ledger filtering, and one-click copy-to-clipboard.
- **Merged PDF Evidence Binders & Human-Approval Guardrail** (`image_binder.py`): Automatically binds original PDF invoices and JPG/PNG screenshots behind generated claim PDFs (`merge_claim_with_media`) in both single-binder and ZIP exports. Every copy/export stays locked behind manual review confirmation.
- **SQLite Claim Tracker, Refusal Counter-Attack & Reversible PII Redactor**: Auto-drafts **12315 / 12305 / 12326 / MTV / ECC** escalations after 14 overdue days or rejections, counters canned excuses with statutory citations, and masks/restores IDs, phone numbers, bank cards, and IBANs strictly in memory.

## 🚀 Quickstart

### Option 0: Windows Standalone `.exe` (No Python Required)

Download [`RightsRecovery-Windows.zip` (`v0.9.0`)](https://github.com/haokunli-student/rights-recovery-agent/releases/download/v0.9.0/RightsRecovery-Windows.zip) from the [v0.9.0 Release page](https://github.com/haokunli-student/rights-recovery-agent/releases/tag/v0.9.0), unzip, and double-click the `.exe` to launch the local workbench at `http://127.0.0.1:8765`.

### Option 1: From Source

```bash
git pull origin main
pip install -e ".[dev,pdf,pdf-cjk]"

# Launch the local HTML workbench (default http://127.0.0.1:8765)
python -m rights_agent.web_server --open

# Run all 70 automated tests
pytest -q

# CLI offline demo with PDF evidence binders
python -m rights_agent.cli --offline-demo --as-of 2027-01-01 --export-pdf-binders --out outputs/cn_demo
```

## License

MIT License. This tool provides structured rule checks and statutory citation references only; it does not constitute formal legal advice. All claim packets require manual human review prior to export or submission.
