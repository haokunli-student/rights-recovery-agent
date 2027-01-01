"""Regression tests from public synthetic sample formats (agent-reach round 2).

Texts are constructed equivalents, not downloaded sample files:
CN VAT invoice, US/DE/UK receipts, Polish sales CSV, Arabic bench CSV.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rights_agent.parser import parse_voucher_text, records_from_csv_text


def test_cn_vat_invoice_pdf_text():
    text = ("增值税专用发票\n发票代码：021002600111\n发票号码：38472615\n"
            "开票日期：2026-11-03\n购买方名称：示例科技有限公司\n"
            "销售方名称：示例商贸有限公司\n项目名称：*电子设备*笔记本电脑支架\n"
            "金额（不含税）：3200.00\n税率：13%\n税额：416.00\n价税合计：3616.00")
    r = parse_voucher_text(text)
    assert r.currency == "CNY"
    assert r.paid_amount == 3616.00
    assert r.event_date == "2026-11-03"
    assert r.provider == "示例商贸有限公司"
    assert r.item_name == "笔记本电脑支架"


def test_us_receipt_total_next_line_not_rail():
    text = ("ROSSI'S HARDWARE\n08/03/2026\nCROCS KIDS\n$49.99\nSOLIMO\n$2.99\n"
            "SUBTOTAL\n$68.53\nTAX\n$3.52\nTOTAL\n$72.05\nMASTERCARD\n$72.05")
    r = parse_voucher_text(text)
    assert r.category != "rail"  # MASTERCARD contains 'ter'
    assert r.paid_amount == 72.05  # TOTAL, not first item / subtotal
    assert r.currency == "USD"
    assert r.event_date == "2026-08-03"  # USD receipt m/d/Y


def test_de_receipt_total_eur():
    text = "WEBER'S SUPERMARKET\n24.06.2024\nITEM A\n3,49 EUR\nITEM B\n7,99\nEUR\nTOTAL\n11,48\nEUR\nCASH\n15,00 EUR"
    r = parse_voucher_text(text)
    assert r.paid_amount == 11.48
    assert r.currency == "EUR"
    assert r.event_date == "2024-06-24"


def test_uk_receipt_slash_date_dmy():
    text = "ALLTOOETOOLS DELI\n23/11/2022\nACCESSORY\n8.97\nTOTAL\n20.92\nINCL VAT 20%"
    r = parse_voucher_text(text)
    assert r.paid_amount == 20.92
    assert r.event_date == "2022-11-23"


def test_polish_sales_csv_quantity_and_pln():
    csv_text = ("data,nr_zamowienia,produkt,kategoria,ilosc,cena_jednostkowa,miasto,metoda_platnosci\n"
                "2026-01-03,ZAM-1001,Kubek ceramiczny,Dom,2,29.99,Krakow,Karta\n"
                "2026-01-04,ZAM-1002,Sluchawki,Elektronika,1,199.00,Warszawa,BLIK")
    recs = records_from_csv_text(csv_text, "PL")
    assert recs[0].paid_amount == 59.98  # 2 x unit price
    assert recs[0].currency == "PLN"
    assert recs[0].item_name == "Kubek ceramiczny"
    assert recs[1].paid_amount == 199.00


def test_text_column_table_fallback():
    csv_text = ('sample_id,currency,input_text_ar_en\n'
                'INV-1,SAR,"Tax Invoice #2026001 Total 201.83 SAR"')
    recs = records_from_csv_text(csv_text, "AR")
    assert len(recs) == 1
    assert recs[0].currency == "SAR"
    assert recs[0].paid_amount == 201.83


def test_arabic_invoice_total_label():
    text = ("فاتورة ضريبية | Tax Invoice #2026001\nالتاريخ: 2026-12-02\n"
            "الصافي قبل الضريبة: 175.50 SAR | ضريبة القيمة المضافة (15%): 26.33 SAR | "
            "الإجمالي المستحق: 201.83 SAR")
    r = parse_voucher_text(text)
    assert r.paid_amount == 201.83
    assert r.event_date == "2026-12-02"


def test_bank_statement_credits_skipped():
    csv_text = ("Date,Description,Amount,Balance\n"
                "2026-10-01,Opening Balance,,2850.00\n"
                "2026-10-03,GROCERY MARKET,-84.20,2765.80\n"
                "2026-10-05,STUDIO PAYROLL,2450.00,5215.80\n"
                "2026-10-21,FREELANCE INVOICE #104,420.00,3998.15\n"
                "2026-10-27,CORNER PHARMACY,-31.40,3966.75")
    recs = records_from_csv_text(csv_text, "BANK")
    assert [r.paid_amount for r in recs] == [84.20, 31.40]
