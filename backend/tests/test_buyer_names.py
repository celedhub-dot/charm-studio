"""The customer's name on the marketplace order: read from screenshots and labels, searchable everywhere, never engraved.

Runs the real app against a throwaway Postgres schema ("charm_test_buyers"). The AI and WhatsApp are faked.

    cd backend
    .venv/Scripts/python.exe tests/test_buyer_names.py
"""
import asyncio
import io
import json
import os
import secrets
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_buyers"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123", "BOT_REPLY_WAIT_SECONDS": "0",
                   "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "test", "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "",
                   "NAME_READ_START_SECONDS": "9999"})


async def sql(query, *args):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        if query.startswith("DROP"):
            return await conn.execute(query)
        await conn.execute(f'SET search_path TO "{SCHEMA}"')
        return await (conn.fetch(query, *args) if query.startswith("SELECT") else conn.execute(query, *args))
    finally:
        await conn.close()


asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))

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


def H(t):
    return {"Authorization": f"Bearer {t}"}


READS, SEEN, SENT = {}, [], []


async def fake_fetch(cfg, media_id):
    if media_id == "gone":
        raise server.HTTPException(410, "gone")
    SEEN.append(media_id)
    return media_id.encode(), "image/jpeg"


async def fake_claude(system, content, **kw):
    import base64
    return json.dumps(READS[base64.b64decode(content[0]["source"]["data"]).decode()])


async def fake_wa_post(cfg, path, payload):
    SENT.append(payload)


server.fetch_media, server.claude_text, server.wa_post = fake_fetch, fake_claude, fake_wa_post
A, B, C = "357000000000000101", "357000000000000102", "357000000000000103"


def page(oid, who):
    return {"order_page": True, "order_id": oid, "product": "Wallet", "quantity": "1", "customer_name": who}


print("Reading a name")
N = server.clean_buyer_name
check(N("Name: Alishan ,") == "Alishan" and N("ch.sophiya") == "ch.sophiya" and N("Rajini sharma\nKumhera") == "Rajini sharma", "label and screenshot names")
check(N("Asha Rao, 12 MG Road") == "Asha Rao" and N("Asha 9876543210") == "Asha", "no address, no phone number")
check([N(x) for x in ("Home", "CELED HUB", "Meestuffs", "12345", "", None)] == [""] * 6, "never the shop, 'Home' or just digits")
check(server.label_buyer("Customer Address\nPriya Test\n12 Some Road") == "Priya Test", "Meesho label")
check(server.label_buyer("Shipping/Customer address:\nName: Ravi Test ,\nRoad 5,") == "Ravi Test", "Flipkart label")
note = server.screenshot_note({"order_page": "yes", "order_id": A, "product": "Wallet", "customer_name": "Priya Test"})
check("Customer: Priya Test" in note and "Priya" not in server.without_buyer("hello\n" + note + "\nbye")
      and A in server.without_buyer(note) and "Wallet" in server.without_buyer(note), "staff see the name, the AI that fills the engraving doesn't", note)

try:
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers=H(tok), json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        server.WA_ALL[:] = [{"logical_id": "Shop", "token": "x", "active": True}]

        print("Older photos, newest first")
        mk = lambda **kw: c.post("/api/orders", headers=H(tok), json={"channel": "Shop", **kw}).json()  # noqa: E731
        mk(order_id=A, product_name="ENGRAVE A", customer_phone="919000000001", notes="Item: Wallet")
        mk(order_id=A, product_name="ENGRAVE A2", customer_phone="919000000001", notes="Item: Pen")
        mk(order_id=B, product_name="ENGRAVE B", customer_phone="919000000002", buyer_name="Typed By Staff")
        READS.update({"mA": page(A[:-1] + "9", "Priya Test"), "mB": page(B, "Other Person"), "mC": page(C, "Ravi Test"), "mD": {"order_page": False},
                      "mS": page("357000000000000109", "Saved Contact")})
        rows = [("mA", "919000000001", f"{server.SCREENSHOT_NOTE}: Order ID {A} | Product: Wallet", 5), ("mB", "919000000002", f"{server.SCREENSHOT_NOTE}: Order ID {B}", 4),
                ("mC", "919000000003", "", 3), ("mD", "919000000003", "not an order screenshot", 2), ("gone", "919000000003", "", 6),
                ("mS", "919000000004", "", 2), ("mNew", "919000000003", "", 0)]
        for m, p, n, h in rows:
            asyncio.run(sql("INSERT INTO wa_messages (id, number_label, customer_phone, direction, kind, body, media_id, ai_note, created_at) "
                            "VALUES ($1,'Shop',$2,'in','image','',$1,$3, now() - make_interval(hours => $4))", m, p, n, h))
        asyncio.run(sql("INSERT INTO wa_contacts (number_label, customer_phone, name) VALUES ('Shop','919000000001','WhatsApp Nickname'), ('Shop','919000000003','')"))
        asyncio.run(sql("INSERT INTO saved_contacts (phone, name) VALUES ('919000000004','Friend')"))
        n = 0
        while c.portal.call(server.read_next_name):
            n += 1
        check(n == 4 and SEEN == ["mC", "mB", "mA"], "order pages and unread photos once each, newest first; saved contacts and brand-new photos left alone", (n, SEEN))
        got = {(o["order_id"], o["product_name"]): o["buyer_name"] for o in c.get("/api/orders", headers=H(tok)).json()}
        check(got[(A, "ENGRAVE A")] == got[(A, "ENGRAVE A2")] == "Priya Test", "name saved on every row of the order, also when one digit was read differently this time", got)
        check(got[(B, "ENGRAVE B")] == "Typed By Staff", "a name staff typed is never overwritten")
        check(got[(C, "")] == "Ravi Test", "a photo never read before also saves its order")
        check(not SENT, "nobody is messaged")
        notes = {r["id"]: r["ai_note"] for r in asyncio.run(sql("SELECT id, ai_note FROM wa_messages"))}
        check(A in notes["mA"] and "Customer: Priya Test" in notes["mA"] and notes["gone"] == "", "the chat shows the name; the checked Order ID stays", notes["mA"])
        x = mk(order_id=A + "_1", product_name="ENGRAVE A3", customer_phone="919000000001")
        check(x["buyer_name"] == "Priya Test", "a new item of the same order gets the name too")

        print("Search")
        ids = lambda **kw: sorted({o["order_id"] for o in c.get("/api/orders", headers=H(tok), params=kw).json()})  # noqa: E731
        check(ids(q="priya") == [A, A + "_1"] and ids(q="ravi test") == [C], "Orders by customer name")
        check(ids(q="nickname") == [A, A + "_1"], "Orders by the WhatsApp name")
        cd = lambda **kw: {r["details"].get("order_id") for r in c.get("/api/customer-data", headers=H(tok), params=kw).json()["rows"]}  # noqa: E731
        check(cd(name="RAVI") == {C} and cd(name="nickname") == {A, A + "_1"} and cd(name="100%") == set(), "Customer Data by customer name")
        chats = [x["customer_phone"] for x in c.get("/api/inbox/conversations", headers=H(tok), params={"q": "ravi test"}).json()]
        check(chats == ["919000000003"], "Chats by customer name", chats)
        asyncio.run(sql("INSERT INTO wa_contacts (number_label, customer_phone, last_message_at) SELECT 'Busy', '9180000' || g, now() - make_interval(mins => g) FROM generate_series(10000, 10259) g"))
        n = [len(c.get("/api/inbox/conversations", headers=H(tok), params={"number": "Busy", **kw}).json()) for kw in ({}, {"limit": 180}, {"limit": 1000})]
        check(n == [60, 180, 260], "older chats load when asked for", n)
        asyncio.run(sql("DELETE FROM wa_contacts WHERE number_label = 'Busy'"))
        import openpyxl
        xl = openpyxl.load_workbook(io.BytesIO(c.get("/api/customer-data/export.xlsx", headers=H(tok), params={"name": "ravi", "columns": "buyer_name,order_id"}).content))
        check([[q.value for q in r] for r in xl.active.iter_rows()] == [["Name on the order", "Order ID"], ["Ravi Test", C]], "Excel: same search, with the name column")
        csv = c.get("/api/orders/export.csv", headers=H(tok), params={"q": "ravi"}).content.decode("utf-8-sig")
        check("buyer_name" in csv and "Ravi Test" in csv, "CSV has the name")

        print("Deleting several chats or messages (owner only)")
        import employees
        check("inbox_delete_chats" not in employees.ENDPOINTS and "inbox_delete_messages" not in employees.ENDPOINTS, "staff can't use them")
        for i, (p, body, d) in enumerate((("919000000021", "hello one", "in"), ("919000000021", "reply one", "out"), ("919000000021", "last one", "in"),
                                          ("919000000022", "hi two", "in"), ("919000000023", "hi three", "in"))):
            asyncio.run(sql("INSERT INTO wa_messages (id, number_label, customer_phone, direction, kind, body, created_at) "
                            "VALUES ($1,'Shop',$2,$3,'text',$4, now() - make_interval(mins => $5))", f"del{i}", p, d, body, 10 - i))
            asyncio.run(sql("INSERT INTO wa_contacts (number_label, customer_phone, last_preview, unread) VALUES ('Shop',$1,$2,2) "
                            "ON CONFLICT (number_label, customer_phone) DO UPDATE SET last_preview=EXCLUDED.last_preview", p, body))
        mk(order_id="357000000000000221", product_name="KEEP ME", customer_phone="919000000022")
        r = c.post("/api/inbox/messages/delete", headers=H(tok), json={"label": "Shop", "phone": "919000000021", "ids": ["del2", "del3"]}).json()
        left = [x["id"] for x in asyncio.run(sql("SELECT id FROM wa_messages WHERE id LIKE 'del%' ORDER BY id"))]
        check(r["deleted"] == 1 and left == ["del0", "del1", "del3", "del4"], "only that chat's chosen messages go (another chat's ID is ignored)", (r, left))
        prev = asyncio.run(sql("SELECT last_preview, unread FROM wa_contacts WHERE customer_phone='919000000021'"))[0]
        check(prev["last_preview"] == "You: reply one" and prev["unread"] == 1, "the Chats list shows the newest message that's left", dict(prev))
        r = c.post("/api/inbox/conversations/delete", headers=H(tok), json={"chats": [{"label": "Shop", "phone": "919000000022"},
                                                                                   {"label": "Shop", "phone": "919000000023"}, {"label": "Shop", "phone": "919999999999"}]}).json()
        check(r == {"deleted": 2, "messages": 2}, "several chats deleted together; a chat that's already gone is skipped", r)
        check(not asyncio.run(sql("SELECT 1 FROM wa_contacts WHERE customer_phone IN ('919000000022','919000000023')")), "they leave the Chats list")
        check([o["product_name"] for o in c.get("/api/orders", headers=H(tok)).json() if o["customer_phone"] == "919000000022"] == ["KEEP ME"], "saved orders are kept")

        print("Imported chats without a connected number")
        asyncio.run(sql("INSERT INTO wa_contacts (number_label, customer_phone, name) VALUES ('Old Shop','919000000009','')"))
        check(c.get("/api/inbox/history-labels", headers=H(tok)).json() == ["Old Shop"], "its name is in the number filter")
        th = c.get("/api/inbox/conversations/Old Shop/919000000009", headers=H(tok)).json()
        asyncio.run(sql("INSERT INTO team_files (id, data, mime, name, size) VALUES ('f1', 'mOld'::bytea, 'image/jpeg', 'p.jpg', 4)"))
        asyncio.run(sql("INSERT INTO wa_messages (id, number_label, customer_phone, direction, kind, body, media_id, created_at) VALUES ('old1','Old Shop','919000000009','in','image','','team:f1',now())"))
        READS["mOld"] = page("357000000000000110", "Old Customer")
        rr = c.post("/api/inbox/messages/old1/reread", headers=H(tok)).json()
        check(rr["order_id"] == "357000000000000110" and rr["saved"], "Read again works on its photos", rr)
        check(not th["number"]["exists"] and not th["number"]["can_send"], "readable, but nobody can reply from it")

        print("Order numbers cut off in the screenshot (Meesho ORDER DETAILS page)")
        CUT, FULL, P6, P7 = "361086168985", "361086168985123456", "919000000006", "919000000007"
        READS.update({"mCut": page(CUT + "...", "Cut Customer"), "mShort": page("3614018...", "Short Customer"),
                      "mCut7": page(FULL[:13] + "…", "Full First")})
        for m, p in (("mCut", P6), ("mShort", P6), ("mCut7", P7)):
            asyncio.run(sql("INSERT INTO wa_messages (id, number_label, customer_phone, direction, kind, body, media_id, ai_note, created_at) "
                            "VALUES ($1,'Shop',$2,'in','image','',$1,'', now())", m, p))
        mk(order_id=FULL, product_name="ENGRAVE SEVEN", customer_phone=P7)
        cfg = server.WA_ALL[0]
        for p in (P6, P7):
            c.portal.call(server.read_new_screenshots, cfg, "Shop", p, server.now_utc() - server.timedelta(hours=1))
        mine = lambda p: [(o["order_id"], o["buyer_name"], o["product_name"]) for o in c.get("/api/orders", headers=H(tok)).json() if o["customer_phone"] == p]  # noqa: E731
        check(mine(P6) == [(CUT, "Cut Customer", "")], "10+ digits are saved as the order's ID; 7 digits aren't", mine(P6))
        notes = {r["id"]: r["ai_note"] for r in asyncio.run(sql("SELECT id, ai_note FROM wa_messages WHERE id LIKE 'mCut%' OR id='mShort'"))}
        check("cut off in the screenshot" in notes["mCut"] and "isn't readable" in notes["mShort"], "the chat says the number was cut off", notes)
        check(mine(P7) == [(FULL, "Full First", "ENGRAVE SEVEN")], "a cut-off screenshot of an order already saved in full adds nothing new", mine(P7))
        c.portal.call(server.save_extracted_order, "Shop", P6, {"order_id": FULL + "_1", "product_name": "Asha", "source": "whatsapp"})
        check(mine(P6) == [(FULL + "_1", "Cut Customer", "Asha")], "the full number typed later completes that order (no second order)", mine(P6))
        mk(order_id=CUT + "77", product_name="OTHER", customer_phone="919000000008")
        c.portal.call(server.save_extracted_order, "Shop", "919000000008", {"order_id": "36108616898599", "source": "whatsapp"})
        check(len(mine("919000000008")) == 2, "two different full numbers never merge, however many digits they share")

        print("Labels")
        d = mk(order_id="357000000000000104", product_name="ENGRAVE D", customer_phone="919000000005")
        doc = pymupdf.open()
        pg = doc.new_page()
        for i, line in enumerate(("Customer Address", "Meena Test", "12 Some Road", "Order No. 357000000000000104_1")):
            pg.insert_text((50, 80 + i * 20), line, fontsize=12)
        files = {"file": ("labels.pdf", doc.tobytes(), "application/pdf")}
        an = c.post("/api/pdf/analyze", headers=H(tok), files=files).json()
        check(an["pages"][0]["buyer"] == "Meena Test" and an["pages"][0]["status"] == "matched", "Label Studio shows the name on the label", an["pages"][0].get("buyer"))
        pdf = c.post("/api/pdf/annotate", headers=H(tok), files=files, data={"engraving_list": "true"})
        check(next(o for o in c.get("/api/orders", headers=H(tok)).json() if o["id"] == d["id"])["buyer_name"] == "Meena Test", "making the labels saves it on the order")
        t = "".join(p.get_text() for p in pymupdf.open(stream=pdf.content, filetype="pdf"))
        check(t.count("Meena Test") == 1 and "ENGRAVE D" in t, "the customer's name is never in the box or the engraving list")
        r = c.patch(f"/api/orders/{d['id']}", headers=H(tok), json={"buyer_name": "Meena K"}).json()
        check(r["buyer_name"] == "Meena K", "staff can correct it")
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
