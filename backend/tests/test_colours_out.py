"""Owner (25 Dec 2026): Settings > Charm, Colour & Bot marks an item's colours out of stock: the label says Check Colour
and the bot asks for another colour. Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_colours_out.py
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
SCHEMA = "charm_test_colours_out"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "0", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "",
                   "OCR_URL": "", "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


async def drop():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    finally:
        await conn.close()


asyncio.run(drop())
import label_text  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed, sent = 0, []


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


class Resp:
    status_code = 200

    def json(self):
        return {"messages": [{"id": "wamid.T" + secrets.token_hex(6)}]}


async def fake_post(cfg, path, body):
    sent.append(str((body.get("text") or {}).get("body") or (body.get("interactive") or {}).get("body", {}).get("text") or body.get("type")))
    return Resp()


async def fake_guide(cfg, customer, caption, note=""):
    sent.append(caption)
    return True

server.wa_post, server.send_order_guide = fake_post, fake_guide
SHOP = "Test Shop Meesho"
CFG = {"logical_id": SHOP, "label": SHOP, "provider": "meta", "phone_id": "1", "token": "x", "active": True}
WALLETS = ["Changer Wallet", "Hornbull Wallet", "Imported Wallet", "MK Wallet", "Texture Wallet"]

try:
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                     json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        H = {"Authorization": f"Bearer {tok}"}
        put = lambda out: c.put("/api/catalogue/colours-out", headers=H, json={"out": out})  # noqa: E731
        row = lambda n: next(r for r in c.get("/api/catalogue/item-colours", headers=H).json()["items"] if r["name"] == n)  # noqa: E731

        async def order(oid):
            return [dict(r) for r in await server.db().fetch("SELECT * FROM orders WHERE order_id=$1", oid)]

        def say(phone, text):
            sent.clear()
            c.portal.call(server.db().execute, "INSERT INTO wa_messages (id, number_label, customer_phone, direction, body, created_at) "
                          "VALUES ($1, $2, $3, 'in', $4, now())", secrets.token_hex(8), SHOP, phone, text)
            c.portal.call(server.handle_bot_message, CFG, phone, text)
            return "\n".join(sent)

        def label(colour, products="MK Wallet, Diary", items="wallet, diary"):
            listing = {"sku": "c", "products_fixed": products, "items_fixed": items, "title": "Combo"}
            o = {"id": "r", "order_id": "OD1", "created_at": "2026-01-01T10:00", "product_name": "Asha", "charm": "5", "colour": colour, "notes": "",
                 "quantity": "", "caption": "", "extra_names": "", "extra_charms": "", "extra_paid": False, "extra_pens": "", "source": "whatsapp"}
            return [x.split("Colour - ")[-1] for x in server.product_stamp([o], label_text.listing_title(listing), 1, listing)[1] if "Name - " in x]

        print("Saving")
        check(put({"MK Wallet": ["Black", "Pinkish"]}).status_code == 200 and row("MK Wallet")["out"] == ["Black"], "a colour the item has is marked")
        check(row("Texture Wallet")["out"] == [] and "Black" in row("MK Wallet")["colours"], "other items and the item's own list are unchanged")
        check(put({"No Such Item": ["Black"]}).status_code == 404 and row("MK Wallet")["out"] == ["Black"], "an unknown item is refused")
        check(c.put("/api/catalogue/colours-out", json={"out": {}}).status_code in (401, 403), "sign-in needed")

        print("The label")
        check(label("Wallet: Black | Diary: Red") == ["Check Colour (Black, out of stock)", "Red"], "only the item that is out", label("Wallet: Black | Diary: Red"))
        check(label("Wallet: Blue | Diary: Black") == ["Blue", "Black"], "the diary's black is in stock")
        check(label("Black", "Texture Wallet", "wallet") == ["Black"], "another wallet still has black")

        print("The chat")
        form = lambda oid, items: "\n".join(["Order form", "Quantity: 1", *(["Combo of 2 items"] if "\n" in items else []), f"Order ID: {oid}", items])  # noqa: E731
        one, two = "409000000000000701_1", "409000000000000702_1"
        got = say("919000000801", form(one, "Wallet - Name: Asha, Charm: 5, Colour: Black"))
        check("not available" not in got, "black is left in another wallet: the bot doesn't ask", got)
        check(put({n: ["Black"] for n in WALLETS}).status_code == 200 and row("Changer Wallet")["also"] is not None, "black out in every wallet")
        got = say("919000000802", form(two, "Wallet - Name: Asha, Charm: 5, Colour: Black\nDiary - Name: Ravi, Charm: 7, Colour: Black"))
        check("Black colour is not available right now for Wallet" in got and "Blue" in got.split("another colour:")[-1]
              and "Black" not in got.split("another colour:")[-1] and "for Diary" not in got, "the bot asks once, for the wallet only", got)
        got = say("919000000802", "Black please")
        check("not available" in got, "black again: asked again", got)
        got = say("919000000802", "blue colour please")
        o = c.portal.call(order, two)
        check({x["notes"]: x["colour"] for x in o} == {"Item: Wallet": "Blue", "Item: Diary": "Black"} and "Wallet: Blue" in got, "blue goes to the wallet, the diary keeps black",
              ([x["colour"] for x in o], got))
        check([x["product_name"] for x in o] and "Asha" in str(o) and "Ravi" in str(o), "names stay")
        check("not available" not in say("919000000802", "Thank you"), "not asked again")
        three = "409000000000000703_1"
        got = say("919000000803", form(three, "Wallet - Name: Asha, Charm: 5, Colour: Black"))
        check("not available right now for Wallet" in got, "a single item is asked too", got)
        say("919000000803", "Tan")
        check(c.portal.call(order, three)[0]["colour"] == "Tan", "and changed")

        four = "409000000000000704_1"
        got = say("919000000804", f"Order form\nOrder ID: {four}\nWallet - Name: Asha, Charm: 5, Colour: Black\nDiary - Name: Ravi, Charm: 7")
        check("not available right now for Wallet" in got, "one colour for a whole combo", got)
        c.portal.call(server.db().execute, "UPDATE wa_contacts SET bot_paused_at=now() WHERE customer_phone='919000000804'")
        check(say("919000000804", "Order form\nQuantity: 1\nOrder ID: 409000000000000705_1\nWallet - Name: Asha, Charm: 5, Colour: Black") == "",
              "a paused chat gets nothing")

        print("Back in stock")
        check(put({}).status_code == 200 and server.COLOURS_OUT == {}, "All in stock")
        check(label("Wallet: Black | Diary: Red") == ["Black", "Red"], "the label prints black again")
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
