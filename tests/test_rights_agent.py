"""Unit tests for the Personal Rights Recovery Agent."""

from datetime import date

from rights_agent import RightsRecoveryAgent, VoucherRecord
from rights_agent.parser import load_demo_vouchers, parse_voucher_text
from rights_agent.rules import evaluate_voucher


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
