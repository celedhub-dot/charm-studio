"""Dashboard > Orders by label: Real / Fake, COD / Prepaid, shop, last 7 days, the lists and what to do. Made-up names and numbers.

    cd backend
    .venv/Scripts/python.exe tests/test_label_orders.py
"""
import asyncio
import io
import json
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
SCHEMA = "charm_test_label_orders"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "", "AI_PROVIDER": "anthropic", "OCR_URL": "",
                   "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


async def drop():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    finally:
        await conn.close()


asyncio.run(drop())

import customer_list  # noqa: E402
import label_orders as L  # noqa: E402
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


print("What a label says")
check(L.payment_of("x\nOD100000000000000001 COD\ny") == "cod" and L.payment_of("OD100000000000000001 PREPAID") == "prepaid", "Flipkart")
check(L.payment_of("Prepaid: Do not collect cash") == "prepaid" and L.payment_of("COD: Check the payable amount on the app") == "cod", "Meesho")
check(L.payment_of("kanpur, 208001\nCheck the payable amount on the app\nValmo") == "cod", "Meesho label without the word COD")
check(L.payment_of("12 Codman Street\nTotal") == "", "a label that doesn't say")
check(L.shop_of("Sold By:CELED HUB, 1 Test Road") == "celed" and L.shop_of("If undelivered, return to:\nCELED HUB\nTest Road") == "celed", "CELED HUB")
check(L.shop_of("Sold by : TEST PERSON\nMeestuffs, House 1") == "meestuffs" and L.shop_of("Sold By:ABHITA ENTERPRISES, Test") == "meestuffs", "Meestuffs")

print("Real or fake")
now = datetime(2026, 12, 26, 6, 0, tzinfo=timezone.utc)
today = now.astimezone(L.IST).date()


def lab(oid, days=0, needs=True, market="flipkart", pay="cod", batch="a", shop="celed", **kw):
    return {"order_id": oid, "marketplace": market, "needs_custom": needs, "payment": pay, "batch": batch, "shop": shop,
            "first_seen": now - timedelta(days=days), "buyer_name": "Test Buyer", "address": "1 Test Road", "product": "wallet", "qty": 1, **kw}


def order(oid, name="", charm="", channel="CELED HUB Flipkart"):
    return {"order_id": oid, "product_name": name, "charm": charm, "channel": channel, "customer_phone": "910000000001"}


def real(label, *orders):
    return L.build([label], orders)[0]["real"]


OD = "OD100000000000000001"
check(real(lab(OD), order(OD, name="Asha")) and real(lab(OD), order(OD, charm="11")), "a name, or only a charm: real")
check(not real(lab(OD)) and not real(lab(OD), order(OD)), "nothing given, or only the Order ID: fake")
check(real(lab(OD, needs=False)), "no name and no charm required: real")
check(real(lab(OD, has_details=True)), "printed on the label by the team: real")
check(real(lab(OD), order(OD), order(OD, name="Asha")) and real(lab(OD), order(OD, name="Asha"), order(OD)), "details in one of two saved rows")
M = "300000000000000001_1"
check(real(lab(M, market="meesho"), order("300000000000000001", name="Asha")), "Meesho number saved without _1")
check(real(lab(M, market="meesho"), order("3000000000000", name="Asha")), "Meesho number cut off")
check(not real(lab(OD), order("OD1000000000", name="Asha")), "a cut-off Flipkart number never counts")
check(not real(lab(M, market="meesho"), order("300000000000000002", name="Asha")), "another complete number")

print("Shops, days and numbers")
rows = L.build([lab(OD, shop="", batch="p"), lab("OD100000000000000002", shop="", batch="p"), lab("OD100000000000000003", pay="prepaid", shop="meestuffs"),
                lab("OD100000000000000004", pay="", days=3), lab(M, market="meesho", days=7), lab("OD100000000000000005", shop="", batch="q", marketplace="")],
               [order(OD, name="Asha", channel="Meestuffs Flipkart")])
check([r["shop"] for r in rows if r["batch"] == "p"] == ["meestuffs"] * 2, "an old label's shop comes from its PDF's chats")
s = L.summary(rows, today)
check(s["total"]["total"] == 6 and s["total"]["real"] == 1 and s["total"]["fake"] == 5, "all", s["total"])
check(s["total"]["cod"] + s["total"]["prepaid"] + s["total"]["unknown"] == s["total"]["fake"], "COD + Prepaid + not known = fake")
check(sum(x["total"] for x in s["total"]["shops"]) == 6 and all(sum(m["total"] for m in x["markets"].values()) == x["total"] for x in s["total"]["shops"]), "the parts add up")
check(s["today"]["total"] == 4 and len(s["days"]) == 7 and s["days"][-1]["flipkart"]["total"] == 4 and s["days"][3]["flipkart"]["fake"] == 1, "today and 7 days")
check(sum(d[m]["total"] for d in s["days"] for m in L.MARKETS) == 5, "a label of 7 days ago isn't in the last 7 days")
check([{k: v["total"] for k, v in s["days"][-1]["shops"].items()}, s["days"][3]["shops"]["celed"]["fake"]] == [{"celed": 0, "meestuffs": 3, "unknown": 1}, 1], "each day for each shop", s["days"][-1])
check(all(sum(x["total"] for x in d["shops"].values()) == sum(d[m]["total"] for m in L.MARKETS) for d in s["days"]), "the shops and the marketplaces add up to the same")
graph = s["days"][-1]["shop_markets"]
check({(k, m): v["total"] for k, x in graph.items() for m, v in x.items() if v["total"]} == {("meestuffs", "flipkart"): 3, ("unknown", "flipkart"): 1}
      and (graph["meestuffs"]["flipkart"]["real"], graph["meestuffs"]["flipkart"]["cod"], graph["meestuffs"]["flipkart"]["prepaid"]) == (1, 1, 1),
      "each day for each shop on each marketplace", graph)
check(all(sum(v[k] for v in d["shop_markets"][shop].values()) == n for d in s["days"] for shop, x in d["shops"].items() for k, n in x.items())
      and all(sum(x[m]["total"] for x in d["shop_markets"].values()) == d[m]["total"] for d in s["days"] for m in L.MARKETS), "the four graphs add up to the shops and the marketplaces")
check(L.market_of("", "404-1234567-1234567") == "amazon" and L.market_of("", OD) == "flipkart" and L.market_of("", M) == "meesho", "the marketplace by the order number")
check(L.build([{**lab(OD), "first_seen": datetime(2026, 12, 25, 19, 0, tzinfo=timezone.utc)}], [])[0]["day"] == today, "12:30 at night in India is the new day")
for day, shop, market in (("", "", ""), ("today", "", ""), ("", "celed", ""), ("", "meestuffs", "flipkart")):
    src = s["today" if day else "total"]
    if shop:
        src = next(x for x in src["shops"] if x["key"] == shop)
    if market:
        src = src["markets"][market]
    for kind, pay, n in (("real", "", "real"), ("fake", "", "fake"), ("fake", "cod", "cod"), ("fake", "prepaid", "prepaid"), ("fake", "unknown", "unknown")):
        assert len(L.pick(rows, today, day, shop, market, kind, pay)) == src[n], (day, shop, market, kind, pay)
check(True, "every number opens a list of that many orders")

print("What to do")
fake = L.build([lab(OD)], [])[0]
need = {"name": True, "charm": True}
tell = lambda r=fake, person=None, back="", chat=False, before=0: L.advice(r, today, need, person, back, chat, before)  # noqa: E731
check(tell(chat=True)[0] == "ask" and "Open the chat" in tell(chat=True)[1] and "name and charm" in tell(chat=True)[1], "COD with a chat")
check("seller panel" in tell()[1] and "Flipkart" in tell()[1], "COD without a chat")
check(tell(person={"rto": 1})[0] == "stop" and tell(before=2)[0] == "stop" and tell(person={"suspicious": True})[0] == "stop", "earlier RTO, repeated or suspicious: hold")
check(tell(back="rto")[0] == "watch", "already came back")
check(tell({**fake, "payment": "prepaid"})[0] == "ask" and "Already paid" in tell({**fake, "payment": "prepaid"})[1], "prepaid")
check(tell({**fake, "day": today - timedelta(days=5)})[0] == "watch", "an old label: the parcel has left")
check(L.advice(L.build([lab(OD, needs=False)], [])[0], today, need, None, "", False, 0)[0] == "ok", "real")


def pdf(*labels):
    doc = pymupdf.open()
    for text in labels:
        page = doc.new_page(width=600, height=800)
        for i, line in enumerate(text.splitlines()):
            page.insert_text((20, 30 + i * 13), line, fontsize=9)
    return doc.tobytes()


def meesho(oid, name, pay, shop="CELED HUB"):
    return (f"Customer Address\n{name}\n1 Test Road\nKanpur, Uttar Pradesh, 208001\nIf undelivered, return to:\n{shop}\nTest Road\n{pay}\nProduct Details\n"
            f"SKU\nSize\nQty\nColor\nOrder No.\nTestWallet\nFree Size\n1\nBlack\n{oid}\nTAX INVOICE\nDescription\nTotal\nPersonalized Men Wallet with Name and Charm")


print("The app")
with TestClient(server.app) as client:
    tok = client.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
    tok = client.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                      json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
    head = {"Authorization": f"Bearer {tok}"}
    get = lambda u, **p: client.get(f"/api{u}", headers=head, params=p)  # noqa: E731
    A, B = "300000000000000011_1", "300000000000000012_1"
    r = client.post("/api/orders", headers=head, json={"order_id": A, "product_name": "Asha", "charm": "11"})
    check(r.status_code < 300, "an order with details", r.text[:200])
    data = pdf(meesho(A, "Test One", "Prepaid: Do not collect cash"), meesho(B, "Test Two", "Check the payable amount on the app"))
    up = lambda path, d=data: client.post(f"/api/pdf/{path}", headers=head, files={"file": ("t.pdf", io.BytesIO(d), "application/pdf")})  # noqa: E731
    check(get("/label-orders/counts").json()["total"]["total"] == 0, "no labels yet")
    check(up("annotate").status_code == 200, "labels made")
    c = get("/label-orders/counts").json()
    check((c["today"]["real"], c["today"]["fake"], c["today"]["cod"]) == (1, 1, 1), "counted at once: 1 real, 1 fake COD", c["today"])
    week = {m: c["days_shops"][m] for m in ("flipkart", "meesho") if c["days"][-1][m]["total"]}
    check(week and all(v == ["celed"] for v in week.values()), "the graphs say whose orders they show", str(c["days_shops"]))
    got = get("/label-orders", day="today", kind="fake", pay="cod").json()
    check(got["total"] == 1 and got["orders"][0]["order_id"] == B and got["orders"][0]["buyer"] == "Test Two" and got["orders"][0]["shop"] == "celed"
          and "seller panel" in got["orders"][0]["action"], "the COD list has the customer, Order ID and what to do", json.dumps(got)[:400])
    check(get("/label-orders", day="nonsense").status_code == 400 and get("/label-orders", kind="other").status_code == 422, "wrong filters are refused")

    async def sql(q, *a):
        conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0, server_settings={"search_path": SCHEMA})
        try:
            return await conn.fetch(q, *a)
        finally:
            await conn.close()

    asyncio.run(sql("UPDATE label_customers SET payment='', shop=''"))
    server.labels_changed()
    check(get("/label-orders/counts").json()["total"]["unknown"] == 1, "a label from before: not known")
    check(up("analyze").status_code == 200, "its PDF opened again in Label Studio")
    c = get("/label-orders/counts").json()["total"]
    check(c["unknown"] == 0 and c["cod"] == 1 and c["total"] == 2, "COD is filled in, nothing counted twice", c)
    n = lambda **p: int(client.get("/api/orders", headers=head, params={"limit": 5, **p}).headers["x-total"])  # noqa: E731
    check((n(), n(source="whatsapp"), n(source="other"), n(source="other", added="today")) == (1, 0, 1, 1), "the Orders page shows the same orders")
    asyncio.run(sql("DELETE FROM orders"))
    server.labels_changed()
    check(get("/label-orders/counts").json()["total"]["real"] == 1, "a label printed with details stays real")

    print("Labels that were only uploaded")
    C, D = "300000000000000013_1", "300000000000000014_1"
    plain = lambda oid, name: meesho(oid, name, "Check the payable amount on the app", "Meestuffs").replace("TestWallet", "Plain-One")  # noqa: E731
    before = get("/label-orders/counts").json()
    check(up("analyze", pdf(plain(C, "Test Three"), plain(D, "Test Four"))).status_code == 200, "a PDF is uploaded and never downloaded")
    c = get("/label-orders/counts").json()
    check(c["total"]["total"] == before["total"]["total"] + 2 and c["today"]["total"] == before["today"]["total"] + 2, "its orders are counted at once", c["today"])
    check(c["days"][-1]["shops"]["meestuffs"]["total"] == 2 and c["days"][-1]["shops"]["celed"]["total"] == 2, "each in the graph of its shop", c["days"][-1])
    graph = c["days"][-1]["shop_markets"]
    check([graph["meestuffs"]["meesho"]["total"], graph["meestuffs"]["flipkart"]["total"]] == [2, 0], "and of its marketplace", graph)
    kept = [r["order_key"] for r in asyncio.run(sql("SELECT order_key FROM label_customers"))]
    check(C not in kept and len(kept) == 2, "for the bot they are not made yet, so their order can still change", kept)
    fresh = lambda: {(r["marketplace"], r["sku"]): r for r in get("/catalogue/new-skus").json()}  # noqa: E731
    check(fresh()[("meesho", "Plain-One")]["seen"] == 2 and get("/catalogue/new-skus/count").json()["count"] == 2, "its SKU waits for its details", list(fresh()))
    buyers = {b["name"]: b for b in get("/customers").json()["customers"]}
    check("Test Three" in buyers and not buyers["Test Three"]["suspicious"], "the customer is in the Database, and not suspicious for it", list(buyers))

    print("A product without name and charm")
    r = client.post("/api/catalogue/items", headers=head, json={"name": "Test Plain Wallet", "name_required": False})
    check(r.json().get("item") == "plain item", "a new item that needs neither", r.text[:200])
    put = lambda name, sku="Plain-One", market="meesho": client.put("/api/catalogue/listing", headers=head, json={"shop": "Meestuffs", "marketplace": market, "sku": sku, "products": [{"name": name}]})  # noqa: E731
    fakes = lambda: get("/label-orders/counts").json()["days"][-1]["shops"]["meestuffs"]  # noqa: E731
    check(fakes()["fake"] == 2, "not filled in yet: no name given, so fake")
    check(put("MK Wallet").status_code == 200 and fakes()["fake"] == 2, "filled in as a wallet with name and charm: fake")
    check(put("Test Plain Wallet").status_code == 200 and (fakes()["real"], fakes()["fake"]) == (2, 0), "filled in as the plain wallet: real, for labels from before too", fakes())
    check(("meesho", "Plain-One") not in fresh() and any(x["sku"] == "Plain-One" and x["labels"] == 2 for x in get("/catalogue/listings", q="Plain-One").json()["listings"]),
          "the SKU has left the list and is in All SKUs")
    check(up("analyze", pdf(plain(C, "Test Three"), plain(D, "Test Four"))).status_code == 200 and ("meesho", "Plain-One") not in fresh()
          and fakes()["total"] == 2, "uploaded again: nothing twice")
    check(client.post("/api/catalogue/new-skus/dismiss", headers=head, json={"marketplace": "meesho", "sku": "TestWallet"}).status_code == 200, "an SKU is taken off the list")
    check(up("analyze").status_code == 200 and up("annotate").status_code == 200 and get("/catalogue/new-skus/count").json()["count"] == 0, "it stays off, however often its labels come")

    print("Amazon")
    E = "404-0000001-0000001"
    asyncio.run(sql("INSERT INTO label_record (order_key, code, order_id, channel, sku, title, buyer, shop, pay) VALUES ($1, '370000000001', $2, 'amazon', 'AZ-Test-1', "
                    "'Custom Name Wallet', 'Test Five', 'celed', 'prepaid')", E.replace("-", "_"), E))
    asyncio.run(sql("INSERT INTO label_record (order_key, code, order_id, channel) VALUES ('page:x', '', '', '')"))
    check(up("analyze").status_code == 200 and fresh()[("amazon", "AZ-Test-1")]["title"] == "Custom Name Wallet", "an Amazon SKU waits for its details too")
    c = get("/label-orders/counts").json()
    check(c["total"]["total"] == 5 and next(x for x in c["total"]["shops"] if x["key"] == "celed")["markets"]["amazon"]["total"] == 1, "its order is counted; a page that isn't a label is not", c["total"])
    check(get("/label-orders", market="amazon").json()["orders"][0]["order_id"] == E, "and is in the list")
    check(put("MK Wallet", "AZ-Test-1", "amazon").status_code == 200 and get("/catalogue/new-skus/count").json()["count"] == 0, "it can be filled in")
    check(put("MK Wallet", "AZ-Test-1", "etsy").status_code == 400, "another marketplace can't")

    print("Labels that are hard to read")
    total = lambda: get("/label-orders/counts").json()["total"]["total"]  # noqa: E731

    def again():  # read from the database again
        server.labels_changed()
        customer_list._customers["people"] = None

    rec = "INSERT INTO label_record (order_key, code, order_id, channel, sku, title, buyer, shop, file) VALUES ($1, $2, $3, $4, $5, $6, $7, 'celed', 'labels.pdf')"
    n, people = total(), get("/customers").json()["counts"]
    asyncio.run(sql(rec, "code:FMPC0000000077", "FMPC0000000077", "", "", "", "", ""))
    again()
    check(total() == n + 1, "only the barcode could be read: an order all the same")
    check(get("/label-orders", market="flipkart").json()["orders"][0]["order_id"] == "FMPC0000000077" and get("/customers").json()["counts"] == people,
          "Flipkart by its barcode, and no nameless customer")
    asyncio.run(sql(rec, "OD100000000000000077", "FMPC0000000077", "OD100000000000000077", "flipkart", "Wrapped-Key chain", "Custom Name Wallet", "Test Six"))
    asyncio.run(sql(rec, "code:370000000078", "370000000078", "", "", "", "", ""))
    again()
    check(total() == n + 2, "read again with its order ID: the same parcel is counted once")
    odd = next(o for o in get("/label-orders").json()["orders"] if o["order_id"] == "370000000078")
    check(odd["market"] == "" and "marketplace" in odd["action"], "a barcode that tells no marketplace isn't called Meesho", odd)
    kind = lambda oid: next(o["real"] for o in get("/label-orders").json()["orders"] if o["order_id"] == oid)  # noqa: E731
    check(not kind("OD100000000000000077") and put("Test Plain Wallet", "Wrapped-Keychain", "flipkart").status_code == 200 and kind("OD100000000000000077"),
          "an SKU that a label breaks over two lines is found in Products")
    asyncio.run(sql("UPDATE catalogue_products SET active = false WHERE sku = 'Wrapped-Keychain'"))
    client.portal.call(server.load_catalogue)
    again()
    check(kind("OD100000000000000077"), "taken off sale: its labels stay as they are")

    print("An SKU that CELED OS told first")
    asyncio.run(sql("INSERT INTO label_new_skus (marketplace, sku, title, seen, source) VALUES ('flipkart', 'Told-1', '', 0, 'bos'), ('', 'Told-2', '', 0, 'bos')"))
    asyncio.run(sql("INSERT INTO catalogue_products (shop, marketplace, product_id, sku, title) VALUES ('S', 'flipkart', 'p1', 'Told-1', 'Custom Name Wallet'), "
                    "('S', 'flipkart', 'p2', 'Told-2', 'Custom Name Wallet')"))
    check(not {("flipkart", "Told-1"), ("", "Told-2")} & set(fresh()), "in Products, without its contents")
    for i in (1, 2):
        asyncio.run(sql(rec, f"OD10000000000000008{i}", f"FMPC000000008{i}", f"OD10000000000000008{i}", "flipkart", f"Told-{i}", "Custom Name Wallet", "Test Seven"))
    client.portal.call(server.list_label_skus)
    check({("flipkart", "Told-1"), ("flipkart", "Told-2")} <= set(fresh()) and ("", "Told-2") not in fresh(), "its first label puts it on the list", list(fresh()))
    st = get("/stats").json()
    check(st["total_orders"] == 0 and sum(st["today_by_source"].values()) == 0, "orders by chat")
    check(client.get("/api/label-orders/counts").status_code == 401, "only after login")
asyncio.run(drop())
print(f"\nALL {passed} CHECKS PASSED")
