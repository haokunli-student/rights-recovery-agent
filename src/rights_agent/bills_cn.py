"""Dedicated Mainland China WeChat Pay & Alipay CSV bill scanner for hidden consumer rights."""

from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from .models import VoucherRecord

_SKIP_COUNTERPARTY_OR_TYPE = (
    "微信红包",
    "群收款",
    "转账",
    "扫二维码付款-个人",
    "零钱提现",
    "零钱充值",
    "理财通",
    "余额宝",
    "亲属卡",
    "信用卡还款",
    "花呗还款",
    "白条还款",
)

_SKIP_STATUS_HINTS = (
    "已全额退款",
    "退款成功",
    "交易关闭",
    "已退款",
)

_FLIGHT_HINTS = (
    "国航",
    "中国国际航空",
    "东航",
    "东方航空",
    "南航",
    "南方航空",
    "海航",
    "海南航空",
    "厦航",
    "川航",
    "深航",
    "吉祥航空",
    "春秋航空",
    "机票",
    "航旅",
)

_RAIL_HINTS = ("12306", "中国铁路", "铁路电子客票", "高铁")

_EXPRESS_HINTS = ("顺丰", "京东物流", "中通", "圆通", "申通", "韵达", "ems", "菜鸟裹裹", "邮政速递")

_DELIVERY_HINTS = ("美团外卖", "饿了么", "美团配送")

_SUBSCRIPTION_HINTS = (
    "自动续费",
    "连续包月",
    "连续包年",
    "连续包季",
    "app store",
    "apple services",
    "icloud",
    "wps",
    "百度网盘",
    "夸克网盘",
    "腾讯视频",
    "爱奇艺",
    "优酷",
    "bilibili",
    "哔哩哔哩",
    "qq音乐",
    "网易云音乐",
    "喜马拉雅",
    "知乎盐选",
    "notion",
    "chatgpt",
    "openai",
)

_ECOMMERCE_HINTS = ("京东", "淘宝", "天猫", "拼多多", "苏宁", "唯品会", "抖音电商", "得物", "小米有品", "网易严选")


@dataclass
class BillAuditSummary:
    source: str  # "wechat" | "alipay" | "unknown"
    as_of_date: str
    lookback_days: int
    total_rows: int = 0
    skipped_non_expense: int = 0
    skipped_outside_window: int = 0
    skipped_unmatched: int = 0
    records: List[VoucherRecord] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def decode_cn_csv_bytes(raw: bytes) -> str:
    """Decode WeChat Pay (UTF-8-sig) or Alipay (GB18030/GBK) exported CSV bytes."""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def detect_cn_bill_source(text: str) -> str:
    """Identify whether CSV text is a WeChat Pay or Alipay exported bill."""
    head = "\n".join(text.splitlines()[:35])
    if "微信支付账单明细" in head or ("交易类型" in head and "当前状态" in head and "交易单号" in head):
        return "wechat"
    if "支付宝" in head and ("交易分类" in head or "商品说明" in head or "交易订单号" in head):
        return "alipay"
    return "unknown"


def _parse_amount(raw: str) -> Optional[float]:
    cleaned = re.sub(r"[¥￥,\s元]", "", (raw or "").strip())
    if not cleaned:
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(val) or val <= 0:
        return None
    return round(val, 2)


def _parse_iso_date_prefix(raw: str) -> Optional[date]:
    match = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", (raw or "").strip())
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _safe_voucher_id(prefix: str, raw_id: str, fallback_idx: int) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", (raw_id or "").strip())
    if cleaned:
        return f"{prefix}-{cleaned[-16:]}"
    return f"{prefix}-{fallback_idx:04d}"


def _classify_bill_row(
    counterparty: str,
    item_desc: str,
    tx_type: str,
    tx_date: date,
    as_of: date,
    amount: float,
    tx_id: str,
    source: str,
) -> Optional[VoucherRecord]:
    combined = f"{counterparty} {item_desc} {tx_type}".lower()
    prefix = "WX" if source == "wechat" else "ALI"
    vid = _safe_voucher_id(prefix, tx_id, fallback_idx=1)

    if any(k in combined for k in _SUBSCRIPTION_HINTS):
        return VoucherRecord(
            voucher_id=vid,
            category="subscription",
            provider=counterparty or "会员订阅服务",
            item_name=item_desc or counterparty or "自动续费扣款",
            currency="CNY",
            paid_amount=amount,
            event_date=tx_date.isoformat(),
            metadata={
                "order_id": tx_id or vid,
                "subscription_mode": "charged",
                "unused_after_renewal": True,
                "refund_window_days": 14,
                "bill_source": source,
            },
        )

    if any(k in combined for k in _RAIL_HINTS):
        return VoucherRecord(
            voucher_id=vid,
            category="rail",
            provider="中国铁路 12306",
            item_name=item_desc or "12306 铁路客票",
            currency="CNY",
            paid_amount=amount,
            event_date=tx_date.isoformat(),
            metadata={
                "order_id": tx_id or vid,
                "delay_minutes": 0,
                "cancelled": False,
                "bill_source": source,
            },
        )

    if any(k in combined for k in _FLIGHT_HINTS):
        return VoucherRecord(
            voucher_id=vid,
            category="flight",
            provider=counterparty or "国内航空公司",
            item_name=item_desc or "国内机票订单",
            currency="CNY",
            paid_amount=amount,
            event_date=tx_date.isoformat(),
            metadata={
                "booking_ref": tx_id or vid,
                "delay_minutes": 0,
                "cancelled": False,
                "bill_source": source,
            },
        )

    if any(k in combined for k in _EXPRESS_HINTS):
        return VoucherRecord(
            voucher_id=vid,
            category="cn_express",
            provider=counterparty or "快递服务商",
            item_name=item_desc or "快递运费订单",
            currency="CNY",
            paid_amount=amount,
            event_date=tx_date.isoformat(),
            metadata={
                "waybill_no": tx_id or vid,
                "issue_type": "delay",
                "overdue_hours": 0,
                "shipping_fee": amount,
                "bill_source": source,
            },
        )

    if any(k in combined for k in _DELIVERY_HINTS):
        return VoucherRecord(
            voucher_id=vid,
            category="cn_delivery",
            provider="饿了么" if "饿了么" in combined else "美团外卖",
            item_name=item_desc or counterparty or "外卖订单",
            currency="CNY",
            paid_amount=amount,
            event_date=tx_date.isoformat(),
            metadata={
                "order_id": tx_id or vid,
                "issue_type": "overtime",
                "delay_minutes": 0,
                "bill_source": source,
            },
        )

    if any(k in combined for k in _ECOMMERCE_HINTS):
        is_jd = "京东" in combined or "jd" in combined
        days_elapsed = (as_of - tx_date).days
        return VoucherRecord(
            voucher_id=vid,
            category="ecommerce",
            provider=counterparty or ("京东" if is_jd else "国内电商平台"),
            item_name=item_desc or "网购商品",
            currency="CNY",
            paid_amount=amount,
            event_date=tx_date.isoformat(),
            metadata={
                "order_id": tx_id or vid,
                "protection_window_days": 30 if is_jd else 7,
                "no_reason_return_7d": 0 <= days_elapsed <= 7,
                "bill_source": source,
            },
        )

    return None


def parse_cn_bill_csv(
    raw_or_text: bytes | str,
    *,
    as_of: Optional[date] = None,
    lookback_days: int = 30,
) -> BillAuditSummary:
    """Parse WeChat Pay or Alipay exported CSV bills into actionable VoucherRecords.

    Automatically skips summary preamble lines, non-expense rows (income/transfers/red packets/refunds),
    and transactions older than `lookback_days`.
    """
    text = decode_cn_csv_bytes(raw_or_text) if isinstance(raw_or_text, (bytes, bytearray)) else str(raw_or_text)
    ref_date = as_of or date.today()
    source = detect_cn_bill_source(text)
    summary = BillAuditSummary(
        source=source,
        as_of_date=ref_date.isoformat(),
        lookback_days=lookback_days,
    )

    lines = text.splitlines()
    header_idx: Optional[int] = None
    for idx, line in enumerate(lines):
        if "交易时间" in line and ("收/支" in line or "金额" in line):
            header_idx = idx
            break

    if header_idx is None:
        return summary

    csv_body = "\n".join(lines[header_idx:])
    reader = csv.DictReader(io.StringIO(csv_body))
    cutoff = ref_date - timedelta(days=max(1, lookback_days))

    for row_idx, raw_row in enumerate(reader, start=1):
        # Strip whitespace/tabs that WeChat & Alipay pad around CSV fields
        row = {(k or "").strip(): (v or "").strip() for k, v in raw_row.items() if k is not None}
        if not any(row.values()):
            continue
        summary.total_rows += 1

        direction = row.get("收/支", "")
        status = row.get("当前状态", "") or row.get("交易状态", "")
        tx_type = row.get("交易类型", "") or row.get("交易分类", "")
        counterparty = row.get("交易对方", "")
        item_desc = row.get("商品", "") or row.get("商品说明", "")
        tx_id = row.get("交易单号", "") or row.get("交易订单号", "")

        if direction and direction != "支出":
            summary.skipped_non_expense += 1
            continue
        if any(s in status for s in _SKIP_STATUS_HINTS):
            summary.skipped_non_expense += 1
            continue
        if any(skip in f"{tx_type} {counterparty} {item_desc}" for skip in _SKIP_COUNTERPARTY_OR_TYPE):
            summary.skipped_non_expense += 1
            continue

        tx_date = _parse_iso_date_prefix(row.get("交易时间", ""))
        if tx_date is None or tx_date < cutoff or tx_date > ref_date:
            summary.skipped_outside_window += 1
            continue

        amount = _parse_amount(row.get("金额(元)", "") or row.get("金额", ""))
        if amount is None:
            summary.skipped_non_expense += 1
            continue

        rec = _classify_bill_row(
            counterparty=counterparty,
            item_desc=item_desc,
            tx_type=tx_type,
            tx_date=tx_date,
            as_of=ref_date,
            amount=amount,
            tx_id=tx_id or f"ROW{row_idx}",
            source=source if source != "unknown" else "bill",
        )
        if rec is None:
            summary.skipped_unmatched += 1
            continue

        summary.records.append(rec)

    return summary
