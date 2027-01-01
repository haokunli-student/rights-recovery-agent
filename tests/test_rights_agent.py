"""Unit tests for the Personal Rights Recovery Agent."""

import builtins
import io
import json
import zipfile
from datetime import date
from pathlib import Path
from typing import Any, List

import pytest

from rights_agent import (
    PdfDependencyError,
    RightsRecoveryAgent,
    VoucherRecord,
    extract_text_from_pdf,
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
    # Auto bilingual switching: JD.com (CNY) -> zh, Air France (EUR) -> en
    assert packets_by_id["SHOP-PP-03"].language == "zh"
    assert "保价" in packets_by_id["SHOP-PP-03"].subject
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

    # Explicit override to Chinese
    pkt_zh = build_claim_packet(eu_flight, assess, language="zh")
    assert pkt_zh.language == "zh"
    assert "尊敬的 Air France" in pkt_zh.body_markdown

    # Chinese platform in EUR still auto-detects Chinese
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

    # 1) Defect during card extended window (12m base ended 2026-06-01, +12m card ends 2027-06-01) with payout cap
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
    assert res_ext.estimated_recovery == 1000.0  # capped
    assert res_ext.deadline_date == "2027-06-01"

    pkt_en = build_claim_packet(active_ext, res_ext)
    assert pkt_en.language == "en"
    assert "Credit Card Extended Warranty Claim" in pkt_en.subject

    # 2) Defect still inside original manufacturer warranty -> use base warranty first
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
    assert "信用卡延保理赔申请" in pkt_zh.subject

    # 3) Not paid with eligible card -> ineligible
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

    # 4) Pre-expiry reminder (expires 2027-01-20, 19 days left <= 45)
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

    # 5) Plain-text parser detects credit card extended warranty
    parsed = parse_voucher_text(
        "Card: Visa Premier\nItem: iPad Pro\nExtended Warranty: base 12 months + 12 months\n"
        "Date: 2025-06-15\nPaid: EUR 1100\nCap: 1000\nScreen defect reported."
    )
    assert parsed.category == "credit_card_warranty"
    assert parsed.metadata["base_warranty_months"] == 12
    assert parsed.metadata["card_extension_months"] == 12
    assert parsed.metadata["max_claim_amount"] == 1000.0
    assert parsed.metadata["has_defect"] is True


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
        assert "claims/RAIL-SNCF-02.md" in names
        assert "claims/SHOP-PP-03.md" in names
        assert "claims/WARR-EU-04.md" in names
