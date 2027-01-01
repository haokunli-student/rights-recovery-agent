from datetime import date

from rights_agent.cn_laws import get_cn_legal_citations
from rights_agent.cn_scenarios import SCENARIOS, load_cn_extended_demo_vouchers
from rights_agent.claims import build_claim_packet
from rights_agent.models import VoucherRecord
from rights_agent.rules import evaluate_voucher

AS_OF = date(2027, 1, 1)


def test_all_demo_scenarios_eligible():
    records = load_cn_extended_demo_vouchers()
    assert len(records) == 65 == len(SCENARIOS)
    for r in records:
        a = evaluate_voucher(r, AS_OF)
        assert a.eligible, (r.voucher_id, a.rule_code)
        assert a.estimated_recovery > 0
        assert get_cn_legal_citations(a.rule_code)


def test_livestream_treble_and_training_ratio():
    recs = {r.voucher_id: r for r in load_cn_extended_demo_vouchers()}
    assert evaluate_voucher(recs["CN-LIVE-05"], AS_OF).estimated_recovery == 899.0 * 3
    assert evaluate_voucher(recs["CN-TRAIN-02"], AS_OF).estimated_recovery == 6000.0


def test_no_trigger_and_expired_and_future():
    base = dict(voucher_id="X", category="cn_prepaid_card", provider="健身房",
                item_name="年卡", currency="CNY", paid_amount=1000.0,
                event_date="2026-12-20", metadata={})
    assert not evaluate_voucher(VoucherRecord(**base), AS_OF).eligible
    old = {**base, "event_date": "2020-01-01", "metadata": {"business_closed": True}}
    a = evaluate_voucher(VoucherRecord(**old), AS_OF)
    assert not a.eligible and a.rule_code.endswith("_EXPIRED")
    fut = {**base, "event_date": "2027-06-01", "metadata": {"business_closed": True}}
    assert evaluate_voucher(VoucherRecord(**fut), AS_OF).rule_code == "FUTURE_EVENT"


def test_claim_packet_zh_approval_gated():
    r = load_cn_extended_demo_vouchers()[4]  # livestream
    packet = build_claim_packet(r, evaluate_voucher(r, AS_OF))
    assert packet.approval_required and not packet.approved
    assert "第五十五条" in packet.body_markdown


def test_batch3_amounts_and_claim_points():
    recs = {r.voucher_id: r for r in load_cn_extended_demo_vouchers()}
    assert evaluate_voucher(recs["CN-ABROAD-25"], AS_OF).estimated_recovery == 22500.0
    assert evaluate_voucher(recs["CN-BEAUTY-30"], AS_OF).estimated_recovery == 3750.0
    a = evaluate_voucher(recs["CN-RENEW-17"], AS_OF)
    assert "索赔话术要点" in a.reasoning
    packet = build_claim_packet(recs["CN-WED-23"], evaluate_voucher(recs["CN-WED-23"], AS_OF))
    assert "第五百八十七条" in packet.body_markdown
    assert packet.approval_required and not packet.approved


def test_rsi1_ratio_full_used_and_zero_amount_no_fallback():
    base = dict(voucher_id="V", category="cn_beauty_card", provider="美容院",
                item_name="年卡", currency="CNY", paid_amount=1000.0,
                event_date="2026-12-20")
    full = VoucherRecord(**base, metadata={"business_closed": True, "used_times": 12, "total_times": 12})
    a = evaluate_voucher(full, AS_OF)
    assert not a.eligible and a.estimated_recovery == 0.0
    zero = VoucherRecord(**base, metadata={"business_closed": True, "unused_amount": 0})
    assert not evaluate_voucher(zero, AS_OF).eligible
    strfalse = VoucherRecord(**base, metadata={"business_closed": "false", "unused_amount": 500.0})
    assert not evaluate_voucher(strfalse, AS_OF).eligible
