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
