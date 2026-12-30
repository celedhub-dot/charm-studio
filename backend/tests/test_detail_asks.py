"""Label download: SKU items without a name / charm print by product name only, and the bot sends the customer the
item list (what we have + what is missing) and saves each answer against its own item. Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_detail_asks.py
"""
import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

import asyncpg
import httpx
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_detail_asks"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "0", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "",
                   "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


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

from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0
SENT = []


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


async def fake_wa_post(cfg, path, payload):
    SENT.append(payload)
    return httpx.Response(200, json={"messages": [{"id": "wamid." + secrets.token_hex(8)}]}, request=httpx.Request("POST", "https://x.test"))


REAL_WA_POST = server.wa_post
server.wa_post = fake_wa_post
LISTING = {"sku": "T-COMBO", "products_fixed": "MK Wallet, Metal Keychain, ST Pen", "items_fixed": "wallet,metal keychain,pen"}
TITLE = "[set: wallet, metal keychain, pen] Wallet Keychain Pen Combo"
P1, P2 = "919000000501", "919000000502"


def last_text():
    if SENT and SENT[-1].get("type") == "interactive":  # the start menu (BOT Rule): its message text
        return SENT[-1]["interactive"]["body"]["text"]
    return SENT[-1]["text"]["body"] if SENT and SENT[-1].get("type") == "text" else ""


try:
    with TestClient(server.app) as c:
        server.WA_ALL[:] = [{"logical_id": "Shop", "token": "x", "active": True, "bot_mode": "ask"}]
        cfg = server.WA_ALL[0]
        run = c.portal.call

        print("The label box")
        rows = [{"order_id": "1", "product_name": "Asha", "charm": "5", "notes": "Item: Wallet", "quantity": "1"}]
        box = server.product_stamp(rows, TITLE, 1, LISTING)[1]
        check(box[2:5] == ["MK Wallet  Name - Asha  Charm - 5", "Metal Keychain", "ST Pen"], "items without details: product name only", box)
        check(box[1] == server.MISSING_NOTE and isinstance(box[1], server.Alert), "the bot asks back: a red bold note for the team", box)
        rows = [{"order_id": "1", "product_name": "Wallet: Asha", "charm": "Wallet: 5", "notes": "", "quantity": "1"}]
        box = server.product_stamp(rows, TITLE, 1, LISTING)[1]
        check(box[2:5] == ["MK Wallet  Name - Asha  Charm - 5", "Metal Keychain", "ST Pen"], "a name labelled for the wallet stays on the wallet", box)
        rows = [{"order_id": "1", "product_name": "Asha", "charm": "5", "notes": "", "quantity": "1"}]
        box = server.product_stamp(rows, TITLE, 1, LISTING)[1]
        check("Metal Keychain  Name - Asha" in box and "ST Pen  Name - Asha" in box, "one name for the whole set still goes on every item", box)
        check(server.label_missing(rows, TITLE, 1, LISTING) == [], "nothing missing: nothing to ask")

        print("What is missing")
        o = run(server.insert_order, {"order_id": "357000000000000501", "product_name": "Asha", "charm": "5", "notes": "Item: Wallet",
                                      "channel": "Shop", "customer_phone": P1, "source": "whatsapp", "quantity": "1"})
        rows = [o]
        miss = server.label_missing(rows, TITLE, 1, LISTING)
        check([(e["label"], e["need"], e["mode"]) for e in miss] == [("MK Wallet", [], "row"), ("Metal Keychain", ["name"], "new"), ("ST Pen", ["name"], "new")],
              "wallet done; keychain and pen need a name (new rows)", miss)

        print("Asking the customer")
        run(server.record_message, "Shop", P1, "in", "text", "hi", "c1", "received", "customer")
        SENT.clear()
        n = run(server.send_detail_asks, [{"order_id": o["order_id"], "channel": "Shop", "phone": P1, "entries": miss}])
        t = last_text()
        check(n == 1 and "1. MK Wallet - Name: Asha, Charm: 5" in t and "2. Metal Keychain - Name: ?" in t and "3. ST Pen - Name: ?" in t,
              "one message lists every item with what we have and what is missing", t)
        check(run(server.send_detail_asks, [{"order_id": o["order_id"], "channel": "Shop", "phone": P1, "entries": miss}]) == 0,
              "asked once a day per order")
        run(server.record_message, "Shop", P2, "out", "text", "old", "s2", "sent", "bot")
        check(run(server.send_detail_asks, [{"order_id": "357000000000000502", "channel": "Shop", "phone": P2, "entries": miss}]) == 0,
              "no customer message in the last 24 hours: no message (WhatsApp would refuse it)")

        print("The customer answers")
        run(server.record_message, "Shop", P1, "in", "text", "Metal Keychain - MH12AB1234", "c2", "received", "customer")
        run(server.handle_bot_message, cfg, P1, "Metal Keychain - MH12AB1234")
        got = asyncio.run(sql("SELECT product_name, charm, notes FROM orders WHERE order_id=$1 ORDER BY notes", o["order_id"]))
        check(any(r["product_name"] == "MH12AB1234" and r["notes"] == "Item: Keychain" for r in got), "a vehicle number saved on a new keychain row", got)
        check("ST Pen - Name: ?" in last_text() and "Metal Keychain - Name: MH12AB1234" in last_text(), "asks again for what is still missing", last_text())
        run(server.record_message, "Shop", P1, "in", "image", "", "c3", "received", "customer")
        run(server.handle_bot_message, cfg, P1, "[photo]")
        got = asyncio.run(sql("SELECT product_name, notes FROM orders WHERE order_id=$1 ORDER BY notes", o["order_id"]))
        check(any("Photo / logo" in r["product_name"] and r["notes"] == "Item: Pen" for r in got), "a photo for the one item left goes on it", got)
        check([x.get("type") for x in SENT[-3:]] == ["text", "interactive", "interactive"] and "facebook.com" in str(SENT[-1]),
              "the last answer: both Follow buttons, after the thanks", SENT[-3:])
        thanks = SENT[-3]["text"]["body"]
        check("are saved" in thanks and "ST Pen - Photo / logo" in thanks, "all done: thanks with the summary", thanks)
        ask = asyncio.run(sql("SELECT details_ask FROM wa_contacts WHERE customer_phone=$1", P1))[0]["details_ask"]
        check(ask is None, "the request is closed")
        rows = [dict(r) for r in asyncio.run(sql(f"SELECT {server.ORDER_SELECT} FROM orders WHERE order_id=$1", o["order_id"]))]
        box = server.product_stamp(rows, TITLE, 1, LISTING)[1]
        check("Metal Keychain  Name - MH12AB1234" in box and any(x.startswith("ST Pen  Name - Photo") for x in box), "the next label shows every item's details", box)

        print("Reading the answers")
        E = [{"item": "wallet", "label": "MK Wallet", "name": "", "charm": "", "need": ["name", "charm"]},
             {"item": "pen", "label": "ST Pen", "name": "", "charm": "", "need": ["name"]}]
        check(server.parse_detail_reply("1. Asha, charm 5\n2. 007", E) == {0: {"name": "Asha", "charm": "5 (Infinite love)"}, 1: {"name": "007"}},
              "numbered answers; digits kept as a pen name", server.parse_detail_reply("1. Asha, charm 5\n2. 007", E))
        check(server.parse_detail_reply("Pen pe Ravi Test", E) == {1: {"name": "Ravi Test"}}, "'Pen pe Ravi Test'")
        check(server.parse_detail_reply("Wallet - Asha no charm", E) == {0: {"charm": "-", "name": "Asha"}}, "'no charm'",
              server.parse_detail_reply("Wallet - Asha no charm", E))
        check(server.parse_detail_reply("ok", E) == {} and server.parse_detail_reply("kab tak aayega?", E) == {}, "'ok' and questions are not answers")

        print("Labels are never saved as the name")
        read = server.parse_detail_reply
        one = [{"item": "diary", "label": "Diary", "name": "", "charm": "", "need": ["name", "charm"]}]
        C3, C55 = server.charms.label(3), server.charms.label(55)
        for said in ("Charm No - 3", "Charm no. :- 3", "charm number: 3", "Charm 3", "logo no 3", "Logo: 3", "3"):
            check(read(said, one) == {0: {"charm": C3}}, f"{said!r} is the charm", read(said, one))
        check(read("Charm :- Om", one) == {0: {"charm": server.charms.label(52)}}, "a charm given in words", read("Charm :- Om", one))
        check(read("Name:- Asha jii\nCharm :- advocate charm", one) == {0: {"name": "Asha jii", "charm": C55}},
              "name and charm on two lines; 'advocate' is charm 55 (54 is Mahakaal)")
        check(read("Asha\n3", one) == {0: {"name": "Asha", "charm": C3}}, "a name, then only a number")
        check(read("Name: ASHA ♥️", one) == {0: {"name": "ASHA ♥️"}}, "'Name:' isn't printed; the heart is kept")
        check(read("Blue Diary\nCharm 3 👑\nName  -  Asha", one) == {0: {"name": "Asha", "charm": C3}}, "an emoji after the charm number")
        check(read("Charm 3\nName - Asha\nTodays order", one) == {0: {"name": "Asha", "charm": C3}}, "a later remark never replaces a labelled name")
        check(read("Diary - Asha, charm number", one) == {0: {"name": "Asha"}}, "our example's 'charm number' left in: not part of the name")
        check(read("Name: 07", one) == {0: {"name": "07"}}, "a number given as the name stays the name", read("Name: 07", one))
        check(read("Asha\nColour - black", one) == {0: {"name": "Asha"}} and read("Colour: black", one) == {}, "a colour is never the name")
        done = [{**one[0], "name": "Asha", "charm": C55, "need": []}, {"item": "pen", "label": "ST Pen", "name": "", "charm": "", "need": ["name"]}]
        check(read("Charm no - 3", done) == {}, "a charm is never the pen's name", read("Charm no - 3", done))
        E3 = [{"item": "diary", "label": "Diary", "name": "", "charm": "", "need": ["name", "charm"]},
              {"item": "wallet", "label": "MK Wallet", "name": "Asha", "charm": C55, "need": []}]
        check(read("Diary :Asha\nCharm number: 3", E3) == {0: {"name": "Asha", "charm": C3}}, "the charm line goes to the item named just before it")
        back = server.details_ask_text("360000000000000801", E3)
        check(read(back, E3) == {}, "our own message sent back unchanged saves nothing", read(back, E3))
        filled = back.replace("Name: ?, Charm number: ?", "Name: Riya, Charm number:3")
        check(read(filled, E3) == {0: {"name": "Riya", "charm": C3}}, "our list sent back filled in: only the new details", read(filled, E3))
        check(read("MK Wallet - Name: Asha Rao, Charm: 3", E3) == {1: {"name": "Asha Rao", "charm": C3}}, "a correction to a finished item")
        check(read("Diary - Charming Riya", E3) == {0: {"name": "Charming Riya"}}, "a name that starts like 'charm' is kept")

        print("Greetings")
        P3 = "919000000503"
        run(server.record_message, "Shop", P3, "in", "text", "Hi", "g1", "received", "customer")
        SENT.clear()
        run(server.handle_bot_message, cfg, P3, "Hi")
        check(len(SENT) == 1 and SENT[-1]["interactive"]["type"] == "list" and last_text().startswith(
            "Hi! 😊 Please place your order on Meesho or Flipkart and share your Order ID, the name to print and the charm number (if applicable)."),
              "'Hi' gets: place your order and share the Order ID, name and charm, with the start menu", SENT)
        run(server.record_message, "Shop", P3, "out", "text", last_text(), "g2", "sent", "bot")
        run(server.record_message, "Shop", P3, "in", "text", "hiii", "g3", "received", "customer")
        run(server.handle_bot_message, cfg, P3, "hiii")
        check(len(SENT) == 1, "a second 'hiii' right after: no repeat")
        tok = server.chat_platform.set(server.platform_of("Meestuffs Flipkart"))
        check("place your order on Flipkart and share" in server.bot_text(server.GREETING_REPLY), "a Flipkart number's reply names Flipkart")
        server.chat_platform.reset(tok)
        P4 = "919000000504"
        run(server.record_message, "Shop", P4, "out", "text", "Welcome to our shop!", "g4", "sent", "phone_app")
        run(server.record_message, "Shop", P4, "in", "text", "Hello ji", "g5", "received", "customer")
        run(server.handle_bot_message, cfg, P4, "Hello ji")
        check(len(SENT) == 1, "the WhatsApp app's own greeting just went out: the bot stays quiet")

        print("Customer with a hidden number (WhatsApp username)")
        U = "CA.900000000000001"
        value = {"contacts": [{"profile": {"name": "Test User", "username": "testuser"}, "user_id": U}],
                 "messages": [{"from_user_id": U, "id": "wamid.test-bsuid-1", "timestamp": "1765000000", "type": "text",
                               "text": {"body": "I want these names on keychains"}}]}
        run(server.process_value, cfg, value)
        got = asyncio.run(sql("SELECT customer_phone, name FROM wa_contacts WHERE customer_phone=$1", U))
        check(len(got) == 1 and got[0]["name"] == "Test User", "the chat is saved under the user ID, not a blank number", got)
        check(not asyncio.run(sql("SELECT 1 FROM wa_messages WHERE customer_phone=''")), "nothing saved without a sender")
        captured = {}

        class FakeClient:
            def __init__(self, *a, **k): pass
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def post(self, url, json=None, headers=None):
                captured.update(json)
                return httpx.Response(200, json={}, request=httpx.Request("POST", url))

        real_client, server.httpx.AsyncClient = server.httpx.AsyncClient, FakeClient
        try:
            run(REAL_WA_POST, {"provider": "meta", "phone_id": "1", "token": "x"}, "messages", {"messaging_product": "whatsapp", "to": U, "type": "text"})
        finally:
            server.httpx.AsyncClient = real_client
        check(captured.get("recipient") == U and "to" not in captured, "replies go to the user ID as 'recipient'", captured)
        o = server.build_order({"order_id": "357000000000000777", "customer_phone": U})
        check(o["customer_phone"] == U, "an order keeps the user ID as the customer", o["customer_phone"])

        print("A set order with one name too few: the answer is added, the saved names stay")
        P, OID, SET = "919000000888", "357000000000000888", "[set: diary, pen] Diary Pen Set"
        cfg3 = {"logical_id": "Test Meesho", "provider": "meta", "phone_id": "1", "token": "x", "bot_mode": "ask"}
        for k, item, charm in (("set-pen", "Pen", ""), ("set-diary", "Diary", "9 (Doctor)")):
            asyncio.run(sql("INSERT INTO orders (id, order_id, product_name, charm, notes, source, channel, created_at, customer_phone) "
                            "VALUES ($1,$2,'Asha | Ravi',$3,$4,'whatsapp','Test Meesho',now(),$5)", k, OID, charm, f"Item: {item}", P))
        saved = lambda: {r["id"]: dict(r) for r in asyncio.run(sql("SELECT * FROM orders WHERE order_id=$1 ORDER BY id DESC", OID))}  # noqa: E731
        miss = server.label_missing(list(saved().values()), SET, 3, None)
        check([e["label"] for e in miss if e["need"]] == ["ST Pen (Set 3)", "Diary (Set 3)"] and
              not any("charm" in e["need"] for e in miss), "only set 3 is asked for; the one charm is for all sets", miss)
        asyncio.run(sql("INSERT INTO wa_contacts (number_label, customer_phone, details_ask, details_ask_at) VALUES ('Test Meesho',$1,$2::jsonb,now()) "
                        "ON CONFLICT (number_label, customer_phone) DO UPDATE SET details_ask=$2::jsonb, details_ask_at=now()",
                        P, json.dumps({"order_id": OID, "entries": miss})))
        run(server.answer_details_ask, cfg3, P, "Pen - Neha")
        run(server.answer_details_ask, cfg3, P, "Diary - Neha")
        rows = saved()
        check({r["product_name"] for r in rows.values()} == {"Asha | Ravi | Neha"} and rows["set-diary"]["charm"] == "9 (Doctor)",
              "Neha is added to both items; Asha and Ravi are still there", rows)
        check(server.label_missing(list(rows.values()), SET, 3, None) == [], "the next label is complete")

        print("New SKUs from labels")
        label = "1 TEST-NEW-9 | Leather Diary with Pen"
        check(server.label_text.label_sku(label) == ("TEST-NEW-9", "flipkart", "Leather Diary with Pen"), "the SKU is read off the label")
        run(server.note_new_skus, {("flipkart", "TEST-NEW-9"): "Leather Diary with Pen"})
        run(server.note_new_skus, {("flipkart", "TEST-NEW-9"): ""})
        rows = run(server.new_skus_list)
        check([(r["sku"], r["seen"], r["title"]) for r in rows] == [("TEST-NEW-9", 2, "Leather Diary with Pen")], "listed once, counted twice", rows)
        names = run(server.product_names)
        pick = names["names"][0]["name"]
        run(server.save_listing, server.ListingIn(shop="Test shop", marketplace="flipkart", sku="test-new-9", products=[{"name": pick}]))
        check(run(server.new_skus_list) == [], "saving the SKU takes it off the list")
        run(server.note_new_skus, {("meesho", "TEST-NEW-8"): "x"})
        run(server.dismiss_new_sku, server.NewSkuKey(marketplace="meesho", sku="TEST-NEW-8"))
        check(run(server.new_skus_list) == [], "dismissed")
        got = run(server.catalogue_listings, "test-new", 50, 0)
        check(got["total"] == 1 and got["listings"][0]["sku"] == "test-new-9", "the saved SKU is in All SKUs", got["total"])

        print("A listing item without a name doesn't break the label download")
        check(server.per_item("Wallet: 5 | Keychain: 3", ["", "wallet"], False) == {"wallet": "5"}, "blank item skipped")
        check(server.per_item("Wallet: 5", [""], False) == {}, "only a blank item: no charm, no crash")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
    print(f"(dropped test schema {SCHEMA})")
print(f"\nALL {passed} CHECKS PASSED")
