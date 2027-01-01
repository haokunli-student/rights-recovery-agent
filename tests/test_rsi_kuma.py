import pytest
from rights_agent.parser import load_cn_demo_vouchers
from rights_agent.orchestrator import RightsRecoveryAgent
from rights_agent.privacy import redact_pii
def test_duplicate_voucher_id_rejected():
    recs=load_cn_demo_vouchers(); recs.append(recs[0])
    with pytest.raises(ValueError): RightsRecoveryAgent().run(recs)
def test_redaction_to_dict_hides_raw_pii():
    r=redact_pii("phone 13812345678")
    d=r.to_dict(); assert "13812345678" not in str(d); assert d["total_redacted"]>=1
def test_all_claims_approval_gated():
    res=RightsRecoveryAgent().run(load_cn_demo_vouchers())
    assert res.claim_packets and all(p.approval_required and not p.approved for p in res.claim_packets)

import math
from datetime import date
import pytest
from rights_agent.cli import _safe_stem
from rights_agent.models import VoucherRecord
from rights_agent.orchestrator import RightsRecoveryAgent
from rights_agent.parser import records_from_dicts
from rights_agent.tracker import ClaimTracker

def _rec(**kw):
    d=dict(voucher_id="X1",category="ecommerce",provider="JD",item_name="item 13800138000",currency="CNY",paid_amount=1000,event_date="2026-12-28",metadata={"current_price":700,"protection_window_days":30}); d.update(kw); return VoucherRecord(**d)

def test_adversarial_amounts_dates():
    for r in [_rec(paid_amount=float("inf")),_rec(paid_amount=-1),_rec(event_date="bad"),_rec(event_date="2027-06-01"),
              _rec(metadata={"current_price":-500,"protection_window_days":30}),
              _rec(metadata={"current_price":float("nan"),"protection_window_days":30}),
              _rec(event_date="2000-01-01",metadata={"current_price":700,"protection_window_days":999999})]:
        res=RightsRecoveryAgent(as_of=date(2027,1,1)).run([r])
        assert not res.assessments[0].eligible and res.total_recoverable_by_currency=={}

def test_pii_redacted_in_outputs():
    res=RightsRecoveryAgent(as_of=date(2027,1,1)).run([_rec()])
    assert "13800138000" not in res.summary_markdown
    assert all("13800138000" not in p.body_markdown and "13800138000" not in p.subject for p in res.claim_packets)

def test_records_from_dicts_strict():
    for bad in [[{"voucher_id":1}],["x"],[None],[{"voucher_id":"A","category":"ecommerce","provider":"x","item_name":"y","currency":"CNY","paid_amount":True,"event_date":"2026-01-01"}]]:
        with pytest.raises(ValueError): records_from_dicts(bad)

def test_safe_stem_and_approval_gate(tmp_path):
    assert "/" not in _safe_stem("../../tmp/evil") and _safe_stem("../../tmp/evil")=="tmp_evil"
    res=RightsRecoveryAgent(as_of=date(2027,1,1)).run([_rec()])
    t=ClaimTracker(tmp_path/"t.db"); t.upsert_from_packet(res.claim_packets[0],res.assessments[0],today=date(2027,1,1))
    with pytest.raises(PermissionError): t.update_status("X1","sent",today=date(2027,1,1))
    assert t.update_status("X1","sent",today=date(2027,1,1),human_approved=True).status=="sent"

def test_rsi2_zip_traversal_and_none_metadata_and_packet_pii():
    import io, zipfile
    from rights_agent.ui_helpers import build_claims_zip_bytes
    from rights_agent.claims import build_claim_packet
    from rights_agent.rules import evaluate_voucher
    r = VoucherRecord(voucher_id="../../evil", category=" cn_auto_renewal ", provider="某平台 13800138000",
                      item_name="会员 身份证110101199001011234", currency="CNY", paid_amount=298.0,
                      event_date="2026-12-20", metadata={"auto_renewed_without_notice": True, "renewal_amount": 298.0})
    a = evaluate_voucher(r, date(2027, 1, 1))
    assert a.eligible
    pkt = build_claim_packet(r, a)
    assert "13800138000" not in pkt.body_markdown and "110101199001011234" not in pkt.body_markdown
    res = RightsRecoveryAgent(as_of=date(2027, 1, 1)).run([r])
    names = zipfile.ZipFile(io.BytesIO(build_claims_zip_bytes(res))).namelist()
    assert all(".." not in n.split("/") for n in names), names
    r2 = VoucherRecord(voucher_id="Y", category="cn_auto_renewal", provider="x", item_name="y",
                       currency="CNY", paid_amount=10.0, event_date="2026-12-20", metadata=None)
    assert not evaluate_voucher(r2, date(2027, 1, 1)).eligible


def test_parser_recognizes_all_cn_scenarios() -> None:
    from rights_agent.cn_scenarios import PARSER_HINTS, SCENARIOS
    from rights_agent.parser import parse_voucher_text
    assert set(PARSER_HINTS) == set(SCENARIOS)
    for cat, (kws, _trig) in PARSER_HINTS.items():
        for kw in kws:
            rec = parse_voucher_text(f"{kw}\n订单号：TEST123456\n日期：2026-12-20\n实付：100元")
            assert rec.category == cat, (kw, rec.category)
    generic = parse_voucher_text("退款\n押金\n日期：2026-12-20\n实付：100元")
    assert generic.category not in SCENARIOS


def test_cn_scenario_invalid_date_and_amount_do_not_crash() -> None:
    from datetime import date
    from rights_agent.cn_scenarios import evaluate_cn_scenario
    from rights_agent.models import VoucherRecord
    base = dict(voucher_id="X", category="cn_auto_renewal", provider="p",
                item_name="i", currency="CNY", paid_amount=100.0,
                event_date="2026-12-20",
                metadata={"auto_renewed_without_notice": True})
    for bad_date in ("2026-13-40", "not-a-date", "", "2026-02-30", "9999-12-31"):
        a = evaluate_cn_scenario(VoucherRecord(**{**base, "event_date": bad_date}), date(2027, 1, 1))
        assert not a.eligible and a.estimated_recovery == 0.0
    for bad_amt in (float("inf"), float("nan"), -100.0, 0.0, 1e15):
        a = evaluate_cn_scenario(VoucherRecord(**{**base, "paid_amount": bad_amt}), date(2027, 1, 1))
        assert not a.eligible and a.estimated_recovery == 0.0


def test_export_zip_redacts_pii_everywhere() -> None:
    import io, zipfile
    from datetime import date
    from rights_agent.cn_scenarios import load_cn_extended_demo_vouchers
    from rights_agent.orchestrator import RightsRecoveryAgent
    from rights_agent.ui_helpers import build_claims_zip_bytes
    demos = load_cn_extended_demo_vouchers()[:3]
    for r in demos:
        r.provider += " 13800138000 110101199001011234"
    res = RightsRecoveryAgent(as_of=date(2027, 1, 1), language="zh").run(demos)
    z = zipfile.ZipFile(io.BytesIO(build_claims_zip_bytes(res)))
    for name in z.namelist():
        if name.endswith((".md", ".html", ".ics", ".json")):
            content = z.read(name).decode("utf-8", "ignore")
            assert "13800138000" not in content, name
            assert "110101199001011234" not in content, name


def test_redact_spaced_phone_and_email_after_chinese() -> None:
    from rights_agent.privacy import redact_pii
    assert "138 0013 8000" not in redact_pii("手机138 0013 8000").redacted_text
    assert "138-0013-8000" not in redact_pii("手机138-0013-8000").redacted_text
    assert "a@b.com" not in redact_pii("邮箱a@b.com").redacted_text
    # order numbers stay readable (claim identifiers)
    assert "5127488355175029838" in redact_pii("订单号5127488355175029838").redacted_text


def test_records_from_dicts_rejects_nan_and_empty_fields() -> None:
    import pytest
    from rights_agent.parser import records_from_dicts
    base = {"voucher_id": "A", "category": "cn_auto_renewal", "provider": "p",
            "item_name": "i", "paid_amount": 100, "event_date": "2026-12-20"}
    with pytest.raises(ValueError):
        records_from_dicts([{**base, "paid_amount": float("nan")}])
    with pytest.raises(ValueError):
        records_from_dicts([{**base, "category": None}])


def test_ics_escape_carriage_return() -> None:
    from rights_agent.calendar_export import _escape_ics
    assert "\r" not in _escape_ics("a\rb\r\nc\nd")
