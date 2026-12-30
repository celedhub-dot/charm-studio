"""Labels uploaded in Label Studio are sent to the Business OS once each. Made-up names and numbers, and a stand-in Business OS.

    cd backend
    .venv/Scripts/python.exe tests/test_label_sync.py
"""
import asyncio
import base64
import io
import json
import os
import re
import secrets
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
SCHEMA = "charm_test_label_sync"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "", "AI_PROVIDER": "anthropic", "OCR_URL": "",
                   "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


async def on_db(sql, *args):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


asyncio.run(on_db(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))

import label_sync as S  # noqa: E402
import pymupdf  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


MEESHO = """Customer Address
Test Buyer
1 Test Road
Test Town, Delhi, 110001
If undelivered, return to:
CELED HUB
Test Lane
Prepaid: Do not collect cash
Valmo
SP1
{code}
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
{order}
TAX INVOICE"""
FLIPKART = """{order} COD
AWB No. {code}
Shipping/Customer address:
Name: Second Buyer,
2 Test Road
Kolkata - 700001, IN-WB
Not for resale.
Sold By:CELED HUB, 1 Test Road
1 Test-Wallet | CELED Test Wallet
Printed at 0926 hrs, 26/12/26"""

print("What a label says")
M1, M2, F1 = "346000000000000001_1", "346000000000000002_1", "OD400000000000000001"
check(S.tracking_of(MEESHO.format(code="VL0000000000001", order=M1)) == "VL0000000000001", "Meesho: the number above Product Details")
check(S.tracking_of(MEESHO.format(code="1490000000000001", order=M1)) == "1490000000000001", "Meesho: a number of digits only")
check(S.tracking_of(MEESHO.format(code="Pickup", order=M1)) == "", "no number: nothing is guessed (a PIN code isn't one)")
check(S.tracking_of(FLIPKART.format(code="FMPP0000000001", order=F1)) == "FMPP0000000001", "Flipkart")
check(S.tracking_of("Tracking ID: 123456789012") == "123456789012" and S.tracking_of("tracking details below") == "", "other couriers")
check(S.order_of(["123456789012"], "Order 403-1234567-1234567", "") == "403-1234567-1234567", "Amazon order number")
check(S.order_of(["1490000000000001"], "", "1490000000000001") == "", "a tracking number is never an order number")
check([S.market_of("", "403-1234567-1234567"), S.market_of("", F1), S.market_of("", M1), S.market_of("", "")] == ["amazon", "flipkart", "meesho", ""], "marketplace")
check(S.custom_text([{"product_name": "Asha", "charm": "Heart"}, {"product_name": "Asha", "charm": "Heart"}, {"product_name": "", "charm": ""}]) == "Asha, Charm: Heart", "name and charm once")


def label_pdf(*texts):
    doc = pymupdf.open()
    for t in texts:
        page = doc.new_page(width=595, height=842)
        for i, ln in enumerate(t.splitlines()):
            page.insert_text((30, 30 + i * 14), ln, fontsize=9)
    return doc.tobytes()

check(S.long_sku("SKU ID | Description\nQTY\n1 Test Clutch, cover & Keychain\nCombo | Test Artificial\n1\nFMPP0000000001") == "Test Clutch, cover & Keychain Combo"
      and S.long_sku(FLIPKART) == "", "a long Flipkart SKU over two lines")

AMAZON = """Tax Invoice/Bill of Supply/Cash Memo
*ASSPL-Amazon Seller Services Pvt. Ltd.
Page 1 of 1
Order Number: {order}
Invoice Number : IN-1
Order Date: 24.12.2026
Sl.
No Description
Tax
Amount
Total
Amount
1 CELED Test Cover for Unisex|
Travel Accessories Green | B0TEST0001 ( Test-Cover 1-6 )
HSN:42023120
₹211.86 1 ₹211.86 9% CGST ₹19.07 ₹250.00
9% SGST ₹19.07
2 CELED Test Pen | B0TEST0002 ( Test-Pen )
HSN:42023120
₹100.00 2 ₹200.00 18% IGST ₹36.00 ₹236.00
TOTAL:
Mode of Payment:
{pay}
Sold By :
TEST OWNER
GST Registration No: 09EUGPR1116A1ZY
Billing Address :
Test Company
1 Test Road
KANPUR, UTTAR PRADESH, 208001
IN
Shipping Address :
Test Company
Third Buyer
3 Test Road, Block C
GHAZIABAD, UTTAR PRADESH, 201009
IN
State/UT Code: 09"""
A1 = "403-0000001-0000001"
a = S.amazon_invoice(AMAZON.format(order=A1, pay="UPI"))
check([a["order_id"], a["asin"], a["sku"], a["qty"], a["shop"], a["pay"], a["order_day"]] == [A1, "B0TEST0001", "Test-Cover 1-6", 3, "celed", "prepaid", "2026-12-24"], "Amazon invoice", a)
check(a["title"] == "CELED Test Cover for Unisex| Travel Accessories Green + CELED Test Pen", "with the names of its products", a["title"])
check([a["buyer"], a["address"], a["city"], a["state"], a["pincode"]] == ["Third Buyer", "3 Test Road, Block C", "GHAZIABAD", "UTTAR PRADESH", "201009"], "and the delivery address", a)
check(S.amazon_invoice(AMAZON.format(order=A1, pay="Cash on Delivery"))["pay"] == "cod" and S.amazon_invoice(MEESHO.format(code="VL0000000000001", order=M1)) == {}, "COD; a Meesho page is no Amazon invoice")


def amazon_pdf(*labels):
    """As Amazon makes them: a page that is only a picture, then its invoice."""
    doc = pymupdf.open()
    for code, order in labels:
        page = doc.new_page(width=595, height=842)
        if code:
            bars = pymupdf.mupdf.fz_new_barcode_pixmap(pymupdf.mupdf.FZ_BARCODE_CODE128, code, 300, 0, 1, 0)
            page.insert_image(pymupdf.Rect(60, 60, 300, 150), pixmap=pymupdf.Pixmap(bars), keep_proportion=False)
        if order:
            doc.new_page(width=595, height=842).insert_htmlbox(pymupdf.Rect(20, 20, 575, 822), "<br>".join(AMAZON.format(order=order, pay="UPI").splitlines()))
    return doc.tobytes()


class Fake(BaseHTTPRequestHandler):
    got, answer, photos, skus = [], 200, {}, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        code = 401 if self.headers["authorization"] != "Bearer label_test" else Fake.answer
        if self.path != "/api/labelsin":  # packet scans and SKU items: test_os_exchange.py looks at these
            body, code = {}, 401 if Fake.old else 200
            out = b'{"error":"Please sign in."}' if Fake.old else b'{"saved":0,"twice":0,"refused":[],"packets":[],"gone":[],"news":0}'
        else:
            if code == 200:
                Fake.got.append(body)
            out = json.dumps({"saved": len(body["rows"]) - 1, "twice": 1} if code == 200 else {"error": "x"}).encode()
        self.send_response(code)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    asked, old = [], False

    def do_GET(self):
        Fake.asked.append(self.path)
        ok = self.headers["authorization"] == "Bearer label_test"
        out = json.dumps({"photos": Fake.photos, "skus": Fake.skus, "codes": [["meesho", OLD, "VL9000000000077"]]}).encode() if self.path == "/api/labelshare" else PNG
        if Fake.old:  # it answers a question it doesn't know like a visitor's
            ok, out = False, b'{"error":"Please sign in."}'
        self.send_response(200 if ok else 401)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *_):
        pass


PNG, PIC, OLD = b"\x89PNG made-up", "a" * 24 + ".png", "346000000000000077_1"
F2 = "OD900000000000000009"
fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=fake.serve_forever, daemon=True).start()
SITE = f"http://127.0.0.1:{fake.server_port}"


def until(cond, what):
    for _ in range(100):
        if cond():
            return
        time.sleep(0.1)
    raise AssertionError(f"FAILED: waited for {what}")


server.SHARE_LOOK_S = server.EXCHANGE_LOOK_S = 9999  # here the questions are asked by the test
with TestClient(server.app) as client:
    tok = client.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
    tok = client.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                      json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
    head = {"Authorization": f"Bearer {tok}"}
    data = label_pdf(MEESHO.format(code="VL0000000000001", order=M1), FLIPKART.format(code="FMPP0000000001", order=F1) + "\nAWB No. SF0000000001F", "Nothing to read here")
    up = lambda path: client.post(f"/api/pdf/{path}", headers=head, files={"file": ("day.pdf", io.BytesIO(data), "application/pdf")})  # noqa: E731
    box = lambda i: client.get(f"/api/pdf/saved/{i}", headers=head).json()  # noqa: E731
    rows = lambda: asyncio.run(on_db(f'SELECT * FROM "{SCHEMA}".label_outbox'))  # noqa: E731

    print("Not connected")
    r = client.post("/api/orders", headers=head, json={"order_id": M1, "product_name": "Asha", "charm": "Heart"})
    check(r.status_code == 200, "an order is saved", r.text)
    r = up("analyze")
    check(r.status_code == 200 and r.json()["saved_id"] == "" and not rows(), "Label Studio works as before, and nothing is kept")
    check(up("annotate").status_code == 200, "printing too")

    print("Connecting")
    link = lambda **b: client.post("/api/business-os", headers=head, json={"url": SITE, "key": "label_test", "history": True, **b})  # noqa: E731
    check(client.post("/api/business-os", json={"url": SITE, "key": "label_test"}).status_code == 401, "only after login")
    check(link(url="http://example.com").status_code == 400 and link(key="x").status_code == 400, "a wrong address or key is refused")
    check(link().status_code == 200, "connected")
    until(lambda: Fake.got, "the labels from before")
    old = Fake.got[0]
    check(old["history"] and {x["order_id"] for x in old["rows"]} == {M1, F1} and not any(x.get("pdf") for x in old["rows"]), "earlier labels come with their details", old)
    check(next(x for x in old["rows"] if x["order_id"] == M1)["custom"] == "Asha, Charm: Heart", "and their name and charm")
    saved = asyncio.run(on_db(f"SELECT value::text AS v FROM \"{SCHEMA}\".app_settings WHERE key = 'business_os'"))[0]["v"]
    check("label_test" not in saved, "the key is stored encrypted")

    print("An upload")
    Fake.got.clear()
    i = up("analyze").json()["saved_id"]
    until(lambda: box(i)["done"], "the upload to be sent")
    m, f, n = next(g for g in Fake.got if g["batch"] == i)["rows"]  # connecting sends two messages of older labels: the second may come only now
    check([m["order_id"], m["code"], m["channel"], m["shop"], m["pay"], m["custom"], m["page"]] == [M1, "VL0000000000001", "meesho", "celed", "prepaid", "Asha, Charm: Heart", 1], "the Meesho label", m)
    check([f["order_id"], f["code"], f["channel"], f["pay"], f["buyer"], f["sku"]] == [F1, "FMPP0000000001", "flipkart", "cod", "Second Buyer", "Test-Wallet"], "the Flipkart label", f)
    check(m["also"] == ["0000000000001"] and f["also"] == ["SF0000000001F"], "a parcel that another courier takes: its second barcode too", (m["also"], f["also"]))
    check(n["order_id"] == "" and n["code"] == "" and len(n["mark"]) == 64 and m["mark"] == "", "an unreadable label is told apart by its page")
    one = pymupdf.open(stream=base64.b64decode(f["pdf"]), filetype="pdf")
    check(one.page_count == 1 and F1 in one[0].get_text() and M1 not in one[0].get_text(), "each label brings only its own page")
    check(box(i) == {"done": True, "waiting": False, "refused": False, "saved": 2, "twice": 1}, "Label Studio shows what was saved and what was there", box(i))
    check(all(r["pdf"] is None and r["rows"] == "[]" for r in rows()), "nothing of the customers stays in the outbox")

    print("Label records and photos")
    record = lambda **k: client.get("/api/label-record", headers=head, params=k).json()  # noqa: E731
    Fake.photos = {"test-wallet": PIC}
    asyncio.run(on_db(f"""INSERT INTO "{SCHEMA}".label_record (order_key, order_id, channel, sku) VALUES ('{OLD}', '{OLD}', 'meesho', 'Old-SKU'), ('{F2}', '{F2}', 'flipkart', 'Old-SKU')"""))
    asyncio.run(on_db(f"""INSERT INTO "{SCHEMA}".catalogue_products (shop, marketplace, product_id, sku, title) VALUES ('CELED HUB', 'flipkart', 'P1', 'Test-Wallet', 'Wallet'), ('CELED HUB', 'meesho', 'P2', 'No-Photo', 'Pen')"""))
    asyncio.run(on_db(f"""DELETE FROM "{SCHEMA}".app_settings WHERE key = 'business_os_next'"""))
    server._photos.update(next=0.0, map=None)
    sync = lambda: client.get("/api/business-os/sync", headers=head).json()  # noqa: E731
    check(sync()["took"] == "" and not Fake.asked and sync()["sent"] and sync()["waiting"] == 0, "nothing asked yet; the labels are sent", sync())
    client.portal.call(server.fresh_photos)
    check(Fake.asked == ["/api/labelshare"] and sync()["took_from"] == "online" and sync()["error"] == "", "asked by itself, and the page says when", sync())
    client.portal.call(server.fresh_photos)
    check(len(Fake.asked) == 1 and 2.9 < (datetime.fromisoformat(sync()["next"]) - datetime.fromisoformat(sync()["asked"])).total_seconds() / 3600 < 3.1, "not again before 3 hours", sync())
    r = record(sku="test-wallet", channel="flipkart")
    check(r["found"] == 1 and [r["labels"][0][k] for k in ("code", "order_id", "sku", "buyer", "photo")] == ["FMPP0000000001", F1, "Test-Wallet", "Second Buyer", PIC], "the labels of one SKU", r)
    check(record(q="VL0000000000001")["labels"][0]["custom"] == "Asha, Charm: Heart", "found by its barcode number, with the customisation")
    check(record(q=OLD)["labels"][0]["code"] == "VL9000000000077" and record(q=F2)["labels"][0]["code"] == "", "an old label gets the number that the reports know")
    n = record()["total"]
    up("analyze")
    check(record()["total"] == n, "uploading again adds no second record", (n, record()["total"]))
    asyncio.run(on_db(f"""UPDATE "{SCHEMA}".label_record SET code = '' WHERE order_key = '{F1}'"""))
    up("analyze")
    check(record(q=F1)["found"] == 1 and record(q=F1)["labels"][0]["code"] == "FMPP0000000001", "a record without its number is completed")
    server._CAT_ROWS.update(checked=0.0, stamp=None)
    l = {x["sku"]: x for x in client.get("/api/catalogue/listings", headers=head).json()["listings"]}
    check([l["Test-Wallet"]["photo"], l["Test-Wallet"]["labels"], l["No-Photo"]["photo"], l["No-Photo"]["labels"]] == [PIC, 1, "", 0], "each SKU with its photo and number of labels", l)
    check(client.get(f"/api/catalogue/photo/{PIC}", headers=head).content == PNG and client.get(f"/api/catalogue/photo/{'b' * 24}.png", headers=head).status_code == 404, "only photos of the list")
    check(client.get(f"/api/catalogue/photo/{PIC}").status_code == 401 and client.get("/api/label-record").status_code == 401, "only after login")
    until(lambda: not [r for r in rows() if r["done_at"] is None], "all uploads to be sent")

    print("New SKUs from the Business OS")
    fresh = lambda **k: {r["sku"]: r for r in client.get("/api/catalogue/new-skus", headers=head, params=k).json()}  # noqa: E731
    number = lambda: client.get("/api/catalogue/new-skus/count", headers=head).json()["count"]  # noqa: E731
    before, products = number(), sorted(tuple(r) for r in asyncio.run(on_db(f'SELECT shop, marketplace, product_id, sku, title, products_fixed FROM "{SCHEMA}".catalogue_products')))
    Fake.photos = {"test-wallet": PIC, "new-one": PIC}
    Fake.skus = [["flipkart", "New-One", "A new wallet"], ["flipkart", "TEST-WALLET ", "Wallet"], ["meesho", "no-photo", "Pen"], ["", "Sheet Only", ""], ["", "No-Photo", ""], ["amazon", "AZ", ""]]
    look = lambda: client.post("/api/business-os/look", headers=head)  # noqa: E731
    check(client.post("/api/business-os/look").status_code == 401 and client.get("/api/catalogue/new-skus/count").status_code == 401, "only after login")
    look()
    until(lambda: number() == before + 2, "the new SKUs")
    got = fresh()
    check("New-One" in got and "Sheet Only" in got and not {"TEST-WALLET", "no-photo", "No-Photo", "AZ"} & set(got), "only SKUs that Products doesn't have, whatever their capitals and spaces", list(got))
    check([got["New-One"][k] for k in ("title", "photo", "source", "seen")] == ["A new wallet", PIC, "bos", 0], "with title and photo", got["New-One"])
    name = client.get("/api/catalogue/product-names", headers=head).json()["names"][0]["name"]
    save = lambda sku: client.put("/api/catalogue/listing", headers=head, json={"shop": "CELED HUB", "marketplace": "flipkart", "sku": sku, "products": [{"name": name}]})  # noqa: E731
    check(save("new-one").status_code == 200 and number() == before + 1, "the number goes down when the details are filled in")
    check(client.post("/api/catalogue/new-skus/dismiss", headers=head, json={"marketplace": "", "sku": "Sheet Only"}).status_code == 200 and number() == before, "or when it is taken off the list")
    last = server._photos["asked"]
    look()
    until(lambda: server._photos["asked"] > last, "the next look, all of it")
    check(number() == before, "the next sync brings neither back")
    after = sorted(tuple(r) for r in asyncio.run(on_db(f'SELECT shop, marketplace, product_id, sku, title, products_fixed FROM "{SCHEMA}".catalogue_products')))
    check([r for r in after if r[3] != "new-one"] == products, "nothing saved in Products was changed")

    print("When it doesn't answer")
    now = lambda: client.post("/api/business-os/sync", headers=head)  # noqa: E731
    n, took = len(Fake.asked), sync()["took"]
    check(now().status_code == 200 and len(Fake.asked) == n, "Sync now asks at most once a minute")
    Fake.old = True
    server._photos.update(asked=0.0)
    r = now().json()
    check("older version" in r["error"] and not r["online"] and r["took"] == took, "an older version there: said on the page", r)
    check(0.9 < (datetime.fromisoformat(r["next"]) - datetime.fromisoformat(r["asked"])).total_seconds() / 3600 < 1.1, "asked again after an hour, not after a day")
    Fake.old = False
    server._photos.update(asked=0.0)
    r = now().json()
    check(r["error"] == "" and r["online"] and r["took"] > took, "and all is well again", r)
    check(client.get("/api/business-os/sync").status_code == 401 and client.post("/api/business-os/sync").status_code == 401, "only after login")

    print("Photos and SKUs from the app on the PC")
    n, pic, big = len(Fake.asked), "c" * 24 + ".png", pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 1200, 800))
    big.clear_with(90)
    share = lambda **k: client.post("/api/business-os/share", headers=head, json=k).json()  # noqa: E731
    r = share(photos={"pc-one": pic, "bad": "../x"}, skus=[["meesho", "PC-One", "From the PC"]])
    check(pic in r["photos"] and F2 in r["orders"] and "../x" not in r["photos"], "it says which pictures and barcode numbers are missing", r)
    sent = client.post("/api/business-os/photos", headers=head, json={"files": {pic: base64.b64encode(big.tobytes("png")).decode(), "d" * 24 + ".png": "AAAA"}}).json()
    got = client.get(f"/api/catalogue/photo/{pic}", headers=head)
    small = pymupdf.Pixmap(got.content)
    check(sent == {"saved": 1} and got.status_code == 200 and (small.width, small.height) == (480, 320), "a picture is kept here, small", (sent, got.status_code))
    room = lambda: int(re.search(r"VmRSS:\s+(\d+)", open("/proc/self/status").read())[1]) // 1024  # noqa: E731
    if Path("/proc/self/status").exists():
        raw = big.tobytes("png")
        server.small_photo(raw)
        start = room()
        for _ in range(200):
            server.small_photo(raw)
        check(room() - start < 40, "many pictures don't fill the server's memory", room() - start)
    check(pic not in share(photos={"pc-one": pic})["photos"] and fresh()["PC-One"]["photo"] == pic, "it is asked for once, and shown with the new SKU")
    share(codes=[[F2, "fmpp0000000099"]])
    check(record(q=F2)["labels"][0]["code"] == "FMPP0000000099", "an old label gets its barcode number")
    check(sync()["took_from"] == "pc", "the page says that it came from the PC")
    check(fresh()["PC-One"]["source"] == "bos" and server._photos["map"].get("new-one") == PIC, "photos that only the online app knows stay")
    check(len(Fake.asked) == n, "all without a question to the online app", Fake.asked[n:])
    check(client.post("/api/business-os/share", json={}).status_code == 401 and client.post("/api/business-os/photos", json={"files": {}}).status_code == 401, "only after login")
    check(client.post("/api/catalogue/new-skus/dismiss", headers=head, json={"marketplace": "meesho", "sku": "PC-One"}).status_code == 200, "taken off the list")

    print("Printing")
    Fake.got.clear()
    check(up("annotate").status_code == 200, "the PDF is made")
    until(lambda: Fake.got, "the printed names")
    check(Fake.got[0]["printed"] and Fake.got[0]["rows"] == [{"order_id": M1, "channel": "meesho", "custom": "Asha, Charm: Heart"}], "names as printed", Fake.got)

    print("Amazon")
    Fake.got.clear()
    data, day = amazon_pdf(("376400000001", A1), ("", "403-0000002-0000002"), ("13370000000003", "")), data
    r = up("analyze")
    i = r.json()["saved_id"]
    until(lambda: box(i)["done"], "the Amazon labels to be sent")
    a, b, c = Fake.got[0]["rows"]
    check([a["page"], a["order_id"], a["code"], a["channel"], a["buyer"], a["mark"], a["asin"]] == [1, A1, "376400000001", "amazon", "Third Buyer", "", "B0TEST0001"], "the barcode of the label, with the invoice's details", a)
    check([b["page"], b["order_id"], b["code"]] == [3, "403-0000002-0000002", ""], "a barcode that can't be read is left empty", b)
    check([c["page"], c["order_id"], c["code"]] == [5, "", "13370000000003"], "a label without its invoice", c)
    check(len(r.json()["pages"]) == 5, "Label Studio still shows every page")
    data = day

    print("The Business OS is away")
    Fake.got.clear()
    Fake.answer = 503
    r = up("analyze")
    check(r.status_code == 200, "Label Studio is not disturbed")
    i = r.json()["saved_id"]
    until(lambda: box(i)["waiting"], "the failed try")
    check(not box(i)["done"] and any(r["pdf"] for r in rows()), "the labels are kept")
    Fake.answer = 200
    asyncio.run(on_db(f'UPDATE "{SCHEMA}".label_outbox SET next_at = now()'))
    client.portal.call(server._label_sync_wake.set)
    until(lambda: box(i)["done"], "the next try")
    check(len(Fake.got) == 1 and Fake.got[0]["batch"] == i, "and sent later, under the same number")

    print("The Business OS no longer accepts the key")
    Fake.answer = 401
    i = up("analyze").json()["saved_id"]
    until(lambda: box(i)["refused"], "the refused try")
    check(not box(i)["done"], "Label Studio can say that these labels are not saved yet")
    Fake.answer = 200

    print("Connected again: every saved label with its barcodes")
    Fake.got.clear()
    check(link().status_code == 200, "connected again")
    until(lambda: any(x.get("also") for g in Fake.got for x in g["rows"] if g["history"]), "the labels with their barcodes")
    x = next(x for g in Fake.got for x in g["rows"] if g["history"] and x.get("also") and x["code"].startswith("FMP"))
    check([x["order_id"], x["code"], x["also"], x["shop"]] == [F1, "FMPP0000000001", ["SF0000000001F"], "celed"], "both barcodes of a label from before", x)

    print("Disconnecting")
    check(link(url="", key="").status_code == 200 and up("analyze").json()["saved_id"] == "", "nothing more is kept or sent")

asyncio.run(on_db(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
print(f"\nAll {passed} checks passed")
