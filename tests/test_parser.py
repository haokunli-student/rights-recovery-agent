
def test_german_invoice_amount_and_date():
    from rights_agent.parser import parse_voucher_text
    r=parse_voucher_text("Rechnung\nDatum: 01.12.2026\nGesamtbetrag\n2.548,54 €")
    assert r.paid_amount==2548.54 and r.currency=="EUR" and r.event_date=="2026-12-01"

def test_label_json(tmp_path):
    import json
    from rights_agent.parser import load_vouchers_from_path
    p=tmp_path/"x.json"; p.write_text(json.dumps({"fields":{"supplier_name":{"text":"Nordlicht UG"},"invoice_number":{"text":"RG1"},"invoice_date":{"text":"01.08.2024"},"gross_total":{"text":"2.548,54"}},"totals":{"gross":2548.54},"currency":"EUR"}))
    r=load_vouchers_from_path(p)[0]
    assert r.provider=="Nordlicht UG" and r.paid_amount==2548.54 and r.voucher_id=="RG1"
