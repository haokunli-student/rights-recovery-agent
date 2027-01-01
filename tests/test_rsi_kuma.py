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
