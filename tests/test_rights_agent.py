"""Unit tests for the Personal Rights Recovery Agent (v0.6.2 — Verified PRC Legal Citations)."""

import builtins
import io
import json
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, List, Optional, Tuple

import pytest

from rights_agent import (
    ClaimTracker,
    ImapVoucherScanner,
    LiveVerificationService,
    MultimodalVoucherAdapter,
    PdfDependencyError,
    RightsRecoveryAgent,
    VoucherRecord,
    build_evidence_binder_html,
    build_evidence_binder_pdf,
    extract_text_from_pdf,
    get_cn_legal_citations,
    load_cn_demo_vouchers,
    load_extended_demo_vouchers,
    load_vouchers_from_path,
    scan_voucher_directory,
)
from rights_agent.claims import build_claim_packet, detect_claim_language
from rights_agent.parser import load_demo_vouchers, parse_voucher_text
from rights_agent.rules import evaluate_voucher
from rights_agent.ui_helpers import build_claims_zip_bytes, parse_uploaded_file_bytes


def test_parse_flight_text_snippet() -> None:
    snippet = (
        "Airline: Air France\n"
        "Booking Ref: PNR-8891A\n"
        "Flight AF1532 on 2026-12-20\n"
        "Paid: EUR 245.00\n"
        "Delayed 215 min, distance 2100 km."
    )
    rec = parse_voucher_text(snippet)
    assert rec.category == "flight"
    assert rec.provider == "Air France"
    assert rec.currency == "EUR"
    assert rec.paid_amount == 245.0
    assert rec.metadata["delay_minutes"] == 215
    assert rec.metadata["distance_km"] == 2100


def test_eu261_tiers_and_extraordinary_exception() -> None:
    as_of = date(2027, 1, 1)

    short_haul = VoucherRecord(
        voucher_id="F1",
        category="flight",
        provider="EasyJet",
        item_name="CDG -> LHR",
        currency="EUR",
        paid_amount=120.0,
        event_date="2026-12-20",
        metadata={"delay_minutes": 190, "distance_km": 400, "extraordinary_circumstances": False},
    )
    res_short = evaluate_voucher(short_haul, as_of=as_of)
    assert res_short.eligible is True
    assert res_short.estimated_recovery == 250.0

    weather_delay = VoucherRecord(
        voucher_id="F2",
        category="flight",
        provider="Lufthansa",
        item_name="CDG -> FRA",
        currency="EUR",
        paid_amount=180.0,
        event_date="2026-12-20",
        metadata={"delay_minutes": 240, "distance_km": 500, "extraordinary_circumstances": True},
    )
    res_weather = evaluate_voucher(weather_delay, as_of=as_of)
    assert res_weather.eligible is False
    assert res_weather.rule_code == "EU261_EXTRAORDINARY"


def test_sncf_g30_and_price_protection() -> None:
    as_of = date(2027, 1, 1)

    sncf = VoucherRecord(
        voucher_id="R1",
        category="rail",
        provider="SNCF",
        item_name="TGV 6611",
        currency="EUR",
        paid_amount=100.0,
        event_date="2026-12-25",
        metadata={"delay_minutes": 135},
    )
    res_rail = evaluate_voucher(sncf, as_of=as_of)
    assert res_rail.eligible is True
    assert res_rail.estimated_recovery == 50.0

    expired_pp = VoucherRecord(
        voucher_id="S1",
        category="ecommerce",
        provider="JD.com",
        item_name="Headphones",
        currency="CNY",
        paid_amount=1999.0,
        event_date="2026-12-10",
        metadata={"current_price": 1599.0, "protection_window_days": 7},
    )
    res_pp = evaluate_voucher(expired_pp, as_of=as_of)
    assert res_pp.eligible is False
    assert res_pp.rule_code == "PP_EXPIRED"


def test_end_to_end_demo_pipeline_and_guardrails() -> None:
    agent = RightsRecoveryAgent(as_of=date(2027, 1, 1))
    result = agent.run(load_demo_vouchers())

    assert len(result.records) == 4
    assert len(result.claim_packets) == 4
    assert result.total_recoverable_by_currency == {"EUR": 422.0, "CNY": 300.0}

    packets_by_id = {p.voucher_id: p for p in result.claim_packets}
    assert packets_by_id["SHOP-PP-03"].language == "zh"
    assert "保价" in packets_by_id["SHOP-PP-03"].subject
    assert "消费者权益保护法" in packets_by_id["SHOP-PP-03"].body_markdown
    assert packets_by_id["FLT-EU261-01"].language == "en"
    assert "Formal Claim Request" in packets_by_id["FLT-EU261-01"].subject

    for packet in result.claim_packets:
        assert packet.approval_required is True
        assert packet.approved is False

    assert "BEGIN:VCALENDAR" in result.ics_content
    assert result.ics_content.count("BEGIN:VEVENT") == 4
    assert "END:VCALENDAR" in result.ics_content

    assert [step["step"] for step in result.trace] == [
        "ingest",
        "evaluate",
        "draft_claims",
        "schedule_reminders",
        "summarize",
    ]


def test_china_mainland_demo_rules_and_escalations(tmp_path: Path) -> None:
    as_of = date(2027, 1, 1)
    agent = RightsRecoveryAgent(as_of=as_of, language="auto")
    result = agent.run(load_cn_demo_vouchers())

    assert len(result.records) == 6
    assert len(result.claim_packets) == 6
    assert result.total_recoverable_by_currency == {"CNY": 1530.6}
    assert all(p.language == "zh" for p in result.claim_packets)

    assess_by_id = {a.voucher_id: a for a in result.assessments}
    assert assess_by_id["CN-SANBAO-05"].rule_code == "CN_SANBAO_15D_EXCHANGE"
    assert assess_by_id["CN-12306-03"].rule_code == "CN_RAIL_FREE_REFUND"
    assert assess_by_id["CN-SF-04"].rule_code == "CN_EXPRESS_DELAY_ELIGIBLE"

    tracker = ClaimTracker(tmp_path / "cn_tracker.db")
    for pkt in result.claim_packets:
        tracker.upsert_from_packet(pkt, assess_by_id[pkt.voucher_id], today=as_of)

    tracker.update_status("CN-SF-04", "rejected", today=as_of)
    tracker.update_status("CN-CAAC-02", "rejected", today=as_of)
    tracker.update_status("CN-JD-PP-01", "rejected", today=as_of)

    esc_by_id = {e.voucher_id: e for e in tracker.generate_escalations(as_of=as_of)}
    assert "12305" in esc_by_id["CN-SF-04"].authority
    assert "快递暂行条例" in esc_by_id["CN-SF-04"].body_markdown
    assert "12326" in esc_by_id["CN-CAAC-02"].authority
    assert "航班正常管理规定" in esc_by_id["CN-CAAC-02"].body_markdown
    assert "12315" in esc_by_id["CN-JD-PP-01"].authority
    assert "消费者权益保护法" in esc_by_id["CN-JD-PP-01"].body_markdown


def test_verified_prc_legal_citations_embedded_in_all_cn_claims() -> None:
    as_of = date(2027, 1, 1)
    agent = RightsRecoveryAgent(as_of=as_of, language="zh")
    result = agent.run(load_cn_demo_vouchers())
    pkts = {p.voucher_id: p for p in result.claim_packets}

    # Verify exact real PRC statutes & article numbers in each scenario
    assert "《中华人民共和国消费者权益保护法》第十六条" in pkts["CN-JD-PP-01"].body_markdown
    assert "《中华人民共和国民法典》第五百零九条" in pkts["CN-JD-PP-01"].body_markdown

    assert "《航班正常管理规定》第二十九条" in pkts["CN-CAAC-02"].body_markdown

    assert "《中国国家铁路集团有限公司铁路旅客运输规程》第五十条" in pkts["CN-12306-03"].body_markdown
    assert "《中国国家铁路集团有限公司铁路旅客运输规程》第五十一条" in pkts["CN-12306-03"].body_markdown

    assert "《快递暂行条例》第二十七条" in pkts["CN-SF-04"].body_markdown

    assert "《中华人民共和国消费者权益保护法》第二十四条" in pkts["CN-SANBAO-05"].body_markdown
    assert "《部分商品修理更换退货责任规定》第十条" in pkts["CN-SANBAO-05"].body_markdown

    assert "《中华人民共和国消费者权益保护法实施条例》第十条" in pkts["CN-SUB-06"].body_markdown
    assert "《网络交易监督管理办法》第十八条" in pkts["CN-SUB-06"].body_markdown

    # Verify structured legal_citations metadata is populated
    for pkt in pkts.values():
        assert len(pkt.legal_citations) >= 1
        assert all("statute" in c and "article" in c for c in pkt.legal_citations)

    # Verify food safety & flight involuntary refund & insurance law citations
    assert any(c.article == "第一百四十八条" for c in get_cn_legal_citations("CN_DELIVERY_FOOD_SAFETY"))
    assert any(c.article == "第二十五条" for c in get_cn_legal_citations("CAAC_FREE_REFUND_ELIGIBLE"))
    assert any(c.article == "第二十三条" for c in get_cn_legal_citations("CC_WARRANTY_ELIGIBLE"))


def test_cjk_html_binder_and_pdf_reportlab_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    as_of = date(2027, 1, 1)
    cn_records = load_cn_demo_vouchers()
    jd_rec = cn_records[0]
    jd_assess = evaluate_voucher(jd_rec, as_of=as_of)
    jd_pkt = build_claim_packet(jd_rec, jd_assess, language="zh")

    html_binder = build_evidence_binder_html(jd_rec, jd_assess, jd_pkt)
    assert '<meta charset="utf-8" />' in html_binder
    assert "权益维权证据合订本" in html_binder
    assert "索尼 WH-1000XM5 降噪耳机" in html_binder
    assert "消费者权益保护法" in html_binder

    captured_titles: List[str] = []

    def _fake_reportlab(title: str, lines: List[str]) -> bytes:
        captured_titles.append(title)
        assert any("索尼 WH-1000XM5" in line for line in lines)
        return b"%PDF-1.4\n%reportlab-stsong-light\n%%EOF\n"

    pdf_rl = build_evidence_binder_pdf(
        jd_rec, jd_assess, jd_pkt, prefer_reportlab=True, reportlab_renderer=_fake_reportlab
    )
    assert pdf_rl.startswith(b"%PDF-1.4")
    assert b"reportlab-stsong-light" in pdf_rl
    assert len(captured_titles) == 1

    real_import = builtins.__import__

    def _block_reportlab(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith("reportlab"):
            raise ImportError("No module named 'reportlab'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_reportlab)
    pdf_fallback = build_evidence_binder_pdf(jd_rec, jd_assess, jd_pkt, prefer_reportlab=True)
    assert pdf_fallback.startswith(b"%PDF-1.4")
    assert b"pip install -e" in pdf_fallback
    assert b"pdf-cjk" in pdf_fallback
    assert b"*_binder.html" in pdf_fallback


def test_china_delivery_and_express_text_parsers() -> None:
    as_of = date(2027, 1, 1)

    sf = parse_voucher_text("快递：顺丰速运\n运单号：SF12345678\n物品：相机\n日期：2026-12-27\n运费：25元\n保价：3000元\n包裹破损")
    assert sf.category == "cn_express"
    res_sf = evaluate_voucher(sf, as_of=as_of)
    assert res_sf.eligible is True
    assert res_sf.rule_code == "CN_EXPRESS_LOSS_DAMAGE_ELIGIBLE"
    assert res_sf.estimated_recovery == 3000.0

    meituan = parse_voucher_text("美团外卖 订单号：MT88120\n日期：2026-12-30\n餐费：48元\n餐品吃出异物")
    assert meituan.category == "cn_delivery"
    res_mt = evaluate_voucher(meituan, as_of=as_of)
    assert res_mt.eligible is True
    assert res_mt.rule_code == "CN_DELIVERY_FOOD_SAFETY"
    assert res_mt.estimated_recovery == 1000.0
    pkt_mt = build_claim_packet(meituan, res_mt, language="zh")
    assert "《中华人民共和国食品安全法》第一百四十八条" in pkt_mt.body_markdown


def test_bilingual_language_detection_and_explicit_override() -> None:
    as_of = date(2027, 1, 1)
    eu_flight = VoucherRecord(
        voucher_id="FLT-EN",
        category="flight",
        provider="Air France",
        item_name="CDG -> ATH",
        currency="EUR",
        paid_amount=220.0,
        event_date="2026-12-20",
        metadata={"delay_minutes": 210, "distance_km": 2100},
    )
    assess = evaluate_voucher(eu_flight, as_of=as_of)

    assert detect_claim_language(eu_flight, "auto") == "en"
    pkt_en = build_claim_packet(eu_flight, assess, language="auto")
    assert pkt_en.language == "en"
    assert "Dear Air France" in pkt_en.body_markdown

    pkt_zh = build_claim_packet(eu_flight, assess, language="zh")
    assert pkt_zh.language == "zh"
    assert "尊敬的 Air France" in pkt_zh.body_markdown

    cn_airline = VoucherRecord(
        voucher_id="FLT-CN",
        category="flight",
        provider="Air China",
        item_name="CDG -> PEK",
        currency="EUR",
        paid_amount=650.0,
        event_date="2026-12-20",
        metadata={"delay_minutes": 260, "distance_km": 8200},
    )
    assert detect_claim_language(cn_airline, "auto") == "zh"


def test_credit_card_extended_warranty_rules_and_parser() -> None:
    as_of = date(2027, 1, 1)

    active_ext = VoucherRecord(
        voucher_id="CC-01",
        category="credit_card_warranty",
        provider="Visa Premier",
        item_name="MacBook Pro 14",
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
    )
    res_ext = evaluate_voucher(active_ext, as_of=as_of)
    assert res_ext.eligible is True
    assert res_ext.rule_code == "CC_WARRANTY_ELIGIBLE"
    assert res_ext.estimated_recovery == 1000.0
    assert res_ext.deadline_date == "2027-06-01"

    pkt_en = build_claim_packet(active_ext, res_ext)
    assert pkt_en.language == "en"
    assert "Credit Card Extended Warranty Claim" in pkt_en.subject

    in_base = VoucherRecord(
        voucher_id="CC-02",
        category="credit_card_warranty",
        provider="招商银行信用卡",
        item_name="索尼相机 A7C2",
        currency="CNY",
        paid_amount=12999.0,
        event_date="2026-08-01",
        metadata={
            "card_name": "招商银行经典白金卡",
            "base_warranty_months": 12,
            "card_extension_months": 12,
            "paid_with_card": True,
            "has_defect": True,
        },
    )
    res_base = evaluate_voucher(in_base, as_of=as_of)
    assert res_base.eligible is True
    assert res_base.rule_code == "CC_WARRANTY_USE_BASE_FIRST"
    pkt_zh = build_claim_packet(in_base, res_base)
    assert pkt_zh.language == "zh"
    assert "信用卡权益理赔申请" in pkt_zh.subject
    assert "《中华人民共和国保险法》第二十三条" in pkt_zh.body_markdown

    not_card = VoucherRecord(
        voucher_id="CC-03",
        category="credit_card_warranty",
        provider="Amex Platinum",
        item_name="Monitor",
        currency="EUR",
        paid_amount=600.0,
        event_date="2025-06-01",
        metadata={"paid_with_card": False, "has_defect": True},
    )
    res_not_card = evaluate_voucher(not_card, as_of=as_of)
    assert res_not_card.eligible is False
    assert res_not_card.rule_code == "CC_WARRANTY_NOT_PAID_WITH_CARD"

    expiring = VoucherRecord(
        voucher_id="CC-04",
        category="credit_card_warranty",
        provider="Mastercard World",
        item_name="Espresso Machine",
        currency="EUR",
        paid_amount=550.0,
        event_date="2025-01-20",
        metadata={
            "base_warranty_months": 12,
            "card_extension_months": 12,
            "has_defect": False,
            "reminder_window_days": 45,
        },
    )
    res_expiring = evaluate_voucher(expiring, as_of=as_of)
    assert res_expiring.eligible is True
    assert res_expiring.rule_code == "CC_WARRANTY_EXPIRING_SOON"
    assert res_expiring.estimated_recovery == 0.0

    parsed = parse_voucher_text(
        "Card: Visa Premier\nItem: iPad Pro\nExtended Warranty: base 12 months + 12 months\n"
        "Date: 2025-06-15\nPaid: EUR 1100\nCap: 1000\nScreen defect reported."
    )
    assert parsed.category == "credit_card_warranty"
    assert parsed.metadata["base_warranty_months"] == 12
    assert parsed.metadata["card_extension_months"] == 12
    assert parsed.metadata["max_claim_amount"] == 1000.0
    assert parsed.metadata["has_defect"] is True


def test_global_transport_subscription_and_card_perks_rules() -> None:
    as_of = date(2027, 1, 1)

    uk = VoucherRecord(
        voucher_id="UK-1",
        category="flight",
        provider="British Airways",
        item_name="LHR -> JFK",
        currency="GBP",
        paid_amount=550.0,
        event_date="2026-12-20",
        metadata={"delay_minutes": 260, "distance_km": 5500},
    )
    res_uk = evaluate_voucher(uk, as_of=as_of)
    assert res_uk.eligible is True and res_uk.rule_code == "UK261_ELIGIBLE"
    assert res_uk.currency == "GBP" and res_uk.estimated_recovery == 520.0

    us = VoucherRecord(
        voucher_id="US-1",
        category="flight",
        provider="United Airlines",
        item_name="SFO -> JFK",
        currency="USD",
        paid_amount=420.0,
        event_date="2026-12-25",
        metadata={"delay_minutes": 200, "distance_km": 4100, "international": False},
    )
    res_us = evaluate_voucher(us, as_of=as_of)
    assert res_us.eligible is True and res_us.rule_code == "USDOT_REFUND_ELIGIBLE"
    assert res_us.estimated_recovery == 420.0

    cn = VoucherRecord(
        voucher_id="CN-1",
        category="flight",
        provider="Air China",
        item_name="PEK -> SHA",
        currency="CNY",
        paid_amount=980.0,
        event_date="2026-12-26",
        metadata={"delay_minutes": 300},
    )
    res_cn = evaluate_voucher(cn, as_of=as_of)
    assert res_cn.eligible is True and res_cn.rule_code == "CAAC_ELIGIBLE"
    assert res_cn.estimated_recovery == 200.0

    eurostar = VoucherRecord(
        voucher_id="ES-1",
        category="rail",
        provider="Eurostar",
        item_name="Paris Nord -> London St Pancras",
        currency="EUR",
        paid_amount=140.0,
        event_date="2026-12-20",
        metadata={"delay_minutes": 130},
    )
    assert evaluate_voucher(eurostar, as_of=as_of).estimated_recovery == 70.0

    navigo = VoucherRecord(
        voucher_id="NAV-1",
        category="commuter_pass",
        provider="Île-de-France Mobilités (Navigo)",
        item_name="Navigo RER A",
        currency="EUR",
        paid_amount=86.4,
        event_date="2026-12-20",
        metadata={"line": "RER A", "months_below_punctuality": 6, "campaign_deadline": "2027-02-15"},
    )
    res_nav = evaluate_voucher(navigo, as_of=as_of)
    assert res_nav.eligible is True and res_nav.estimated_recovery == 86.4

    sub_charged = VoucherRecord(
        voucher_id="SUB-1",
        category="subscription",
        provider="Apple App Store",
        item_name="Pro Video Editor",
        currency="CNY",
        paid_amount=258.0,
        event_date="2026-12-28",
        metadata={"subscription_mode": "charged", "unused_after_renewal": True},
    )
    res_sub = evaluate_voucher(sub_charged, as_of=as_of)
    assert res_sub.eligible is True and res_sub.rule_code == "SUB_RENEWAL_REFUND_ELIGIBLE"
    assert res_sub.estimated_recovery == 258.0

    bag = VoucherRecord(
        voucher_id="PERK-1",
        category="credit_card_perk",
        provider="Amex Platinum",
        item_name="Baggage Delay",
        currency="EUR",
        paid_amount=250.0,
        event_date="2026-12-25",
        metadata={"perk_type": "baggage_delay", "baggage_delay_hours": 9, "essentials_spent": 250.0},
    )
    assert evaluate_voucher(bag, as_of=as_of).estimated_recovery == 250.0

    cdw = VoucherRecord(
        voucher_id="PERK-2",
        category="credit_card_perk",
        provider="Visa Infinite",
        item_name="Sixt Rental",
        currency="EUR",
        paid_amount=950.0,
        event_date="2026-12-27",
        metadata={"perk_type": "rental_cdw", "declined_agency_cdw": True, "damage_amount": 950.0},
    )
    assert evaluate_voucher(cdw, as_of=as_of).rule_code == "CC_RENTAL_CDW_ELIGIBLE"

    pp90 = VoucherRecord(
        voucher_id="PERK-3",
        category="credit_card_perk",
        provider="Mastercard World",
        item_name="AirPods Pro",
        currency="EUR",
        paid_amount=279.0,
        event_date="2026-11-15",
        metadata={"perk_type": "purchase_protection", "incident_type": "accidental_damage"},
    )
    assert evaluate_voucher(pp90, as_of=as_of).estimated_recovery == 279.0


def test_sqlite_tracker_overdue_escalation_and_pdf_binder(tmp_path: Path) -> None:
    agent = RightsRecoveryAgent(as_of=date(2027, 1, 1))
    result = agent.run(load_extended_demo_vouchers())
    assert len(result.records) == 8

    db_file = tmp_path / "tracker.db"
    tracker = ClaimTracker(db_file)
    record_map = {r.voucher_id: r for r in result.records}
    assess_map = {a.voucher_id: a for a in result.assessments}

    for pkt in result.claim_packets:
        tracker.upsert_from_packet(pkt, assess_map[pkt.voucher_id], today=date(2027, 1, 1))

    tracker.update_status("FLT-EU261-01", "sent", today=date(2027, 1, 1))
    tracker.update_status("SHOP-PP-03", "rejected", today=date(2027, 1, 2), notes="Customer service refused")

    escalations = tracker.generate_escalations(as_of=date(2027, 1, 21), overdue_days=14)
    esc_by_id = {e.voucher_id: e for e in escalations}
    assert "FLT-EU261-01" in esc_by_id
    assert "Médiateur Tourisme et Voyage" in esc_by_id["FLT-EU261-01"].authority
    assert "SHOP-PP-03" in esc_by_id
    assert "12315" in esc_by_id["SHOP-PP-03"].authority
    assert esc_by_id["SHOP-PP-03"].language == "zh"

    af_pkt = next(p for p in result.claim_packets if p.voucher_id == "FLT-EU261-01")
    pdf_bytes = build_evidence_binder_pdf(
        record_map["FLT-EU261-01"],
        assess_map["FLT-EU261-01"],
        af_pkt,
        escalation=esc_by_id["FLT-EU261-01"],
    )
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_bytes[-32:]


def test_multimodal_imap_and_live_verification_adapters() -> None:
    ocr = MultimodalVoucherAdapter(
        vision_ocr_fn=lambda _b, _f: "Airline: Air France\nFlight AF1532 on 2026-12-20\nPaid: EUR 200\nDelayed 195 min, distance 1800 km"
    )
    rec = ocr.parse_media_bytes(b"\x89PNG-fake", "boarding_pass.png")
    assert rec.category == "flight" and rec.metadata["delay_minutes"] == 195

    raw_email = (
        b"Subject: SNCF E-Ticket TGV 6611\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
        b"SNCF TGV 6611 on 2026-12-26. Paid: EUR 90.00. Delayed 90 minutes."
    )

    class _FakeImap:
        def __init__(self, _host: str, _port: int) -> None:
            self.readonly_flag: Optional[bool] = None

        def login(self, _u: str, _p: str) -> Tuple[str, List[bytes]]:
            return "OK", [b"Logged in"]

        def select(self, _mailbox: str, readonly: bool = False) -> Tuple[str, List[bytes]]:
            self.readonly_flag = readonly
            return "OK", [b"1"]

        def search(self, _charset: Any, _criteria: str) -> Tuple[str, List[bytes]]:
            return "OK", [b"1"]

        def fetch(self, _num: bytes, _parts: str) -> Tuple[str, List[Any]]:
            return "OK", [(b"1 (RFC822)", raw_email)]

        def logout(self) -> Tuple[str, List[bytes]]:
            return "BYE", [b"bye"]

    holder: List[_FakeImap] = []

    def _factory(host: str, port: int) -> _FakeImap:
        inst = _FakeImap(host, port)
        holder.append(inst)
        return inst

    scanner = ImapVoucherScanner("imap.example.com", "user", "pass", imap_factory=_factory)
    scanned = scanner.scan_mailbox(limit=5)
    assert len(scanned) == 1
    assert holder[0].readonly_flag is True
    assert scanned[0].category == "rail" and scanned[0].paid_amount == 90.0

    unverified_flight = VoucherRecord(
        voucher_id="LIVE-FLT",
        category="flight",
        provider="Air France",
        item_name="CDG -> ROM",
        currency="EUR",
        paid_amount=200.0,
        event_date="2026-12-20",
        metadata={"delay_minutes": 0, "distance_km": 1100},
    )
    verifier = LiveVerificationService(delay_lookup_fn=lambda _r: 205)
    agent = RightsRecoveryAgent(as_of=date(2027, 1, 1), verifier=verifier)
    res = agent.run([unverified_flight])
    assert res.total_recoverable_by_currency == {"EUR": 250.0}
    assert any(entry["step"] == "verify" for entry in res.trace)


class _FakePdfPage:
    def __init__(self, text: str) -> None:
        self._text = text

    def extract_text(self) -> str:
        return self._text


class _FakePdfReader:
    def __init__(self, _path: str) -> None:
        self.pages: List[_FakePdfPage] = [
            _FakePdfPage("SNCF E-Ticket TGV 6611\nDate: 2026-12-26"),
            _FakePdfPage("Paid: EUR 80.00\nArrival delayed 125 minutes."),
        ]


def test_pdf_adapter_with_pypdf_compatible_reader(tmp_path: Path) -> None:
    pdf_file = tmp_path / "sncf_ticket.pdf"
    pdf_file.write_bytes(b"%PDF-1.4\n%fake-demo-pdf\n")

    extracted = extract_text_from_pdf(pdf_file, reader_cls=_FakePdfReader)
    assert "TGV 6611" in extracted
    assert "125 minutes" in extracted

    records = load_vouchers_from_path(
        pdf_file,
        pdf_extractor=lambda p: extract_text_from_pdf(p, reader_cls=_FakePdfReader),
    )
    assert len(records) == 1
    assert records[0].category == "rail"
    assert records[0].provider == "SNCF"
    assert records[0].paid_amount == 80.0
    assert records[0].metadata["delay_minutes"] == 125


def test_pdf_adapter_missing_pypdf_raises_helpful_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf_file = tmp_path / "invoice.pdf"
    pdf_file.write_bytes(b"%PDF-1.4\n")

    real_import = builtins.__import__

    def _blocked_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "pypdf":
            raise ImportError("No module named 'pypdf'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked_import)

    with pytest.raises(PdfDependencyError, match=r"pip install -e '\.\[pdf\]'"):
        extract_text_from_pdf(pdf_file)


def test_scan_voucher_directory_mixed_files_recursion_and_skip_errors(tmp_path: Path) -> None:
    json_file = tmp_path / "flight.json"
    json_file.write_text(
        json.dumps(
            [
                {
                    "voucher_id": "FLT-DIR-01",
                    "category": "flight",
                    "provider": "Air France",
                    "item_name": "CDG -> MAD",
                    "currency": "EUR",
                    "paid_amount": 180.0,
                    "event_date": "2026-12-20",
                    "metadata": {"delay_minutes": 200, "distance_km": 1050},
                }
            ]
        ),
        encoding="utf-8",
    )

    txt_file = tmp_path / "jd_order.txt"
    txt_file.write_text(
        "Platform: JD.com\nOrder: JD-9912\nItem: Mechanical Keyboard\n"
        "Date: 2026-12-29\nPaid: CNY 599\nCurrent: CNY 499\nWindow: 7 days",
        encoding="utf-8",
    )

    (tmp_path / "boarding_pass.png").write_bytes(b"\x89PNG\r\n")

    nested = tmp_path / "2026-12"
    nested.mkdir()
    good_pdf = nested / "tgv_receipt.pdf"
    good_pdf.write_bytes(b"%PDF-1.4\n")
    bad_pdf = nested / "corrupted.pdf"
    bad_pdf.write_bytes(b"%PDF-broken")

    def _custom_pdf_extractor(path: Path) -> str:
        if path.name == "corrupted.pdf":
            raise ValueError("Corrupted PDF stream")
        return extract_text_from_pdf(path, reader_cls=_FakePdfReader)

    top_only = scan_voucher_directory(
        tmp_path, recursive=False, pdf_extractor=_custom_pdf_extractor, skip_errors=True
    )
    assert len(top_only.records) == 2
    assert len(top_only.skipped_files) == 0

    full_scan = scan_voucher_directory(
        tmp_path, recursive=True, pdf_extractor=_custom_pdf_extractor, skip_errors=True
    )
    assert len(full_scan.records) == 3
    assert len(full_scan.files_scanned) == 3
    assert len(full_scan.skipped_files) == 1
    assert "corrupted.pdf" in full_scan.skipped_files[0]["file"]

    with pytest.raises(ValueError, match="Corrupted PDF stream"):
        scan_voucher_directory(
            tmp_path, recursive=True, pdf_extractor=_custom_pdf_extractor, skip_errors=False
        )

    agent = RightsRecoveryAgent(as_of=date(2027, 1, 1))
    result = agent.run(full_scan.records)
    assert result.total_recoverable_by_currency == {"EUR": 290.0, "CNY": 100.0}


def test_ui_helpers_upload_parsing_and_zip_bundle() -> None:
    txt_records = parse_uploaded_file_bytes(
        "air_france.txt",
        b"Airline: Air France\nFlight AF1532 on 2026-12-20\nPaid: EUR 245\nDelayed 215 min, distance 2100 km",
    )
    assert len(txt_records) == 1
    assert txt_records[0].category == "flight"

    pdf_records = parse_uploaded_file_bytes(
        "sncf_ticket.pdf",
        b"%PDF-1.4\n",
        pdf_extractor=lambda p: extract_text_from_pdf(p, reader_cls=_FakePdfReader),
    )
    assert len(pdf_records) == 1
    assert pdf_records[0].category == "rail"

    with pytest.raises(ValueError, match="Unsupported file type"):
        parse_uploaded_file_bytes("receipt.png", b"\x89PNG")

    agent = RightsRecoveryAgent(as_of=date(2027, 1, 1))
    result = agent.run(load_demo_vouchers())
    zip_bytes = build_claims_zip_bytes(result)

    with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
        names = set(zf.namelist())
        assert "summary.md" in names
        assert "reminders.ics" in names
        assert "state.json" in names
        assert "claims/FLT-EU261-01.md" in names
        assert "claims/FLT-EU261-01_binder.pdf" in names
        assert "claims/FLT-EU261-01_binder.html" in names
        assert "claims/SHOP-PP-03_binder.html" in names
        assert "claims/RAIL-SNCF-02.md" in names
        assert "claims/WARR-EU-04.md" in names
