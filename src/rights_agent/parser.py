"""Voucher ingestion, batch directory scanning, JPG/PNG/scanned-PDF OCR, and China + International parser."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .models import VoucherRecord
from .ocr_adapter import IMAGE_EXTENSIONS, extract_text_from_image_file
from .pdf_adapter import extract_text_from_pdf

SUPPORTED_EXTENSIONS = {".json", ".txt", ".md", ".pdf", ".csv", ".tsv", ".xlsx", ".xml", ".html", ".htm", ".eml"} | IMAGE_EXTENSIONS


@dataclass
class DirectoryScanResult:
    directory: str
    records: List[VoucherRecord] = field(default_factory=list)
    files_scanned: List[str] = field(default_factory=list)
    skipped_files: List[Dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _extract_first(pattern: str, text: str, default: str = "") -> str:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(1).strip() if match else default


def _detect_currency(text: str) -> str:
    if any(k in text for k in ("增值税", "发票代码", "销售方名称", "价税合计")):
        return "CNY"
    if "zł" in text or "cena_jednostkowa" in text.lower() or re.search(r"\bPLN\b", text, re.I):
        return "PLN"
    if "£" in text or re.search(r"\bGBP\b", text, re.IGNORECASE):
        return "GBP"
    if "€" in text or re.search(r"\bEUR\b", text, re.IGNORECASE):
        return "EUR"
    if "¥" in text or "￥" in text or "元" in text or re.search(r"\b(CNY|RMB)\b", text, re.IGNORECASE):
        return "CNY"
    if "$" in text or re.search(r"\bUSD\b", text, re.IGNORECASE):
        return "USD"
    return "EUR"


def _parse_amount_str(a: str) -> float:
    a=a.strip().replace(" ","")
    if "," in a and "." in a:
        # German 1.234,56 or US 1,234.56
        if a.rfind(",")>a.rfind("."): a=a.replace(".","").replace(",",".")
        else: a=a.replace(",","")
    elif "," in a:
        a=a.replace(",",".")
    return float(a)

def _extract_paid_amount(text: str) -> float:
    """Extract paid amount without crossing newlines (prevents grabbing unrelated numbers like '10亿token')."""
    amount_str = _extract_first(r"(?:gesamtbetrag|bruttobetrag|rechnungsbetrag)[^\d]{0,20}(\d[\d.,]*\d|\d)", text, default="")
    if not amount_str:
        amount_str = _extract_first(r"(?<!sub)(?:价税合计|الإجمالي المستحق|الإجمالي|grand\s*total|total\s*due|amount\s*due|balance\s*due|实付款?|应付|合计|paid|total)[^\d\n]{0,16}\n?\s*[€£¥￥$]?\s*(\d[\d.,]*\d|\d)", text, default="")
    # Priority 2: other labeled amounts on the same line
    if not amount_str:
        amount_str = _extract_first(
            r"(?:price|amount|betrag|运费|票价|金额|餐费)[^\d\n]{0,12}(\d[\d.,]*\d|\d)",
            text,
            default="",
        )
    # Priority 3: currency symbol followed by digits
    if not amount_str:
        amount_str = _extract_first(r"[€£¥￥$]\s*(\d[\d.,]*\d|\d)", text, default="0")
    if not amount_str or amount_str=="0":
        amount_str = _extract_first(r"(\d[\d.,]*,\d{2})\s*(?:€|EUR)", text, default="")
    try:
        return _parse_amount_str(amount_str) if amount_str else 0.0
    except ValueError:
        return 0.0


def _extract_cn_shop_and_item(text: str) -> tuple[str, str]:
    """Best-effort extraction of shop/platform and item title from Taobao/JD/PDD mobile screenshots."""
    provider = _extract_first(r"(?:销售方名称|销售方|收款方|卖家|store|platform|merchant|平台|商家|店铺)[:：\s]+([^\n,;]+)", text, default="")
    if not provider:
        shop_match = re.search(
            r"((?:淘宝|天猫|京东|拼多多|苏宁|抖音|小红书)[^\n>]{1,22})",
            text,
        )
        if shop_match:
            provider = re.sub(r"^(淘宝|天猫|京东|拼多多|苏宁|抖音|小红书)\s+", r"\1", shop_match.group(1).strip().rstrip(">"))
        elif "淘宝" in text:
            provider = "淘宝"
        elif "天猫" in text:
            provider = "天猫"
        elif "京东" in text:
            provider = "京东"
        elif "拼多多" in text:
            provider = "拼多多"

    item_name = _extract_first(r"(?:项目名称|项目|item|product|商品)[:：\s]+([^\n,;]+)", text, default="")
    item_name = re.sub(r"^\*[^*]+\*", "", item_name).strip()
    if not item_name:
        candidates=[]
        for line in text.splitlines():
            clean = line.strip()
            if not clean or len(clean) < 3:
                continue
            if any(
                skip in clean
                for skip in (
                    "已发货",
                    "自动确认",
                    "确认收货",
                    "收货地址",
                    "收货人",
                    "商品总价",
                    "价格明细",
                    "发货时间",
                    "付款时间",
                    "创建时间",
                    "微信交易号",
                    "订单信息",
                    "服务保障",
                    "7天无理由",
                    "延长收货",
                    "查看物流",
                    "客服投诉",
                    "实付款",
                    "拍下即发", "直接登陆", "即买即用", "不需要收货",
                )
            ):
                continue
            if re.match(r"^[\d:.\s¥￥€$<>xX+-]+$", clean):
                continue
            if provider and re.sub(r"\s+","",clean.rstrip(">")) == re.sub(r"\s+","",provider):
                continue
            if len(clean) >= 4:
                score=len(clean)
                if re.search(r"[¥￥]\s*\d", clean): score+=30
                if re.search(r"[A-Za-z]{3,}", clean): score+=10
                if clean.startswith(("「","[")): score-=15
                candidates.append((score, re.sub(r"\s*[¥￥]\s*\d+(?:\.\d+)?\s*$","",clean)[:48]))
        if candidates:
            item_name=max(candidates)[1]

    return provider or "Online Store", item_name or "Purchased Item"


def parse_voucher_text(text: str, voucher_id: Optional[str] = None) -> VoucherRecord:
    """Parse an unstructured receipt, ticket, or mobile order screenshot text (ZH & EN)."""
    lowered = text.lower()
    currency = _detect_currency(text)
    event_date = _extract_first(r"(\d{4}-\d{2}-\d{2})", text, default="")
    if not event_date:
        m=re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", text)
        if m:
            event_date=f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        else:
            m=re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text)
            if m:
                a,b=int(m.group(1)),int(m.group(2))
                # >12 disambiguates; ambiguous: USD receipts are m/d/Y, others d/m/Y
                if a>12 or (b<=12 and currency!="USD"):
                    d,mo=a,b
                else:
                    mo,d=a,b
                event_date=f"{m.group(3)}-{mo:02d}-{d:02d}" if 1<=mo<=12 and 1<=d<=31 else "2026-12-28"
            else:
                event_date="2026-12-28"
    paid_amount = _extract_paid_amount(text)

    vid = voucher_id or _extract_first(
        r"(?:order|pnr|ref|booking|waybill|订单号?|订单编号|订单信息|运单号?)[:：\s#\n-]+([A-Z0-9-]{6,24})",
        text,
    )
    if not vid:
        vid = _extract_first(r"\b(\d{15,22})\b", text, default="VOUCHER-TXT-001")

    # China Express / Courier (avoid false-matching Taobao's "查看物流" / "物流签收")
    if any(k in lowered for k in ("顺丰", "京东物流", "中通", "圆通", "申通", "韵达", "快递", "运单")) or re.search(r"\bems\b", lowered):
        provider = _extract_first(r"(?:快递|承运商|公司|courier)[:：\s]+([^\n,;]+)", text, default="")
        if not provider:
            for name in ("顺丰速运", "顺丰", "京东物流", "中通", "圆通", "申通", "韵达", "EMS"):
                if name.lower() in lowered:
                    provider = name
                    break
            provider = provider or "顺丰速运"
        item_name = _extract_first(r"(?:物品|商品|item)[:：\s]+([^\n,;]+)", text, default="快递包裹")
        issue_type = "lost" if any(k in lowered for k in ("丢件", "遗失", "丢失")) else (
            "damaged" if any(k in lowered for k in ("破损", "损坏", "碎了")) else "delay"
        )
        overdue_h = float(_extract_first(r"(?:超时|延误)[^\d\n]{0,8}(\d+(?:\.\d+)?)", text, default="0") or 0)
        insured = float(_extract_first(r"(?:保价)[^\d\n]{0,8}(\d+(?:\.\d{1,2})?)", text, default="0") or 0)
        return VoucherRecord(
            voucher_id=vid,
            category="cn_express",
            provider=provider,
            item_name=item_name,
            currency="CNY",
            paid_amount=paid_amount,
            event_date=event_date,
            metadata={
                "waybill_no": vid,
                "issue_type": issue_type,
                "overdue_hours": overdue_h,
                "insured_value": insured,
                "shipping_fee": paid_amount,
            },
        )

    # China consumer scenarios (keyword recognition; specific phrases only).
    # Runs before generic subscription/flight/rail branches so e.g. 自动续费扣款
    # and 火车票退票费 land in their dedicated scenarios. No strong keyword ->
    # fall through to the generic branches instead of guessing.
    from .cn_scenarios import PARSER_HINTS as _CN_HINTS
    for _cat, (_kws, _trig_map) in _CN_HINTS.items():
        if any(k.lower() in lowered for k in _kws):
            _meta = {v: True for w, v in _trig_map.items() if w in text}
            _provider, _item = _extract_cn_shop_and_item(text)
            return VoucherRecord(
                voucher_id=vid, category=_cat, provider=_provider,
                item_name=_item, currency="CNY", paid_amount=paid_amount,
                event_date=event_date,
                metadata={**_meta, "recognized_by": "cn_keyword"},
            )

    # China Food Delivery
    if any(k in lowered for k in ("美团", "饿了么", "外卖", "准时宝", "慢必赔")):
        provider = "饿了么" if "饿了么" in lowered else "美团外卖"
        item_name = _extract_first(r"(?:商家|餐品|商品|item)[:：\s]+([^\n,;]+)", text, default="外卖订单")
        is_safety = any(k in lowered for k in ("异物", "变质", "发霉", "食安", "吃出"))
        delay_min = int(_extract_first(r"(?:超时|晚点|延误)[^\d\n]{0,8}(\d+)", text, default="0") or 0)
        return VoucherRecord(
            voucher_id=vid,
            category="cn_delivery",
            provider=provider,
            item_name=item_name,
            currency="CNY",
            paid_amount=paid_amount,
            event_date=event_date,
            metadata={
                "issue_type": "food_safety" if is_safety else "overtime",
                "delay_minutes": delay_min,
            },
        )

    # Commuter pass
    if any(k in lowered for k in ("navigo", "idfm", "commuter pass", "月票")):
        line = _extract_first(r"(?:line|ligne|线路)[:：\s]+([^\n,;]+)", text, default="RER B")
        months = int(_extract_first(r"(\d+)\s*(?:months?|个月)", text, default="4") or 4)
        return VoucherRecord(
            voucher_id=vid,
            category="commuter_pass",
            provider="Île-de-France Mobilités (Navigo)",
            item_name=f"Navigo Monthly Pass ({line})",
            currency=currency,
            paid_amount=paid_amount or 86.4,
            event_date=event_date,
            metadata={"line": line, "months_below_punctuality": months},
        )

    # Subscription Guard
    if any(k in lowered for k in ("subscription", "free trial", "auto-renew", "自动续费", "免费试用", "订阅", "免密扣款")):
        provider = _extract_first(r"(?:service|provider|platform|app|服务商|平台)[:：\s]+([^\n,;]+)", text, default="SaaS / 会员服务")
        item_name = _extract_first(r"(?:plan|item|subscription|套餐|会员)[:：\s]+([^\n,;]+)", text, default="连续包年会员")
        is_charged = any(k in lowered for k in ("charged", "renewed", "billed", "已扣费", "续费扣款", "误扣"))
        return VoucherRecord(
            voucher_id=vid,
            category="subscription",
            provider=provider,
            item_name=item_name,
            currency=currency,
            paid_amount=paid_amount,
            event_date=event_date,
            metadata={
                "subscription_mode": "charged" if is_charged else "trial",
                "unused_after_renewal": True,
            },
        )

    # Credit card non-warranty perks
    if any(k in lowered for k in ("baggage delay", "行李延误", "rental cdw", "租车碰撞", "purchase protection", "购物保障")):
        card_name = _extract_first(r"(?:card|issuer|发卡行|信用卡)[:：\s]+([^\n,;]+)", text, default="Credit Card Issuer")
        if any(k in lowered for k in ("baggage", "行李")):
            hours = float(_extract_first(r"(?:delay|delayed|延误)[^\d\n]{0,10}(\d+(?:\.\d+)?)", text, default="8") or 8)
            return VoucherRecord(
                voucher_id=vid,
                category="credit_card_perk",
                provider=card_name,
                item_name="Checked Baggage Delay Essentials",
                currency=currency,
                paid_amount=paid_amount,
                event_date=event_date,
                metadata={"perk_type": "baggage_delay", "card_name": card_name, "baggage_delay_hours": hours},
            )
        if any(k in lowered for k in ("cdw", "rental", "租车")):
            return VoucherRecord(
                voucher_id=vid,
                category="credit_card_perk",
                provider=card_name,
                item_name="Rental Car CDW Claim",
                currency=currency,
                paid_amount=paid_amount,
                event_date=event_date,
                metadata={"perk_type": "rental_cdw", "card_name": card_name, "declined_agency_cdw": True},
            )
        return VoucherRecord(
            voucher_id=vid,
            category="credit_card_perk",
            provider=card_name,
            item_name="90-Day Purchase Protection Item",
            currency=currency,
            paid_amount=paid_amount,
            event_date=event_date,
            metadata={"perk_type": "purchase_protection", "card_name": card_name},
        )

    # Flight
    if any(k in lowered for k in ("flight", "airline", "eu261", "uk261", "us dot", "航班", "登机", "国航", "东航", "南航")):
        provider = _extract_first(r"(?:airline|carrier|航司)[:：\s]+([^\n,;]+)", text, default="Unknown Airline")
        flight_no = _extract_first(r"\b([A-Z]{2}\s?\d{2,4})\b", text, default="FL000")
        delay_min = int(_extract_first(r"(?:delay|delayed|延误)[^\d\n]{0,10}(\d+)", text, default="0") or 0)
        distance_km = int(_extract_first(r"(?:distance|航距|距离)[^\d\n]{0,10}(\d+)", text, default="1600") or 1600)
        return VoucherRecord(
            voucher_id=vid,
            category="flight",
            provider=provider,
            item_name=f"Flight {flight_no}",
            currency=currency,
            paid_amount=paid_amount,
            event_date=event_date,
            metadata={
                "flight_number": flight_no,
                "delay_minutes": delay_min,
                "distance_km": distance_km,
                "cancelled": any(k in lowered for k in ("cancelled", "canceled", "取消", "航变")),
                "extraordinary_circumstances": any(k in lowered for k in ("weather", "strike", "天气", "空管")),
            },
        )

    # Rail
    if any(k in lowered for k in ("12306", "deutsche bahn", "高铁", "动车", "火车")) or re.search(r"\b(sncf|tgv|eurostar|train|rail|ter)\b", lowered):
        provider = _extract_first(r"(?:operator|carrier|铁路)[:：\s]+([^\n,;]+)", text, default="")
        if not provider:
            if any(k in lowered for k in ("12306", "高铁", "动车", "火车")):
                provider = "中国铁路 12306"
            elif "eurostar" in lowered:
                provider = "Eurostar"
            elif "deutsche bahn" in lowered or "ice " in lowered:
                provider = "Deutsche Bahn"
            else:
                provider = "SNCF"
        train_no = _extract_first(r"\b((?:TGV|ICE|TER|ES|G|D|C|Z|T|K)\s?\d{1,5})\b", text, default="TRAIN-1")
        delay_min = int(_extract_first(r"(?:delay|delayed|晚点|延误)[^\d\n]{0,10}(\d+)", text, default="0") or 0)
        return VoucherRecord(
            voucher_id=vid,
            category="rail",
            provider=provider,
            item_name=f"{'高铁/列车' if '12306' in provider else 'Rail Ticket'} {train_no}",
            currency="CNY" if "12306" in provider else currency,
            paid_amount=paid_amount,
            event_date=event_date,
            metadata={
                "train_number": train_no,
                "delay_minutes": delay_min,
                "cancelled": any(k in lowered for k in ("停运", "cancelled", "canceled")),
            },
        )

    # Credit card extended warranty
    if any(
        k in lowered
        for k in ("extended warranty", "credit card", "visa", "mastercard", "amex", "信用卡", "延保")
    ) and any(k in lowered for k in ("warranty", "extended", "延保", "保修", "质保")):
        card_name = _extract_first(
            r"(?:card|issuer|发卡行|信用卡)[:：\s]+([^\n,;]+)", text, default="Credit Card Issuer"
        )
        item_name = _extract_first(r"(?:item|product|商品)[:：\s]+([^\n,;]+)", text, default="Covered Device")
        base_months = int(_extract_first(r"(?:base|manufacturer|原厂)[^\d\n]{0,10}(\d+)", text, default="12") or 12)
        ext_months = int(
            _extract_first(r"(?:extension|extended|extend|\+|延保)[^\d\n]{0,10}(\d+)", text, default="12") or 12
        )
        cap_str = _extract_first(r"(?:cap|limit|max|上限)[^\d\n]{0,10}(\d+(?:\.\d{1,2})?)", text, default="")
        meta: Dict[str, Any] = {
            "card_name": card_name,
            "base_warranty_months": base_months,
            "card_extension_months": ext_months,
            "paid_with_card": True,
            "has_defect": any(k in lowered for k in ("defect", "broken", "fault", "故障", "失灵", "坏了")),
        }
        if cap_str:
            meta["max_claim_amount"] = float(cap_str)
        return VoucherRecord(
            voucher_id=vid,
            category="credit_card_warranty",
            provider=card_name,
            item_name=item_name,
            currency=currency,
            paid_amount=paid_amount,
            event_date=event_date,
            metadata=meta,
        )

    if any(k in lowered for k in ("warranty", "三包", "保修", "质保", "defect", "故障")):
        provider = _extract_first(r"(?:brand|merchant|store|商家|品牌|平台)[:：\s]+([^\n,;]+)", text, default="商家")
        item_name = _extract_first(r"(?:item|product|商品)[:：\s]+([^\n,;]+)", text, default="数码设备")
        months = int(_extract_first(r"(\d+)\s*(?:months?|个月)", text, default="12" if currency == "CNY" else "24") or 12)
        return VoucherRecord(
            voucher_id=vid,
            category="warranty",
            provider=provider,
            item_name=item_name,
            currency=currency,
            paid_amount=paid_amount,
            event_date=event_date,
            metadata={
                "warranty_months": months,
                "has_defect": any(k in lowered for k in ("defect", "broken", "fault", "故障", "失灵", "坏了")),
            },
        )

    # Default: e-commerce (price protection OR 7-day no-reason return)
    provider, item_name = _extract_cn_shop_and_item(text)
    curr_price_str = _extract_first(
        r"(?:current|now|现价|降价至)[^\d\n]{0,10}(\d+(?:\.\d{1,2})?)",
        text,
        default="",
    )
    window_days = int(_extract_first(r"(?:window|保价期?)[^\d\n]{0,6}(\d+)", text, default="7") or 7)
    has_7d_return = any(k in lowered for k in ("7天无理由", "七天无理由", "7日无理由", "无理由退货"))
    order_id = _extract_first(r"(?:订单信息|订单编号|订单号)[:：\s\n]*([A-Z0-9-]{8,24})", text) or _extract_first(
        r"\b(\d{15,22})\b", text
    )

    metadata: Dict[str, Any] = {
        "protection_window_days": window_days,
        "no_reason_return_7d": has_7d_return,
    }
    if order_id:
        metadata["order_id"] = order_id
    if curr_price_str:
        metadata["current_price"] = float(curr_price_str)

    return VoucherRecord(
        voucher_id=vid,
        category="ecommerce",
        provider=provider,
        item_name=item_name,
        currency=currency,
        paid_amount=paid_amount,
        event_date=event_date,
        metadata=metadata,
    )


# --- Multi-format ingestion (CSV/XLSX/XML/HTML/EML order exports) ---
def decode_text_bytes(data: bytes) -> str:
    """Decode order-export bytes: UTF-8 (BOM ok) with GB18030 fallback (CN Excel/CSV exports)."""
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", errors="replace")

_DATE_COLS = ("date","日期","时间","data","交易时间","下单时间","订单时间","付款时间","created")
_AMOUNT_COLS = ("amount","金额","实付","实付款","paid","total","合计","应付","cena","支出","交易金额","订单金额","price","价")
_DESC_COLS = ("description","描述","商品","produkt","item","摘要","商户","provider","店铺","商家","名称","title","备注","counterparty","对方")
_ID_COLS = ("订单号","order","nr_zamowienia","交易单号","订单编号","id","流水号","reference")

def _norm_date(raw: str) -> str:
    raw = (raw or "").strip()
    m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", raw)
    if m: return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", raw)
    if m: return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", raw)
    if m: return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return ""

def _cell_amount(raw: str) -> float | None:
    t = (raw or "").strip().replace("¥","").replace("￥","").replace("$","").replace("€","").replace("元","")
    neg = t.startswith("-") or t.startswith("(") or t.upper().endswith("DR")
    t = re.sub(r"[^\d.,-]", "", t).strip("-")
    if not t or not any(c.isdigit() for c in t): return None
    try: v = _parse_amount_str(t)
    except ValueError: return None
    return -abs(v) if neg else v

def records_from_table_rows(rows: list[list[str]], source_id: str) -> list[VoucherRecord]:
    """Turn CSV/XLSX order-export or bank-statement rows into vouchers (one per expense row)."""
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in rows if any(str(c).strip() for c in r)]
    if len(rows) < 2: raise ValueError("table has no data rows")
    header = [h.lower() for h in rows[0]]
    def find(cols):
        for i,h in enumerate(header):
            if any(c in h for c in cols): return i
        return None
    di, ai, si, ii = find(_DATE_COLS), find(_AMOUNT_COLS), find(_DESC_COLS), find(_ID_COLS)
    qi = find(("ilosc","ilość","quantity","qty","数量","件数"))
    ci = find(("currency","币种","waluta"))
    ti = find(("input_text","text","内容","ocr_text"))
    if ai is None and ti is not None:
        # Benchmark/export tables carrying one document text per row.
        records=[]
        for n,row in enumerate(rows[1:1001],1):
            txt = row[ti] if ti < len(row) else ""
            if not txt.strip(): continue
            rec = parse_voucher_text(txt, voucher_id=(row[ii] if ii is not None and ii < len(row) and row[ii] else f"{source_id}-{n}"))
            if ci is not None and ci < len(row) and re.fullmatch(r"[A-Za-z]{3}", row[ci].strip()):
                rec.currency = row[ci].strip().upper()
            rec.metadata = {**(rec.metadata or {}), "source": "table_text_row"}
            records.append(rec)
        if records: return records
    if ai is None:
        raise ValueError("no amount column found in table header: " + ",".join(rows[0]))
    records = []
    for n, row in enumerate(rows[1:1001], 1):
        def cell(i): return row[i] if i is not None and i < len(row) else ""
        amt = _cell_amount(cell(ai))
        if amt is None or amt == 0: continue
        if qi is not None:
            qty = _cell_amount(cell(qi))
            if qty and qty > 0 and any(k in header[ai] for k in ("jednostkowa","unit","单价","cena","price")):
                amt = round(amt * qty, 2)
        desc = cell(si) or " ".join(c for c in row if c)
        if re.search(r"opening balance|期初余额|账户余额", desc, re.I): continue
        if amt > 0 and any(k in " ".join(header) for k in ("balance","余额")):
            continue  # bank statement: positive rows are credits, not expenses
        if amt > 0 and di is not None and re.search(r"payroll|salary|工资|收入|credit|入账|退款到账", desc, re.I):
            continue  # bank-statement income rows are not recoverable expenses
        text = " ".join(c for c in row if c)
        rec = parse_voucher_text(text, voucher_id=cell(ii) or f"{source_id}-{n}")
        rec.paid_amount = abs(amt)
        d = _norm_date(cell(di)) or _norm_date(text)
        if d: rec.event_date = d
        if si is not None and desc:
            rec.item_name = desc[:80]
        if any(k in " ".join(header) for k in ("cena","produkt","zamowienia")):
            rec.currency = "PLN"
        if re.search(r"[\u4e00-\u9fff]", text) and rec.currency == "EUR":
            rec.currency = "CNY"
        rec.metadata = {**(rec.metadata or {}), "source": "table_row"}
        records.append(rec)
    if not records: raise ValueError("no expense rows parsed from table")
    return records

def records_from_csv_text(text: str, source_id: str) -> list[VoucherRecord]:
    import csv as _csv, io as _io
    sample = text[:4096]
    try: dialect = _csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except _csv.Error: dialect = _csv.excel
    rows = list(_csv.reader(_io.StringIO(text), dialect))
    return records_from_table_rows(rows, source_id)

def records_from_xlsx_bytes(data: bytes, source_id: str) -> list[VoucherRecord]:
    """Zero-dependency XLSX reader (zip + sheet XML); first sheet only, size-capped."""
    import io as _io, zipfile as _zip
    import xml.etree.ElementTree as _ET
    if len(data) > 20_000_000: raise ValueError("xlsx too large")
    zf = _zip.ZipFile(_io.BytesIO(data))
    names = zf.namelist()
    shared = []
    if "xl/sharedStrings.xml" in names:
        root = _ET.fromstring(zf.read("xl/sharedStrings.xml"))
        for si in root: shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
    sheet_name = next((n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)), None)
    if not sheet_name: raise ValueError("no worksheet in xlsx")
    root = _ET.fromstring(zf.read(sheet_name))
    rows = []
    for row_el in root.iter():
        if not row_el.tag.endswith("}row"): continue
        cells = {}
        for c in row_el:
            if not c.tag.endswith("}c"): continue
            ref = c.get("r",""); col = re.match(r"([A-Z]+)", ref)
            idx = 0
            if col:
                for ch in col.group(1): idx = idx*26 + (ord(ch)-64)
                idx -= 1
            v = next((e.text for e in c if e.tag.endswith("}v")), None)
            inline = "".join(t.text or "" for t in c.iter() if t.tag.endswith("}t"))
            val = inline or (shared[int(v)] if c.get("t")=="s" and v is not None and int(v) < len(shared) else (v or ""))
            cells[idx] = val
        if cells: rows.append([cells.get(i,"") for i in range(max(cells)+1)])
    return records_from_table_rows(rows, source_id)

def extract_text_from_html(html: str) -> str:
    from html.parser import HTMLParser
    class _P(HTMLParser):
        def __init__(self): super().__init__(); self.parts=[]; self.skip=0
        def handle_starttag(self, tag, attrs):
            if tag in ("script","style"): self.skip += 1
            if tag in ("br","p","div","tr","li"): self.parts.append("\n")
            if tag in ("td","th"): self.parts.append(" ")
        def handle_endtag(self, tag):
            if tag in ("script","style") and self.skip: self.skip -= 1
        def handle_data(self, d):
            if not self.skip and d.strip(): self.parts.append(d.strip())
    p = _P(); p.feed(html or "")
    return re.sub(r"\n{3,}", "\n\n", " ".join(p.parts)).replace(" \n", "\n")

def extract_text_from_xml(xml: str) -> str:
    import xml.etree.ElementTree as _ET
    try:
        root = _ET.fromstring(xml)
        parts = []
        for el in root.iter():
            if el.text and el.text.strip():
                parts.append(f"{el.tag.split('}')[-1]}: {el.text.strip()}")
        return "\n".join(parts)
    except _ET.ParseError:
        return re.sub(r"<[^>]+>", " ", xml or "")

def extract_text_from_eml(data: bytes) -> str:
    import email as _email
    from email import policy as _policy
    msg = _email.message_from_bytes(data, policy=_policy.default)
    subject = str(msg.get("Subject",""))
    body = ""
    part = msg.get_body(preferencelist=("plain","html")) if hasattr(msg,"get_body") else None
    if part is not None:
        content = part.get_content()
        body = extract_text_from_html(content) if part.get_content_subtype()=="html" else content
    return (subject + "\n" + body).strip()


def records_from_dicts(raw_items: List[Dict[str, Any]]) -> List[VoucherRecord]:
    if not isinstance(raw_items, list):
        raise ValueError("vouchers must be a list of objects")
    records: List[VoucherRecord] = []
    required = ("voucher_id", "category", "provider", "item_name", "paid_amount", "event_date")
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            raise ValueError(f"vouchers[{idx}] must be an object")
        missing = [k for k in required if k not in item]
        if missing:
            raise ValueError(f"vouchers[{idx}] missing field(s): {', '.join(missing)}")
        if isinstance(item["paid_amount"], bool):
            raise ValueError(f"vouchers[{idx}].paid_amount must be a number")
        try:
            paid = float(item["paid_amount"])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"vouchers[{idx}].paid_amount must be a number") from exc
        import math as _math
        if not _math.isfinite(paid):
            raise ValueError(f"vouchers[{idx}].paid_amount must be finite")
        for _f in ("voucher_id", "category", "provider", "item_name", "event_date"):
            if item[_f] is None or str(item[_f]).strip() == "":
                raise ValueError(f"vouchers[{idx}].{_f} must be a non-empty string")
        metadata = item.get("metadata", {})
        if not isinstance(metadata, dict):
            raise ValueError(f"vouchers[{idx}].metadata must be an object")
        records.append(VoucherRecord(
            voucher_id=str(item["voucher_id"]), category=str(item["category"]).lower(),
            provider=str(item["provider"]), item_name=str(item["item_name"]),
            currency=str(item.get("currency", "CNY")).upper(), paid_amount=paid,
            event_date=str(item["event_date"]), metadata=dict(metadata)))
    return records

def _load_single_file(
    file_path: Path,
    pdf_extractor: Optional[Callable[[Path], str]] = None,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
) -> List[VoucherRecord]:
    suffix = file_path.suffix.lower()
    if suffix == ".json":
        content = file_path.read_text(encoding="utf-8")
        payload = json.loads(content)
        if isinstance(payload, dict) and "vouchers" in payload:
            payload = payload["vouchers"]
        if isinstance(payload, dict) and "fields" in payload:
            f=payload.get("fields",{})
            def ft(k):
                v=f.get(k,{}); return str(v.get("text","")) if isinstance(v,dict) else str(v)
            totals=payload.get("totals",{}) if isinstance(payload.get("totals"),dict) else {}
            gross=totals.get("gross") or _parse_amount_str(ft("gross_total").replace("€","").strip() or "0")
            date=ft("invoice_date")
            m=re.match(r"(\d{2})\.(\d{2})\.(\d{4})",date)
            if m: date=f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
            return [VoucherRecord(voucher_id=ft("invoice_number") or file_path.stem.upper(),category="invoice",provider=ft("supplier_name") or "Supplier",item_name=ft("document_type") or "Rechnung",currency=str(payload.get("currency","EUR")).upper(),paid_amount=float(gross),event_date=date or "2026-12-28",metadata={"source":"label_json"})]
        if not isinstance(payload, list):
            # graceful: treat arbitrary JSON as text
            return [parse_voucher_text(content, voucher_id=file_path.stem.upper())]
        return records_from_dicts(payload)

    if suffix == ".pdf":
        if pdf_extractor is not None:
            extracted_text = pdf_extractor(file_path)
        elif ocr_fn is not None:
            extracted_text = extract_text_from_pdf(file_path, ocr_fn=ocr_fn)
        else:
            extracted_text = extract_text_from_pdf(file_path)
        if not extracted_text.strip():
            raise ValueError(f"No extractable text found in PDF: {file_path}")
        return [parse_voucher_text(extracted_text, voucher_id=file_path.stem.upper())]

    if suffix in IMAGE_EXTENSIONS:
        extracted_text = extract_text_from_image_file(file_path, ocr_fn=ocr_fn)
        if not extracted_text.strip():
            raise ValueError(f"No text recognized in image: {file_path}")
        return [parse_voucher_text(extracted_text, voucher_id=file_path.stem.upper())]

    if suffix in (".csv", ".tsv"):
        return records_from_csv_text(decode_text_bytes(file_path.read_bytes()), file_path.stem.upper())
    if suffix == ".xlsx":
        return records_from_xlsx_bytes(file_path.read_bytes(), file_path.stem.upper())
    if suffix in (".html", ".htm"):
        return [parse_voucher_text(extract_text_from_html(decode_text_bytes(file_path.read_bytes())), voucher_id=file_path.stem.upper())]
    if suffix == ".xml":
        return [parse_voucher_text(extract_text_from_xml(decode_text_bytes(file_path.read_bytes())), voucher_id=file_path.stem.upper())]
    if suffix == ".eml":
        return [parse_voucher_text(extract_text_from_eml(file_path.read_bytes()), voucher_id=file_path.stem.upper())]
    content = decode_text_bytes(file_path.read_bytes())
    return [parse_voucher_text(content, voucher_id=file_path.stem.upper())]


def scan_voucher_directory(
    directory: str | Path,
    *,
    recursive: bool = True,
    pdf_extractor: Optional[Callable[[Path], str]] = None,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
    skip_errors: bool = True,
) -> DirectoryScanResult:
    """Batch-scan a local folder for .json, .txt, .md, .pdf, and image (.jpg/.png/.webp) vouchers."""
    root = Path(directory)
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")

    iterator = root.rglob("*") if recursive else root.glob("*")
    candidates = sorted(
        p for p in iterator if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )

    scan_result = DirectoryScanResult(directory=str(root))
    for file_path in candidates:
        try:
            loaded = _load_single_file(file_path, pdf_extractor=pdf_extractor, ocr_fn=ocr_fn)
            scan_result.records.extend(loaded)
            scan_result.files_scanned.append(str(file_path))
        except Exception as exc:
            if not skip_errors:
                raise
            scan_result.skipped_files.append({"file": str(file_path), "reason": str(exc)})

    return scan_result


def load_vouchers_from_directory(
    directory: str | Path,
    *,
    recursive: bool = True,
    pdf_extractor: Optional[Callable[[Path], str]] = None,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
    skip_errors: bool = True,
) -> List[VoucherRecord]:
    return scan_voucher_directory(
        directory,
        recursive=recursive,
        pdf_extractor=pdf_extractor,
        ocr_fn=ocr_fn,
        skip_errors=skip_errors,
    ).records


def load_vouchers_from_path(
    path: str | Path,
    *,
    recursive: bool = True,
    pdf_extractor: Optional[Callable[[Path], str]] = None,
    ocr_fn: Optional[Callable[[bytes], str]] = None,
    skip_errors: bool = False,
) -> List[VoucherRecord]:
    target = Path(path)
    if target.is_dir():
        return load_vouchers_from_directory(
            target,
            recursive=recursive,
            pdf_extractor=pdf_extractor,
            ocr_fn=ocr_fn,
            skip_errors=skip_errors,
        )
    return _load_single_file(target, pdf_extractor=pdf_extractor, ocr_fn=ocr_fn)


def load_cn_demo_vouchers() -> List[VoucherRecord]:
    """Return 6 realistic Mainland China daily consumer-rights demo scenarios."""
    return [
        VoucherRecord(
            voucher_id="CN-JD-PP-01",
            category="ecommerce",
            provider="京东自营 (JD.com)",
            item_name="索尼 WH-1000XM5 降噪耳机",
            currency="CNY",
            paid_amount=1999.0,
            event_date="2026-12-28",
            metadata={
                "order_id": "JD-20261228-9941",
                "current_price": 1699.0,
                "protection_window_days": 30,
            },
        ),
        VoucherRecord(
            voucher_id="CN-CAAC-02",
            category="flight",
            provider="中国东方航空 (MU)",
            item_name="上海虹桥 -> 北京首都 (MU5105)",
            currency="CNY",
            paid_amount=1180.0,
            event_date="2026-12-25",
            metadata={
                "flight_number": "MU5105",
                "booking_ref": "781-2394810293",
                "delay_minutes": 305,
                "extraordinary_circumstances": False,
            },
        ),
        VoucherRecord(
            voucher_id="CN-12306-03",
            category="rail",
            provider="中国铁路 12306",
            item_name="北京南 -> 上海虹桥 (G105 停运退票)",
            currency="CNY",
            paid_amount=553.0,
            event_date="2026-12-29",
            metadata={
                "train_number": "G105",
                "order_id": "E882910442",
                "cancelled": True,
                "refund_fee_charged": 110.6,
            },
        ),
        VoucherRecord(
            voucher_id="CN-SF-04",
            category="cn_express",
            provider="顺丰速运",
            item_name="顺丰特快（数码配件超时送达）",
            currency="CNY",
            paid_amount=23.0,
            event_date="2026-12-27",
            metadata={
                "waybill_no": "SF1682930481920",
                "issue_type": "delay",
                "overdue_hours": 18.0,
                "shipping_fee": 23.0,
            },
        ),
        VoucherRecord(
            voucher_id="CN-SANBAO-05",
            category="warranty",
            provider="天猫官方旗舰店",
            item_name="机械键盘（购机第 10 天按键失灵）",
            currency="CNY",
            paid_amount=699.0,
            event_date="2026-12-22",
            metadata={
                "order_id": "TM-20261222-7721",
                "warranty_months": 12,
                "has_defect": True,
            },
        ),
        VoucherRecord(
            voucher_id="CN-SUB-06",
            category="subscription",
            provider="WPS 超级会员（微信免密续费）",
            item_name="连续包年超级会员（误扣未使用）",
            currency="CNY",
            paid_amount=198.0,
            event_date="2026-12-29",
            metadata={
                "order_id": "WX-SUB-99201",
                "subscription_mode": "charged",
                "unused_after_renewal": True,
                "refund_window_days": 14,
            },
        ),
    ]


def load_demo_vouchers() -> List[VoucherRecord]:
    """Return 4 core deterministic demo vouchers (EU261, SNCF G30, Price Protection, Warranty)."""
    return [
        VoucherRecord(
            voucher_id="FLT-EU261-01",
            category="flight",
            provider="Air France",
            item_name="CDG -> ATH (AF1532)",
            currency="EUR",
            paid_amount=245.0,
            event_date="2026-12-20",
            metadata={
                "flight_number": "AF1532",
                "booking_ref": "XJ92KL",
                "delay_minutes": 215,
                "distance_km": 2100,
                "extraordinary_circumstances": False,
            },
        ),
        VoucherRecord(
            voucher_id="RAIL-SNCF-02",
            category="rail",
            provider="SNCF Voyageurs",
            item_name="Paris Gare de Lyon -> Lyon Part-Dieu (TGV 6611)",
            currency="EUR",
            paid_amount=88.0,
            event_date="2026-12-26",
            metadata={
                "train_number": "TGV 6611",
                "booking_ref": "SN8841",
                "delay_minutes": 75,
            },
        ),
        VoucherRecord(
            voucher_id="SHOP-PP-03",
            category="ecommerce",
            provider="JD.com",
            item_name="Sony WH-1000XM5 Wireless Headphones",
            currency="CNY",
            paid_amount=1999.0,
            event_date="2026-12-28",
            metadata={
                "order_id": "JD-20261228-9941",
                "current_price": 1699.0,
                "protection_window_days": 7,
            },
        ),
        VoucherRecord(
            voucher_id="WARR-EU-04",
            category="warranty",
            provider="Fnac / Lenovo",
            item_name="ThinkPad X1 Carbon (24-Month EU Legal Warranty)",
            currency="EUR",
            paid_amount=1499.0,
            event_date="2025-01-20",
            metadata={
                "serial_number": "PF4X-DEMO-991",
                "warranty_months": 24,
                "has_defect": False,
                "reminder_window_days": 45,
            },
        ),
    ]


def load_extended_demo_vouchers() -> List[VoucherRecord]:
    """Return 8 comprehensive international demo vouchers covering global rule families."""
    return load_demo_vouchers() + [
        VoucherRecord(
            voucher_id="CC-EXT-05",
            category="credit_card_warranty",
            provider="Visa Premier",
            item_name="MacBook Pro 14 (Card Extended Warranty)",
            currency="EUR",
            paid_amount=1800.0,
            event_date="2025-06-01",
            metadata={
                "card_name": "Visa Premier",
                "base_warranty_months": 12,
                "card_extension_months": 12,
                "max_claim_amount": 1000.0,
                "paid_with_card": True,
                "has_defect": True,
            },
        ),
        VoucherRecord(
            voucher_id="SUB-TRIAL-06",
            category="subscription",
            provider="Notion AI",
            item_name="Notion Plus + AI Annual Trial",
            currency="USD",
            paid_amount=120.0,
            event_date="2027-01-05",
            metadata={"subscription_mode": "trial", "reminder_window_days": 7},
        ),
        VoucherRecord(
            voucher_id="NAVIGO-07",
            category="commuter_pass",
            provider="Île-de-France Mobilités (Navigo)",
            item_name="Navigo Annuel — RER A / Ligne L",
            currency="EUR",
            paid_amount=86.4,
            event_date="2026-12-20",
            metadata={
                "line": "RER A (Cergy branch)",
                "months_below_punctuality": 4,
                "campaign_deadline": "2027-02-15",
            },
        ),
        VoucherRecord(
            voucher_id="CC-BAG-08",
            category="credit_card_perk",
            provider="Amex Platinum",
            item_name="Checked Baggage Delay Essentials",
            currency="EUR",
            paid_amount=220.0,
            event_date="2026-12-22",
            metadata={
                "perk_type": "baggage_delay",
                "card_name": "Amex Platinum",
                "baggage_delay_hours": 10,
                "essentials_spent": 220.0,
                "max_claim_amount": 400.0,
            },
        ),
    ]
