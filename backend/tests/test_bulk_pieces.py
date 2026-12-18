"""Bulk orders: one Order ID, several pieces, each with its own name and charm (7 diaries for 7 people).

Runs the real app against a throwaway Postgres schema ("charm_test_bulk"). The AI and WhatsApp are faked.

    cd backend
    .venv/Scripts/python.exe tests/test_bulk_pieces.py
"""
import asyncio
import os
import secrets
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_bulk"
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
import server  # noqa: E402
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


SENT, TURNS = [], []


async def fake_send(cfg, customer, text, *a, **k):
    SENT.append(text)


async def fake_turn(*a, **k):
    return TURNS.pop(0)


async def same(text, language):
    return text


server.send_wa, server.ai_bot_turn, server.localize_reply = fake_send, fake_turn, same
P = server.piece_charms
NAMES = "Neeraja | Vrushali | Aishwarya | Prem | Sailee | Rehan | Christophoni"
IN_ORDER = "11 (Small camera) | 44 (Bow) | 3 (King) | 14 (Pirates) | 16 (Horse) | 29 (Navigator) | 37 (Guitar)"

print("Order IDs are saved as numbers only")
I = server.clean_order_id
check(I("OD439166639879601100") == I("od 439166639879601100") == I("Order #OD439166639879601100") == "439166639879601100", "other numbers: digits only")
F = "CELED HUB Flipkart"
check(I("OD439166639879601100", F) == I("439166639879601100", F) == I("Order #od 439166639879601100", F) == "OD439166639879601100"
      and I("357444445555666677_1", F) == "357444445555666677_1", "a Flipkart number: always with OD (8 Dec rule)")
check(I("357444445555666677_1") == "357444445555666677_1" and I("wa-1a2b") == "wa-1a2b" and I("S-400") == "S-400", "Meesho IDs and placeholders as before")
check(server.norm_id("OD439166639879601100") == server.norm_id("#439166639879601100"), "the same order with and without OD")
D = server.detect_ids
check(D("Order ID _OD339000000000000100") == D("1-Order id_OD339000000000000100 / 2-Name _ Sakshi") == D("My orderOD339000000000000100")
      == D("1.IOD339000000000000100 / 2 resmi") == D("Order ID : OD339000000000000100Name on wallet") == ["OD339000000000000100"]
      and D("GOOD morning") == [], "a Flipkart ID stuck to a word or underscore is found, without the word")
row = [{"id": "x", "order_id": "439166639879601100", "product_name": "Asha"}]
check([m["id"] for m in server.match_orders(["OD439166639879601100"], row)] == ["x"] and server.partial_digits(["OD439166639879601100"], row) == 0
      and server.match_orders(["OD439166639879601101"], row) == [], "a label that prints OD finds it; one wrong digit doesn't")

print("Charms follow the names")
check(P(NAMES, "Prem: 14 | rehan: 29 | Christophoni: 37 | Neeraja: 11 | Aishwarya: 3 | Vrushalo: 44 | Sailee: 16") == IN_ORDER,
      "sent in another order, with a typo: each charm goes to its own name")
check(P(NAMES, IN_ORDER) == IN_ORDER, "already in order: unchanged")
check(P("Asha | Ravi", "11, 44") == "11 (Small camera) | 44 (Bow)" and P("Asha | Ravi", "Ravi: 44") == "- | 44 (Bow)", "a plain list; a piece without a charm yet")
check(P("Asha | Ravi", "Ravi: 3", "11 (Small camera) | 44 (Bow)") == "11 (Small camera) | 3 (King)", "changing one person's charm keeps the others")
check(P("Asha | Ravi", "11") == "11" and P("Asha | Ravi", "11 | 44 | 3") == "11 | 44 | 3" and P("Asha | Ravi", "Ravi: 5 | Zed: 6") == "Ravi: 5 | Zed: 6",
      "one charm for all, or a list that doesn't add up: never guessed")
check(P("Wallet: A | Keychain: B", "Wallet: 11 | Keychain: 4") == "Wallet: 11 | Keychain: 4" and P("Riya", "11, 44") == "11, 44", "combos and single orders are left alone")
f = {"product_name": "", "charm": "Prem: 14 | Asha: 11"}
server.apply_charm(f)
f["product_name"] = "Asha | Prem"
server.apply_charm(f)
check(f["charm"] == "11 (Small camera) | 14 (Pirates)", "charms sent before the names", f)
q = server.missing_questions({"order_id": "357000000000000201", "product_name": "Asha | Ravi", "_product": "Diary"})
check(server.PIECE_CHARM_QUESTION in q and "Asha -\nRavi -" in q, "the bot asks for a charm per name", q)
old = {"order_id": "357000000000000201", "product_name": NAMES, "charm": "Neeraja: 11 | Vrushali: 44 | Aishwarya: 3 | Prem: 14 | Sailee: 16 | Rehan: 29 | Christophoni: 37", "quantity": "7"}
lab = server.label_order(old, ["357000000000000201_4"], 4, 7, 1)
check(lab["product_name"] == "Prem" and lab["charm"] == "14 (Pirates)", "label 4 prints Prem and only Prem's charm, also for orders saved before", lab)

print("Charms that are out of stock (9 and 20 at first)")
f = {"product_name": "Asha", "charm": "9", "_product": "Wallet", "order_id": "357000000000000201"}
server.apply_charm(f)
check("charm" not in f and "Charm 9 (Doctor) is not available right now. Please send another charm number from the chart." in server.missing_questions(f),
      "never saved; the bot asks for another", f)
f["charm"] = "44"
server.apply_charm(f)
check(f["charm"] == "44 (Bow)" and "_charm_out" not in f, "the next one is taken", f)
f = {"product_name": "Asha | Ravi | Meena", "charm": "Ravi: 9 | Asha: 11 | Meena: 20", "_product": "Diary", "order_id": "357000000000000201"}
server.apply_charm(f)
check("are not available" in server.missing_questions(f) and "for: Ravi, Meena." in server.missing_questions(f), "bulk: asks only for the people who need another", server.missing_questions(f))
g = dict(f, charm="3, 44")
server.apply_charm(g)
check(g["charm"] == "11 (Small camera) | 3 (King) | 44 (Bow)", "a plain answer fills those two; Asha keeps hers", g)
g = dict(f, charm="5")
server.apply_charm(g)
check(g["charm"] == "11 (Small camera) | 5 (Infinite love) | 5 (Infinite love)", "one number for both", g)
f = {"_items": "wallet,passport cover", "_product": "Wallet and passport cover", "order_id": "357000000000000201",
     "product_name": "Wallet: Asha | Passport cover: Asha", "charm": "Wallet: 52 | Passport cover: 46, 9"}
server.apply_charm(f)
check("charm" not in f and "for: Passport cover." in server.missing_questions(f), "combo: asks only for the item that needs another", server.missing_questions(f))
g = dict(f, charm="5")
server.apply_charm(g)
check(g["charm"] == "Wallet: 52 (Om) | Passport cover: 46 (Heart), 5 (Infinite love)", "combo: the charms already chosen are kept", g)
g = dict(f, charm="Passport cover: 3")
server.apply_charm(g)
check(g["charm"] == "Wallet: 52 (Om) | Passport cover: 3 (King)", "combo: or a new choice for that item", g)
f = {"product_name": "Asha", "charm": "46, 9", "_product": "Passport cover", "order_id": "357000000000000201"}
server.apply_charm(f)
f["charm"] = "5"
server.apply_charm(f)
check(f["charm"] == "46 (Heart), 5 (Infinite love)", "two charms on one item: the good one stays", f)
check("out of stock now, never offer these: 9, 20" in server.chart_for_ai(), "the AI knows too")

print("Engraving file: combos and couple sets")
E = server.engraving
SET4 = "Premium Customized Gift Set of Wallet, Sunglasses Cover, Keychain & Passporrt Cover 4 in one Combo Pack (Tan)"


def txt(rows, title, qty=1):
    return [(sec, [x for x in lines if x]) for sec, lines in E.txt_blocks_for_page([{"order_id": "1", "quantity": "", "notes": "", **r} for r in rows], title, qty, "1")]


one_each = [("leather", ["Asha"])] * 3 + [("metal", ["Asha"])]
check(set(server.cat.items_in(SET4)) == {"passport cover", "wallet", "sunglasses cover", "metal keychain"}, "'Passporrt Cover' in a listing is still a passport cover")
got = txt([{"product_name": "Asha", "quantity": "4", "notes": "Item: Keychain; Item: Passport cover"}, {"product_name": "Asha", "notes": "Item: Sunglasses cover"},
           {"product_name": "Asha", "notes": "Item: Wallet"}], SET4)
check(got == one_each, "4-in-1 set where the customer said '4 items': one of each, not 4 keychains", got)
two = txt([{"product_name": "Asha", "notes": "Item: Wallet"}], SET4, 2)
check([s for s, _ in two].count("leather") == 2 and [s for s, _ in two].count("missing") == 3,
      "two sets ordered, only the wallet named: two wallets, the other items listed as missing (the bot asks)", two)
got = txt([{"product_name": "Asha", "notes": "Item: Diary"}], "Trendy Customised Name Diary & Pen Combo Set")
check(sorted(x[0] for x in got) == ["diary", "missing"] and ("missing", ["1 (pen)"]) in got,
      "an item the order's rows don't cover is listed as missing, not with another item's name", got)
got = txt([{"product_name": "Asha", "notes": "Item: Wallet"}, {"product_name": "Ravi", "notes": "Item: Keychain"}], SET4)
check([x for x in got if x[0] == "missing"] == [("missing", ["1 (passport cover)"]), ("missing", ["1 (sunglasses cover)"])], "different names: the forgotten items are listed as missing, never guessed", got)
DUO = "Premium Leather Gift Box | Engraved Wallet and Keychain Combo for Men"
for typed in ("Asha,wallet | Ravi,keychain", "Wallet: Asha | Keychain: Ravi", "Asha (wallet) | Ravi (keychain)"):
    check(txt([{"product_name": typed}], DUO) == [("leather", ["Asha"]), ("metal", ["Ravi"])], f"each item its own name: {typed}", txt([{"product_name": typed}], DUO))
check(txt([{"product_name": "Wallet: Asha | Keychain: Ravi"}], SET4)[0] == ("missing", ["1 (passport cover)"]), "an item without a name of its own is missing, not given somebody else's")
PAIR = "Premium 2-in-1 Gift Set for Men & Women | Engraved Leather Wallet with Stylish Pouch"
check(txt([{"product_name": "Man: Ustak | Woman: Roshu"}], PAIR) == [("leather", ["Ustak"]), ("leather", ["Roshu"])], "couple set: a line per piece, without 'Man:'")
check(txt([{"product_name": "Mr. Joydeb | Mrs. Suparna", "quantity": "1"}], "Couple Passport Cover Combo") == [("leather", ["Mr. Joydeb"]), ("leather", ["Mrs. Suparna"])], "'Mr.' and 'Mrs.' belong to the name")
check(txt([{"product_name": "Asha | Ravi", "quantity": "2"}], "Name Diary", 2) == [("diary", ["Asha"]), ("diary", ["Ravi"])], "two diaries with two names: each once")
check(txt([{"product_name": "Asha", "quantity": "2"}], "Name Diary", 2) == [("diary", ["Asha"])] * 2 and txt([{"product_name": "Front: A | Back: B"}], "Metal Keychain") == [("metal#front", ["A"]), ("metal#back", ["B"])],
      "one name for two; a keychain's front side and its back side go to their own lists")
print("Two-sided pieces: a pack of keychains, each with its own front and back")
FB = " | ".join(f"Front: SP Living / 9000000000, Back: {f}" for f in ("Ground Floor", "1st Floor", "2nd Floor"))
got = txt([{"product_name": FB}], "Catchy Customized Keychain Metal pack of 5")
check(got == [b for f in ("Ground Floor", "1st Floor", "2nd Floor") for b in (("metal#front", ["SP Living 9000000000"]), ("metal#back", [f]))],
      "a line per keychain: front in the front list, back in the back list", got)
check(txt([{"product_name": "Front: Asha, Back: Ravi"}], "Metal Keychain") == txt([{"product_name": "Front - Asha | Back - Ravi", "quantity": "2"}], "Metal Keychain", 1)[:2]
      == txt([{"product_name": "Asha (one side) | Ravi (other side)"}], "Metal Keychain") == [("metal#front", ["Asha"]), ("metal#back", ["Ravi"])], "one keychain with two sides, however it was written")
check(txt([{"product_name": FB}], "") == [("unknown" + x[0][5:], x[1]) for x in got], "the words Front and Back are never engraved, also when the product isn't known")
check(txt([{"product_name": "Asha | Ravi"}], "Metal Keychain pack of 2") == [("metal", ["Asha"]), ("metal", ["Ravi"])], "two keychains with a name each")
check(server.name_parts("Front: Asha, Back: Ravi") == ["Front: Asha, Back: Ravi"] and len(server.name_parts(FB)) == 3, "a comma between two sides doesn't make two pieces")
box = [x for x in server.order_stamp({"product_name": FB, "quantity": "3"})[1] if x != server.PANEL_NOTE]
check(box[0] == "1. Front: SP Living / 9000000000, Back: Ground Floor" and box[2].startswith("3. ") and "2nd Floor" in box[2], "the label's box has a line for each", box)
box = [x for x in server.order_stamp({"product_name": "Asha | Ravi", "charm": "11 (Small camera) | -"})[1] if x != server.PANEL_NOTE]
check(box[0] == "1. Asha  ·  11 (Small camera)" and box[1] == "2. Ravi", "with its own charm", box)

lines = [x for x in server.combo_stamp([{"product_name": "Asha", "notes": "Item: Keychain; Item: Passport cover"}])[1] if x != server.PANEL_NOTE]
check(lines[0] == "Keychain + Passport cover: Asha", "the label's box names both items", lines)

try:
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers=H(tok), json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        o = c.post("/api/orders", headers=H(tok), json={"order_id": "357000000000000201", "product_name": NAMES, "quantity": "7", "notes": "Item: Diary",
                                                         "channel": "Shop", "customer_phone": "919000000011", "source": "whatsapp"}).json()

        def says(charm):
            row = asyncio.run(sql("SELECT * FROM orders WHERE id=$1", o["id"]))[0]
            TURNS.append(({"charm": charm}, "collect", ""))
            c.portal.call(server.follow_up, {"logical_id": "Shop"}, "919000000011", row, "my charms", [], "English")
            return asyncio.run(sql("SELECT charm FROM orders WHERE id=$1", o["id"]))[0]["charm"]

        print("Flipkart orders in the app")
        fk = c.post("/api/orders", headers=H(tok), json={"order_id": "439166639879601100", "product_name": "Asha", "channel": F, "customer_phone": "919000000012"}).json()
        check(fk["order_id"] == "OD439166639879601100", "a Flipkart order sent without OD is saved with OD")
        for q in ({"q": "OD439166639879601100"}, {"q": "4391666398"}, {"order_id": "OD4391666398"}, {"order_id": "od4391"}, {"q": "OD4391"}):
            got = [x["id"] for x in c.get("/api/orders", headers=H(tok), params=q).json()]
            check(got == [fk["id"]], f"found by {q}", got)
        check([r["details"]["order_id"] for r in c.get("/api/customer-data", headers=H(tok), params={"order_id": "439166639879601100"}).json()["rows"]] == ["OD439166639879601100"], "Customer Data too")
        again = c.portal.call(server.save_extracted_order, F, "919000000012", {"order_id": "439166639879601100", "charm": "11"})
        check(again["id"] == fk["id"], "the same ID typed without OD fills the same order, no second one")
        late = c.portal.call(lambda: server.fill_late_details(F, "919000000012", {"order_id": "439166639879601100", "colour": "Black"}))
        check(late and late["colour"] == "Black", "late details sent without OD reach it")
        for oid, ch, name in (("439166639879601177", F, "old1"), ("OD357144445555666677", "CELED HUB Meesho", "old2"), ("357144445555666678", "CELED HUB Meesho", "old3")):
            asyncio.run(sql("INSERT INTO orders (id, order_id, product_name, channel, created_at) VALUES ($1,$2,'Old',$3, now())", name, oid, ch))
        c.portal.call(server.clean_saved_order_ids)
        got = {r["id"]: r["order_id"] for r in asyncio.run(sql("SELECT id, order_id FROM orders WHERE id LIKE 'old%'"))}
        check(got == {"old1": "OD439166639879601177", "old2": "357144445555666677", "old3": "357144445555666678"},
              "at start-up saved Flipkart orders get OD back; other numbers stay digits only", got)

        print("The customer sends charms after the order is saved")
        check(says("Prem: 14 | Rehan: 29 | Christophoni: 37 | Neeraja: 11 | Aishwarya: 3 | Vrushalo: 44 | Sailee: 16") == IN_ORDER, "saved in the order of the names")
        check("Prem: 14 (Pirates)" in SENT[-1] and "Neeraja: 11 (Small camera)" in SENT[-1], "the reply says whose charm is which", SENT[-1])
        check(says("Vrushali: 5") == IN_ORDER.replace("44 (Bow)", "5 (Infinite love)"), "'Vrushali 5' changes only hers")

        n = len(SENT)
        kept = says("Prem: 9 | Sailee: 1")
        check(kept.split(" | ")[3] == "14 (Pirates)" and kept.split(" | ")[4] == "1 (Plane)", "a change to an out-of-stock charm keeps the old one; the other change is saved", kept)
        check(len(SENT) == n + 1 and "for: Prem." in SENT[-1], "one reply, asking for Prem's", SENT[-1])

        print("A bulk enquiry after a single order is saved")
        one = c.post("/api/orders", headers=H(tok), json={"order_id": "357000000000000401", "product_name": "Cmde Test Singh", "colour": "Black", "quantity": "1",
                                                           "channel": "Shop", "customer_phone": "919000000014", "source": "whatsapp"}).json()
        chat = [{"direction": "in", "body": "I have bulk order"}, {"direction": "in", "body": "Cdr A Test\nCdr B Test"}, {"direction": "in", "body": "Total 27 piece hai..."}]

        def later(text, understood, history):
            row = asyncio.run(sql("SELECT * FROM orders WHERE id=$1", one["id"]))[0]
            TURNS.append((understood, "collect", ""))
            c.portal.call(server.follow_up, {"logical_id": "Shop"}, "919000000014", row, text, history, "English")
            return asyncio.run(sql("SELECT colour, product_name, quantity FROM orders WHERE id=$1", one["id"]))[0]

        n = len(SENT)
        got = later("Mix colours kar dena diary ke", {"colour": "Mixed colours"}, chat)
        check(dict(got) == {"colour": "Black", "product_name": "Cmde Test Singh", "quantity": "1"}, "the saved order keeps its colour", dict(got))
        check(len(SENT) == n + 1 and "team will reply" in SENT[-1] and "357000000000000401 stays" in SENT[-1], "the customer is told the team answers the bulk order", SENT[-1:])
        flag = asyncio.run(sql("SELECT inquiry_status, inquiry_reason FROM wa_contacts WHERE customer_phone='919000000014'"))
        check(not flag or flag[0]["inquiry_reason"] == "additional_quantity", "and staff see it as a bulk enquiry", flag)
        check(later("Is order ka colour Brown kar do", {"colour": "Brown"}, chat)["colour"] == "Brown", "a change that names their order still works")
        check(later("Green", {"colour": "Green"}, [{"direction": "in", "body": "Which colours do you have?"}])["colour"] == "Green", "no bulk talk: changes work as before")
        check("|" in says("Prem: 14 | Rehan: 29 | Christophoni: 37 | Neeraja: 11 | Aishwarya: 3 | Vrushalo: 44 | Sailee: 16"), "the 7-name bulk order itself can still be changed")

        print("'Passport cover is also there' after a combo is saved")
        for item, charm in (("Wallet", "4 (King)"), ("Keychain", "")):
            c.post("/api/orders", headers=H(tok), json={"order_id": "357000000000000301", "product_name": "Asha", "charm": charm, "notes": f"Item: {item}", "colour": "Tan",
                                                        "channel": "Shop", "customer_phone": "919000000013", "source": "whatsapp"})

        def combo(understood):
            rows = asyncio.run(sql("SELECT * FROM orders WHERE order_id='357000000000000301' ORDER BY created_at"))
            TURNS.append((understood, "collect", ""))
            c.portal.call(server.follow_up, {"logical_id": "Shop"}, "919000000013", rows[-1], "Passport cover is also there", [], "English")
            return {r["notes"]: (r["product_name"], r["charm"], r["quantity"]) for r in asyncio.run(sql("SELECT * FROM orders WHERE order_id='357000000000000301'"))}

        rows = combo({"notes": "Item: Keychain; Item: Passport cover"})
        check(rows == {"Item: Wallet": ("Asha", "4 (King)", ""), "Item: Keychain": ("Asha", "", ""), "Item: Passport cover": ("Asha", "4 (King)", "")},
              "the passport cover gets its own row with the name and charm", rows)
        check("Passport cover: Asha, charm 4 (King)" in SENT[-1], "and the customer is told", SENT[-1])
        rows = combo({"quantity": "3"})
        check(all(r[2] == "" for r in rows.values()) and len(rows) == 3, "'3 items' isn't 3 of one item", rows)
        rows = combo({"notes": "Item: Passport cover; gift wrap"})
        check(len(rows) == 3 and any("gift wrap" in n and n.count("Item:") == 1 for n in rows), "an item already there isn't added again; other notes are kept", rows)

        print("The setting")
        bot = c.get("/api/settings", headers=H(tok)).json()["bot"]
        check(bot["charms_out"] == "9, 20", "starts with 9 and 20", bot["charms_out"])
        old_page = {k: v for k, v in bot.items() if k != "charms_out"}
        check(c.put("/api/settings/bot", headers=H(tok), json=old_page).json()["bot"]["charms_out"] == "9, 20", "saving from an older page keeps the list")
        check(c.put("/api/settings/bot", headers=H(tok), json={**bot, "charms_out": "44,  3, 3"}).json()["bot"]["charms_out"] == "3, 44" and server.charms_out() == [3, 44], "staff can change it")
        check(c.put("/api/settings/bot", headers=H(tok), json={**bot, "charms_out": "99"}).status_code == 400, "a number not on the chart is refused")
        check(c.put("/api/settings/bot", headers=H(tok), json={**bot, "charms_out": ""}).json()["bot"]["charms_out"] == "" and server.charms_out() == [], "empty: everything in stock")

        print("Staff edit in the chat")
        r = c.patch(f"/api/orders/{o['id']}", headers=H(tok), json={"product_name": "Asha | Ravi", "charm": "11 | 44"}).json()
        check(r["charm"] == "11 (Small camera) | 44 (Bow)", "typed numbers get the chart's names", r["charm"])
        r = c.patch(f"/api/orders/{o['id']}", headers=H(tok), json={"product_name": "Asha | Ravi", "charm": "- | 44"}).json()
        check(r["charm"] == "- | 44 (Bow)", "a piece can be left without a charm", r["charm"])
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(sql(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
