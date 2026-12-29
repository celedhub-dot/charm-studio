"""All that is on a label, its codes scanned with every login, and packets: dispatched, return / RTO, pending for dispatch.
Made-up names and numbers.

    cd backend
    .venv/Scripts/python.exe tests/test_packets.py
"""
import asyncio
import csv
import io
import os
import secrets
import sys
from datetime import timedelta
from pathlib import Path

import asyncpg
import pymupdf
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
SCHEMA = "charm_test_packets"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123", "RESET_PASSWORD": "",
                   "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "", "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "",
                   "NAME_READ_START_SECONDS": "9999"})
import label_full  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def code(said, kind="DATAMATRIX"):
    m = pymupdf.mupdf
    return pymupdf.Pixmap(m.fz_new_barcode_pixmap(getattr(m, f"FZ_BARCODE_{kind}"), said, 139, 0, 0, 0))


def pages(*labels):
    """A PDF: each label is its text and its square codes as pictures."""
    doc = pymupdf.open()
    for text, *squares in labels:
        page = doc.new_page(width=595, height=842)
        for i, line in enumerate(text.splitlines()):
            page.insert_text((30, 30 + i * 11), line, fontsize=7)
        for i, said in enumerate(squares):
            page.insert_image(pymupdf.Rect(400, 60 + i * 110, 490, 150 + i * 110), pixmap=code(said, "QRCODE" if said.startswith("upi") else "DATAMATRIX"))
    return doc.tobytes()


F1, F2, F3, M1 = "OD400000000000000001", "OD400000000000000002", "OD400000000000000003", "346000000000000001_1"
SQUARE, PAY = "2|\\MD-0000000000000001|O|TST/TST|S|E|TST|E|S|F", f"upi://pay?cu=INR&pa=test@bank&tr={F1}&invoiceNo=TEST00000001&InvoiceDate=2026-12-26T10:00:00&invoiceValue=163.000&transactionMethod=COD&gstBrkUp=CGST:0.0|IGST:24.86"
FLIPKART = """Use Transparent Packaging
B2
E-Kart Logistics
{order} COD
Ordered through
HBD: 26 - 12
CPD: 02 - 01
(N) TST/ABC
AWB No. {code}
{more}Shipping/Customer address:
Name: Test Buyer,
2 Test Road
Kolkata - 700001, IN-WB
Sold By:{shop}, 1 Test Road
SKU ID | Description
1 Test-Wallet | CELED Test Wallet
Printed at 0926 hrs, 26/12/26"""
MEESHO = """Customer Address
Test Buyer
1 Test Road
Test Town, Delhi, 110001
If undelivered, return to:
Meestuffs
Test Lane
Check the payable amount on the app
Valmo Pickup 26/12
TST-R1
N1/ABC
VL0000000000001
Product Details
SKU
Size
Qty
Color
Order No.
TestSku1
Free Size
1
Black
346000000000000001_1
TAX INVOICE
Original For Recipient
BILL TO / SHIP TO
Test Buyer - 1 Test Road, Test Town, Delhi, 110001, Place of Supply: Delhi
Sold by : Meestuffs, Test Lane
GSTIN - 00ABCDE0000A1ZI
Purchase Order No.
346000000000000001
Invoice No.
tst0000001
Order Date
25.12.2026
Invoice Date
26.12.2026
Description
Test Pen
960810
1
Rs.123.03
Rs.28.00
Rs.80.53
IGST @18.0%
Rs.14.50
Rs.95.03
Total
Rs.14.50
Rs.95.03"""

print("What is on a label")
doc = pymupdf.open("pdf", pages((FLIPKART.format(order=F1, code="FMPP0000000001", shop="CELED HUB", more="AWB No. SF0000000001F\n"), SQUARE, PAY), (MEESHO,)))
seen = {}
got = label_full.codes_of(doc[0], doc[0].get_text(), seen)
check(got == ["FMPP0000000001", "SF0000000001F", SQUARE, PAY], "both tracking numbers, the square code and the payment QR code", got)
d = label_full.details(doc[0].get_text(), got)
check([d.get(k) for k in ("Courier", "Hand over by", "Delivery promised by", "Invoice number", "Invoice date", "Tax", "Total price", "Payment method", "Printed at")]
      == ["E-Kart Logistics", "26 - 12", "02 - 01", "TEST00000001", "26-12-2026", "IGST Rs 24.86", "163.000", "Cod", "0926 hrs, 26/12/26"], "Flipkart: courier, dates, invoice, tax", d)
d = label_full.details(doc[1].get_text())
check([d.get(k) for k in ("Courier", "Hand over by", "Size", "Colour on label", "Purchase order number", "Invoice number", "Order date and time", "HSN", "Gross amount",
                          "Discount", "Taxable value", "Total price", "Place of supply", "GSTIN")]
      == ["Valmo", "26/12", "Free Size", "Black", "346000000000000001", "tst0000001", "25.12.2026", "960810", "123.03", "28.00", "80.53", "95.03", "Delhi", "00ABCDE0000A1ZI"],
      "Meesho: courier, size, colour, invoice, amounts", d)
check(label_full.details("") == {} and label_full.details("Product Details") == {}, "nothing is guessed")
p = label_full.pieces(SQUARE.lower())
check(SQUARE in p and "MD-0000000000000001" in p and "0000000000000001" in p and "TST/TST" not in p, "a square code is found by all of it or by its number", p)
check("00ABCDE0000A1ZI" not in label_full.pieces("gstIn=00ABCDE0000A1ZI&d=2026-12-26T10:00:00") and not [x for x in label_full.pieces(PAY) if x.startswith("2026-")], "never by a date or a tax number that every label has")


async def on_db(sql, *args):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


drop = f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'
asyncio.run(on_db(drop))
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from order_ids import shop_today  # noqa: E402


def sql(text, *args):
    return asyncio.run(on_db(text.replace("~", f'"{SCHEMA}".'), *args))


try:
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        owner = c.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"}, json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        # the staff login as the shop has it: the Dashboard page is off, Scan to Chat is on
        c.portal.call(server.db().execute, "UPDATE employee_access SET enabled=true, permissions='{customers,chats,labels,products,dashboard}', hidden='{dashboard}'")
        c.portal.call(server.db().execute, "INSERT INTO developer_access (email) VALUES ('dev@x.test')")
        server.DEVELOPER.update(enabled=True, version=1, hidden=None)
        staff = server.make_token(employee=c.portal.call(server.db().fetchrow, "SELECT * FROM employee_access"))["token"]
        dev = server.make_token(developer=True)["token"]
        logins = {"owner": owner, "developer": dev, "staff": staff}

        def do(method, url, who=staff, **k):
            return c.request(method, "/api" + url, headers={"Authorization": f"Bearer {who}"}, **k)

        upload = lambda data, who=staff: do("POST", "/pdf/analyze", who, files={"file": ("test.pdf", data, "application/pdf")})  # noqa: E731
        sql("INSERT INTO ~wa_contacts (number_label, customer_phone, name, last_preview) VALUES ('Test Shop','910000000001','Test WA','Hello')")
        sql(f"INSERT INTO ~wa_messages (id, number_label, customer_phone, direction, body) VALUES ('m1','Test Shop','910000000001','in','my order {F1}')")

        print("Labels from before are completed")
        sql(f"INSERT INTO ~label_record (order_key, code, order_id, channel, shop, buyer, sku, title, first_seen) VALUES ('{F1}','FMPP0000000001','{F1}','flipkart','celed','Test Buyer','Test-Wallet','Wallet', now() - interval '3 days')")
        r = do("POST", "/label-scans", json={"code": SQUARE})
        check(r.status_code == 404 and "long barcode" in r.json()["detail"], "a square code that isn't saved: what to do instead", r.text)
        r = do("GET", "/label-record/full", params={"key": F1, "code": "FMPP0000000001"}).json()
        check(r == {"saved": False, "codes": ["FMPP0000000001"], "details": {}, "text": "", "picture": ""}, "only its number is known", r)
        label = (FLIPKART.format(order=F1, code="FMPP0000000001", shop="CELED HUB", more="AWB No. SF0000000001F\n"), SQUARE, PAY)
        r = upload(pages(label, (FLIPKART.format(order=F2, code="FMPP0000000002", shop="CELED HUB", more=""), SQUARE.replace("01|O", "02|O")), (MEESHO,)))
        check(r.status_code == 200, "the PDF uploaded again", r.text[:300])

        print("Any code, any login")
        for who, token in logins.items():
            for name, said in (("the long barcode", "FMPP0000000001"), ("the barcode of the second courier", "SF0000000001F"), ("the square code", SQUARE), ("the payment QR code", PAY),
                               ("a scanner that types other signs", SQUARE.replace("|", "~").replace("\\", "#").lower()), ("the order ID", F1)):
                r = do("POST", "/label-scans", token, json={"code": said})
                check(r.status_code == 200 and (r.json()["chat"] or {}).get("phone") == "910000000001" and r.json()["scanned"] == "FMPP0000000001", f"{who}: {name} opens the chat", r.text[:300])
        check(len(do("GET", "/label-scans").json()["scans"]) == 1, "it is one label, listed once")
        check(do("POST", "/label-scans", json={"code": SQUARE.replace("01|O", "02|O")}).json()["scanned"] == "FMPP0000000002", "another label's square code opens that label")

        print("Label database")
        for who, token in logins.items():
            r = do("GET", "/label-record/full", token, params={"key": F1, "code": "FMPP0000000001"})
            check(r.status_code == 200 and r.json()["saved"] and SQUARE in r.json()["codes"] and r.json()["details"]["Invoice number"] == "TEST00000001"
                  and "Kolkata - 700001" in r.json()["text"], f"{who}: all details of a label", r.text[:300])
        check(do("GET", "/label-record/full", params={"key": "x"}).status_code == 404 and c.get("/api/label-record/full", params={"key": F1}).status_code == 401, "an unknown label; only after login")
        ids = lambda q: [x["order_id"] for x in do("GET", "/label-record", params={"q": q}).json()["labels"]]  # noqa: E731
        check(ids("tst0000001") == [M1] and ids("MD-0000000000000002") == [F2] and ids("E-Kart") and ids("FMPP0000000002") == [F2], "the search finds an invoice number, a square code, a courier")
        rows = {r["Order ID"]: r for r in csv.DictReader(io.StringIO(do("GET", "/label-record/export.csv", owner).content.decode("utf-8-sig")))}
        check(rows[F1]["Invoice number"] == "TEST00000001" and rows[F1]["Courier"] == "E-Kart Logistics" and "MD-0000000000000001" in rows[F1]["All barcodes and square codes"]
              and rows[M1]["Total price"] == "95.03" and rows[M1]["Size"] == "Free Size", "the CSV has the details and the codes", rows)
        picture = pymupdf.open()
        picture.new_page(width=595, height=842).insert_image(pymupdf.Rect(100, 40, 500, 150), pixmap=code("360000000001", "CODE128"))
        check(upload(picture.tobytes()).status_code == 200 and sql("SELECT count(*) AS n FROM ~label_full WHERE picture IS NOT NULL")[0]["n"] == 1, "a label without text is kept as a picture")

        print("Packets")
        today = shop_today()
        spot = lambda d, shop, market, who=staff: next(x for x in do("GET", "/packets/counts", who).json()["days"] if x["date"] == d.isoformat())["shop_markets"][shop][market]  # noqa: E731
        scan = lambda said, kind="sent", who=staff, **k: do("POST", "/packets", who, json={"code": said, "kind": kind, **k})  # noqa: E731
        first = do("GET", "/packets/counts").json()
        check(first["start"] == "" and len(first["days"]) == 7 and spot(today, "celed", "flipkart") == {"labels": 1, "pending": 0, "sent": 0, "rto": 0, "return": 0, "back": 0},
              "nothing is pending before the first packet is scanned", first)
        for who, token in logins.items():
            check(do("GET", "/packets/counts", token).status_code == 200 and do("GET", "/packets/pending", token).status_code == 200, f"{who} sees the numbers")
        r = scan(SQUARE).json()
        check((r["scanned"], r["result"], r["kind"], r["label"]["order_id"], r["shop"], r["channel"]) == ("FMPP0000000001", "new", "sent", F1, "celed", "flipkart") and "address" not in r["label"],
              "a packet scanned out by its square code", r)
        check(scan("FMPP0000000001").json()["result"] == "twice" and spot(today, "celed", "flipkart")["sent"] == 1, "scanned twice, it counts once")
        check(spot(today, "celed", "flipkart")["pending"] == 1 and spot(today, "meestuffs", "meesho") == {"labels": 1, "pending": 1, "sent": 0, "rto": 0, "return": 0, "back": 0},
              "now the other labels of today are pending", do("GET", "/packets/counts").json()["days"][-1])
        check(spot(today - timedelta(days=3), "celed", "flipkart") == {"labels": 1, "pending": 0, "sent": 0, "rto": 0, "return": 0, "back": 0}, "a label of 3 days ago stays on its own day")
        r = do("GET", "/packets/pending", params={"shop": "celed", "market": "flipkart", "day": today.isoformat()}).json()
        check(r["total"] == 1 and r["labels"][0]["order_id"] == F2 and r["labels"][0]["key"] == F2 and "address" not in r["labels"][0], "the labels behind the number", r)
        check(do("GET", "/packets/pending", params={"day": "x"}).status_code == 400 and do("GET", "/packets/pending", params={"shop": "x"}).status_code == 422, "wrong filters are refused")
        check(scan("FMPP0000000002", "cancelled").json()["kind"] == "cancelled" and spot(today, "celed", "flipkart")["pending"] == 0 and spot(today, "celed", "flipkart")["sent"] == 1, "a cancelled order leaves the list and is not counted as dispatched")
        check(scan("FMPP0000000002").json()["result"] == "changed" and spot(today, "celed", "flipkart")["sent"] == 2, "it went out all the same")
        check(scan("FMPP0000000002", "cancelled").status_code == 409, "a dispatched packet can't be marked as not going out")
        check(scan("SF0000000001F", "rto").json()["way"] == "back" and scan("FMPP0000000001", "return").json()["result"] == "changed", "RTO, corrected to return")
        check(spot(today, "celed", "flipkart")["return"] == 1 and spot(today, "celed", "flipkart")["rto"] == 0 and spot(today, "celed", "flipkart")["sent"] == 2, "a packet that came back is still counted as dispatched")
        r = scan("ZZ0000000009").json()
        check(r["label"] is None and r["shop"] == "" and spot(today, "unknown", "unknown")["sent"] == 1, "a packet without a label here", r)
        r = scan("ZZ0000000009", shop="meestuffs", channel="flipkart").json()
        check(r["shop"] == "meestuffs" and spot(today, "meestuffs", "flipkart")["sent"] == 1 and spot(today, "unknown", "unknown")["sent"] == 0, "the team says whose it is", r)
        check([p["scanned"] for p in do("GET", "/packets").json()["packets"]].count("FMPP0000000001") == 2 and len(do("GET", "/packets").json()["packets"]) == 4, "today's scans, out and back")
        check(scan("abc").status_code == 404 and scan("2|\\MD-0000000000000077|O").status_code == 404 and scan("x", "odd").status_code == 422, "what is no packet is refused")
        do("DELETE", "/packets", params={"code": "ZZ0000000009", "way": "out"})
        check(spot(today, "meestuffs", "flipkart")["sent"] == 0, "a wrong scan is taken back")

        print("Scans from the Business OS")
        share = lambda rows: do("POST", "/business-os/share", owner, json={"packets": rows})  # noqa: E731
        old = today - timedelta(days=2)
        check(share([["FMPP0000000001", "sent", "flipkart", old.isoformat()], ["vl0000000000001", "sent", "meesho", old.isoformat()], [M1, "back", "meesho", today.isoformat()],
                     ["FMPP0000000050", "sent", "flipkart", "no date"], ["FMPP0000000051", "sent", "flipkart", (today + timedelta(days=2)).isoformat()], ["FMPP0000000052", "odd", "flipkart", old.isoformat()]]).status_code == 200, "taken")
        check(spot(today, "celed", "flipkart")["sent"] == 2 and spot(old, "celed", "flipkart")["sent"] == 0, "a packet scanned in both apps counts once")
        check(spot(old, "meestuffs", "meesho")["sent"] == 1 and spot(today, "meestuffs", "meesho") == {"labels": 1, "pending": 0, "sent": 0, "rto": 0, "return": 0, "back": 1}, "scanned there only: dispatched, and came back", spot(today, "meestuffs", "meesho"))
        share([[M1, "sent", "meesho", today.isoformat()]])
        check(spot(today, "meestuffs", "meesho")["sent"] == 0 and spot(old, "meestuffs", "meesho")["sent"] == 1, "the same packet named by its order ID counts once")
        check(sql("SELECT count(*) AS n FROM ~packet_scans WHERE code LIKE 'FMPP000000005%'")[0]["n"] == 0, "a scan without a real day or kind is left out")
        share([[M1, "rto", "meesho", today.isoformat()]])
        check(spot(today, "meestuffs", "meesho")["rto"] == 1 and spot(today, "meestuffs", "meesho")["back"] == 0, "the OS tells later that it was RTO")
        check(do("GET", "/packets/counts").json()["start"] == old.isoformat(), "pending counts from the first dispatched packet on")

        print("Access")
        for method, url, k in (("GET", "/packets/counts", {}), ("GET", "/packets", {}), ("GET", "/packets/pending", {}), ("POST", "/packets", {"json": {"code": "x", "kind": "sent"}}),
                               ("DELETE", "/packets", {"params": {"code": "x", "way": "out"}})):
            check(c.request(method, "/api" + url, **k).status_code == 401, f"{method} {url} only after login")
        check(server.employees.refused("packet_counts", {"scan", "dashboard"}) and not server.employees.refused("packet_counts", {"dashboard"}) and server.employees.refused("packet_list", {"scan"}),
              "off when both pages are switched off")
finally:
    asyncio.run(on_db(drop))
print(f"\nAll {passed} checks passed.")
