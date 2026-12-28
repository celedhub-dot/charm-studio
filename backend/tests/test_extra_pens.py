"""Extra pens (Rs 40 each) marked "(extra)" on the label and in the .txt until staff confirm the payment, and the
text on a picture staff send read by OCR for the bot. Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_extra_pens.py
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

SCHEMA = "charm_test_extra_pens"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "BOT_REPLY_WAIT_SECONDS": "0", "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "",
                   "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "", "NAME_READ_START_SECONDS": "9999"})


async def drop():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    finally:
        await conn.close()


asyncio.run(drop())

import engraving as E  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def row(**kw):
    return {"order_id": "1", "quantity": "", "notes": "", "charm": "", "caption": "", **kw}


def txt(rows, title, qty=1, products=None):
    return E.build_txt(E.txt_blocks_for_page(rows, title, qty, "1", products))


try:
    print("The bot hears an extra pen")
    check(server.extra_pens_said("please add 2 more pens") == "- | -", "'2 more pens'")
    check(server.extra_pens_said("ek aur pen chahiye") == "-", "'ek aur pen'")
    check(server.extra_pens_said("one extra pen with name Ravi") == "-", "'one extra pen'")
    check(server.extra_pens_said("name Asha, charm 5") == "" and server.extra_pens_said("pen name Asha") == "", "no extra pen asked")
    check(server.merge_extra_pens("- | -", "Asha | Ravi") == "Asha | Ravi", "names fill the pens asked for")
    check(server.merge_extra_pens("Asha", "Ravi") == "Asha | Ravi", "another pen with its name")
    check(server.merge_extra_pens("", "- | -") == "- | -", "new request")

    print("Label and .txt")
    PEN = "[set: pen] Metal Pen"
    o = row(product_name="Meera", extra_pens="Ravi | -")
    box = server.product_stamp([o], PEN, 1, {"products_fixed": "Metal Pen"})[1]
    check("Pen  Name - Ravi (extra)" in box and "Pen  Name - ? (ask the customer) (extra)" in box, "each extra pen (extra)", box)
    check(server.EXTRA_NOTE in box and isinstance(box[box.index(server.EXTRA_NOTE)], server.Alert), "red bold note")
    paid = row(product_name="Meera", extra_pens="Ravi", extra_paid=True)
    box = server.product_stamp([paid], PEN, 1, {"products_fixed": "Metal Pen"})[1]
    check("Pen  Name - Ravi (paid for extra)" in box and server.EXTRA_NOTE not in box, "paid: (paid for extra), no note", box)
    check(any("Pen  Name - Ravi (extra)" in x for x in server.order_stamp(row(product_name="Meera", extra_pens="Ravi"))[1]), "older box too")
    check(any("Pen  Name - Ravi (extra)" in x for x in server.combo_stamp([row(product_name="Meera", extra_pens="Ravi", notes="Item: Wallet")])[1]), "combo box too")
    t = txt([o], PEN)
    check("Ravi (extra)" in t and "(extra pen)" in t, "the .txt lists the pen (extra) and asks for the missing name", repr(t))
    t = txt([paid], PEN)
    check("Ravi\r\n" in t and "(extra)" not in t, "paid: listed plainly", repr(t))
    out = server.label_order({"order_id": "364300000012345678", "product_name": "A | B", "extra_pens": "Ravi"}, ["364300000012345678_2"], 2, 2, 1)
    check(out["extra_pens"] == "", "a bulk order's pens only on its first label")

    print("Saved on the order; staff confirm or drop the payment")
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                     json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        H = {"Authorization": f"Bearer {tok}"}
        made = c.post("/api/orders", headers=H, json={"order_id": "357900001111222255", "product_name": "Asha"}).json()
        msg = c.portal.call(server.save_extra_pens, dict(made), "- | -", "")
        check("\u20b980" in msg and server.EXTRA_PEN_NAME_ASK in msg, "price for 2 pens and the name request", msg)
        msg = c.portal.call(server.save_extra_pens, {**made, "extra_pens": "- | -"}, "Ravi | Dev", "")
        got = c.portal.call(server.db().fetchrow, "SELECT extra_pens, extra_paid FROM orders WHERE id=$1", made["id"])
        check(got["extra_pens"] == "Ravi | Dev" and not got["extra_paid"] and server.EXTRA_PEN_NAME_ASK not in msg, "names saved", dict(got))
        r = c.post(f"/api/orders/{made['id']}/extra-charms", headers=H, json={"confirm": True}).json()
        check(r["extra_pens"] == "Ravi | Dev" and r["extra_paid"], "paid: the pens stay, marked paid", r)
        c.portal.call(server.db().execute, "UPDATE orders SET extra_pens='Ravi', extra_paid=false WHERE id=$1", made["id"])
        r = c.post(f"/api/orders/{made['id']}/extra-charms", headers=H, json={"confirm": False}).json()
        check(r["extra_pens"] == "", "dropped: no extra pen", r)

        print("Text on a staff picture is read for the bot")
        server.WA_ALL.append({"logical_id": "Test Shop Meesho"})
        async def fake_media(cfg, media_id):
            return b"img", "image/jpeg"
        async def fake_ocr(data):
            return "Order ID 357900001111222266\n Name: KAVYA   charm 12"
        server.fetch_media, server.ocr_text = fake_media, fake_ocr
        rec = lambda *a, **k: c.portal.call(lambda: server.record_message(*a, **k))  # noqa: E731
        row_ = rec("Test Shop Meesho", "919000000555", "out", "image", "", "wamid.TESTPIC1",
                   "sent", "staff", media={"media_id": "m1", "media_mime": "image/jpeg"})
        c.portal.call(server.read_staff_picture, "Test Shop Meesho", "919000000555", row_["id"], "m1")
        note = c.portal.call(server.db().fetchval, "SELECT ai_note FROM wa_messages WHERE id=$1", row_["id"])
        check(note == server.STAFF_PICTURE_NOTE + ": Order ID 357900001111222266 Name: KAVYA charm 12", "OCR text kept", note)
        hist = c.portal.call(server.recent_chat, "Test Shop Meesho", "919000000555")
        check(hist and hist[-1]["direction"] == "out" and "KAVYA" in hist[-1]["body"], "the bot's chat history has it", hist)
        row2 = rec("Test Shop Meesho", "919000000555", "in", "image", "", "wamid.TESTPIC2",
                   "received", "customer", media={"media_id": "m2", "media_mime": "image/jpeg"})
        c.portal.call(server.read_staff_picture, "Test Shop Meesho", "919000000555", row2["id"], "m2")
        check(len(c.portal.call(server.recent_chat, "Test Shop Meesho", "919000000555")) == 1, "a customer's picture isn't read this way")
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
