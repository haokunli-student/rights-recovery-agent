"""Multi-format order-export ingestion (formats found via agent-reach public
synthetic datasets: fictional bank CSV, sales-order CSV, CN invoice samples).
Samples here are constructed equivalents, not downloaded files."""
import io, zipfile
from rights_agent.ui_helpers import parse_uploaded_file_bytes as P

def test_bank_statement_csv_skips_income_and_opening():
    rs = P("bank.csv", b"Date,Description,Amount,Balance\n2026-10-01,Opening Balance,,2850.00\n2026-10-03,GROCERY,-84.20,2765.80\n2026-10-05,PAYROLL,2450.00,5215.80\n")
    assert len(rs) == 1 and rs[0].paid_amount == 84.20 and rs[0].event_date == "2026-10-03"

def test_cn_order_csv_gbk():
    cn = "订单号,下单时间,店铺,商品名称,实付款\n5127488355175029838,2027-01-01 03:29,淘宝小禾服务站,会员自动续费月卡,25.00\n"
    rs = P("taobao.csv", cn.encode("gbk"))
    assert rs[0].paid_amount == 25.0 and rs[0].currency == "CNY" and rs[0].voucher_id.endswith("9838")

def test_xlsx_zero_dep():
    shared = '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>订单号</t></si><si><t>日期</t></si><si><t>商品</t></si><si><t>实付款</t></si><si><t>A100</t></si><si><t>2027-01-01</t></si><si><t>外卖订单</t></si></sst>'
    sheet = '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c></row><row><c r="A2" t="s"><v>4</v></c><c r="B2" t="s"><v>5</v></c><c r="C2" t="s"><v>6</v></c><c r="D2"><v>88.5</v></c></row></sheetData></worksheet>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", shared); z.writestr("xl/worksheets/sheet1.xml", sheet)
    rs = P("orders.xlsx", buf.getvalue())
    assert rs[0].paid_amount == 88.5 and rs[0].currency == "CNY"

def test_xml_html_eml():
    assert P("o.xml", "<order><shop>京东自营</shop><item>酒店取消</item><total>¥688.00</total><date>2027-01-01</date></order>".encode())[0].paid_amount == 688.0
    assert P("m.html", "<body><p>机票行程单 实付：¥1,280.00 2027-01-01</p><script>x</script></body>".encode())[0].paid_amount == 1280.0
    assert P("m.eml", b"Subject: order\nContent-Type: text/plain; charset=utf-8\n\nAmazon total $59.99 paid 2027-01-01\n")[0].paid_amount == 59.99
