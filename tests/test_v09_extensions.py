"""Unit tests for v0.9 extensions: WeChat/Alipay CSV bill scanner, privacy LLM fallback, and JPG/PNG PDF binder merging."""

from datetime import date
from typing import List, Sequence

from rights_agent.bills_cn import detect_cn_bill_source, parse_cn_bill_csv
from rights_agent.image_binder import merge_claim_with_media
from rights_agent.llm_fallback import (
    LlmFallbackConfig,
    needs_llm_fallback,
    parse_with_privacy_llm_fallback,
)
from rights_agent.orchestrator import RightsRecoveryAgent

WECHAT_BILL_CSV = """微信支付账单明细
微信昵称：[测试用户]
起始时间：[2026-12-01 00:00:00] 终止时间：[2027-01-01 23:59:59]
----------------------微信支付账单明细列表--------------------
交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,商户单号,备注
2026-12-29 10:20:00,商户消费,WPS超级会员,连续包年自动续费,支出,¥198.00,零钱,支付成功,4200001001,M001,/
2026-12-28 14:05:11,商户消费,京东自营,索尼降噪耳机,支出,¥1999.00,招商银行,支付成功,4200001002,M002,/
2026-12-27 09:00:00,商户消费,顺丰速运,顺丰特快运费,支出,¥23.00,零钱,支付成功,4200001003,M003,/
2026-12-26 18:00:00,微信红包,张三,恭喜发财,支出,¥200.00,零钱,支付成功,4200001004,M004,/
2026-12-25 12:00:00,商户消费,淘宝店铺,已退款商品,支出,¥88.00,零钱,已全额退款,4200001005,M005,/
2026-12-24 08:00:00,转账,李四,收款,收入,¥500.00,零钱,已存入零钱,4200001006,M006,/
2026-10-01 08:00:00,商户消费,京东自营,过期旧订单,支出,¥399.00,零钱,支付成功,4200001007,M007,/
"""

ALIPAY_BILL_CSV = """支付宝交易记录明细查询
账号:[test@example.com]
---------------------------------
交易时间,交易分类,交易对方,对方账号,商品说明,收/支,金额,收/付款方式,交易状态,交易订单号,商家订单号,备注
2026-12-30 11:15:00,交通出行,中国铁路12306,12306@rail,G105北京南-上海虹桥,支出,553.00,余额宝,交易成功,202612300001,R001,
2026-12-29 19:30:00,餐饮美食,美团外卖,mt@meituan,晚餐订单,支出,48.50,花呗,交易成功,202612290002,M002,
2026-12-29 20:00:00,投资理财,余额宝,yeb@alipay,转入,不计收支,1000.00,银行卡,交易成功,202612290003,Y003,
"""


def test_wechat_pay_csv_bill_scanner_filters_and_classifies() -> None:
    assert detect_cn_bill_source(WECHAT_BILL_CSV) == "wechat"
    summary = parse_cn_bill_csv(WECHAT_BILL_CSV, as_of=date(2027, 1, 1), lookback_days=30)

    assert summary.source == "wechat"
    assert summary.total_rows == 7
    assert summary.skipped_non_expense == 3  # red packet + refunded + income
    assert summary.skipped_outside_window == 1  # 2026-10-01
    assert len(summary.records) == 3

    cats = {r.category: r for r in summary.records}
    assert set(cats.keys()) == {"subscription", "ecommerce", "cn_express"}
    assert cats["subscription"].paid_amount == 198.0
    assert cats["ecommerce"].paid_amount == 1999.0
    assert cats["ecommerce"].metadata["no_reason_return_7d"] is True

    # Run directly through RightsRecoveryAgent
    result = RightsRecoveryAgent(as_of=date(2027, 1, 1), language="zh").run(summary.records)
    assert result.total_recoverable_by_currency["CNY"] >= 198.0


def test_alipay_gb18030_csv_bill_scanner() -> None:
    gb_bytes = ALIPAY_BILL_CSV.encode("gb18030")
    summary = parse_cn_bill_csv(gb_bytes, as_of=date(2027, 1, 1), lookback_days=30)

    assert summary.source == "alipay"
    assert summary.total_rows == 3
    assert summary.skipped_non_expense == 1  # 不计收支
    assert len(summary.records) == 2

    cats = {r.category: r for r in summary.records}
    assert set(cats.keys()) == {"rail", "cn_delivery"}
    assert cats["rail"].paid_amount == 553.0
    assert cats["cn_delivery"].paid_amount == 48.5


def test_hybrid_privacy_llm_fallback_redacts_pii_before_sending() -> None:
    # 1) High-confidence text skips LLM completely
    called: List[str] = []
    clear_text = "Airline: Air France\nFlight AF1532 on 2026-12-20\nPaid: EUR 245.00\nDelayed 215 min, distance 2100 km"
    res_fast = parse_with_privacy_llm_fallback(
        clear_text,
        config=LlmFallbackConfig(),
        transport_fn=lambda txt, _cfg: (called.append(txt), "{}")[1],
    )
    assert res_fast.used_llm is False
    assert called == []

    # 2) Ambiguous/messy text triggers PII-redacted LLM fallback
    messy_text = (
        "乘客张三，身份证 11010119900101123X，手机 13812345678，邮箱 zhangsan@example.com。\n"
        "买了某个服务，花了点钱但没写清楚标签。"
    )

    def _mock_transport(prompt_sent_to_llm: str, _cfg: LlmFallbackConfig) -> str:
        called.append(prompt_sent_to_llm)
        # Critical privacy guarantee: raw PII MUST NOT appear in text sent to LLM
        assert "11010119900101123X" not in prompt_sent_to_llm
        assert "13812345678" not in prompt_sent_to_llm
        assert "zhangsan@example.com" not in prompt_sent_to_llm
        assert "[ID_CARD_1]" in prompt_sent_to_llm
        assert "[PHONE_CN_1]" in prompt_sent_to_llm
        return (
            '```json\n'
            '{"category": "subscription", "provider": "WPS超级会员", "item_name": "连续包年会员", '
            '"currency": "CNY", "paid_amount": 198.0, "event_date": "2026-12-29", '
            '"metadata": {"subscription_mode": "charged", "contact_phone": "[PHONE_CN_1]"}}\n'
            '```'
        )

    res_llm = parse_with_privacy_llm_fallback(
        messy_text,
        config=LlmFallbackConfig(restore_pii_locally=True),
        transport_fn=_mock_transport,
    )
    assert res_llm.used_llm is True
    assert res_llm.redacted_pii_counts["ID_CARD"] == 1
    assert res_llm.redacted_pii_counts["PHONE_CN"] == 1
    assert res_llm.record.provider == "WPS超级会员"
    assert res_llm.record.paid_amount == 198.0
    # Restored locally after LLM returns
    assert res_llm.record.metadata["contact_phone"] == "13812345678"
    assert needs_llm_fallback(res_llm.record)[0] is False


def test_merge_claim_with_mixed_pdf_and_jpg_attachments() -> None:
    converted: List[bytes] = []

    def _fake_img_to_pdf(raw: bytes) -> bytes:
        converted.append(raw)
        return b"%PDF-IMG:" + raw

    def _fake_merger(cover: bytes, pages: Sequence[bytes]) -> bytes:
        return cover + b"|" + b"|".join(pages)

    merged, count, skipped = merge_claim_with_media(
        b"COVER_PDF",
        [
            ("invoice.pdf", b"ORIG_PDF"),
            ("taobao_order.jpg", b"JPG_BYTES"),
            ("broken_item.png", b"PNG_BYTES"),
            ("readme.zip", b"ZIP_BYTES"),
        ],
        pdf_merger=_fake_merger,
        image_to_pdf_fn=_fake_img_to_pdf,
    )

    assert count == 3
    assert len(converted) == 2
    assert len(skipped) == 1 and "readme.zip" in skipped[0]
    assert merged == b"COVER_PDF|ORIG_PDF|%PDF-IMG:JPG_BYTES|%PDF-IMG:PNG_BYTES"
