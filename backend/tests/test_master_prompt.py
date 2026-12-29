"""Master Prompt rules: extra names / charms (Rs 20 each) marked "(extra)" then "(paid for extra)", a red bold note on
the label when the bot asks back, one .txt heading per Direct on Product item, and a metal keychain's front and back
sides as two lists. Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_master_prompt.py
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

SCHEMA = "charm_test_master_prompt"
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
    print("Extra names")
    WALLET = "[set: wallet] Mens Wallet"
    W = {"sku": "T-W", "products_fixed": "MK Wallet", "items_fixed": "wallet"}
    box = server.product_stamp([row(product_name="Asha | Ravi", charm="5")], WALLET, 1, W)[1]
    check("MK Wallet  Name - Asha, Ravi (extra)  Charm - 5" in box and server.EXTRA_NOTE in box, "a second name on one wallet: (extra) + red note", box)
    check(isinstance(box[box.index(server.EXTRA_NOTE)], server.Alert), "the note is printed red bold")
    check("Asha\r\nRavi (extra)\r\n" in txt([row(product_name="Asha | Ravi")], WALLET), "the .txt lists the extra name marked (extra)")
    paid = row(product_name="Asha | Ravi", charm="5", extra_paid=True)
    box = server.product_stamp([paid], WALLET, 1, W)[1]
    check("MK Wallet  Name - Asha, Ravi (paid for extra)  Charm - 5" in box and server.EXTRA_NOTE not in box, "paid: (paid for extra), no note", box)
    check("Asha\r\nRavi\r\n" in txt([paid], WALLET) and "(extra)" not in txt([paid], WALLET), "paid: the .txt lists the name plainly")
    check(txt([row(product_name="Asha | Ravi", quantity="2")], WALLET, 2).count("\r\n") and
          "(extra)" not in txt([row(product_name="Asha | Ravi", quantity="2")], WALLET, 2), "two wallets, two names: nothing extra")

    print("Extra charms")
    box = server.product_stamp([row(product_name="Asha", charm="5, 7")], WALLET, 1, W)[1]
    check("MK Wallet  Name - Asha  Charm - 5, 7 (extra)" in box and server.EXTRA_NOTE in box, "a second charm on a wallet is extra", box)
    miss = server.label_missing([row(product_name="Asha", charm="5, 7")], WALLET, 1, W)
    check(miss and miss[0]["extra_charms"] == ["7"] and not miss[0]["need"], "the bot is told to ask for Rs 20", miss)
    msg = server.details_ask_text("1", miss)
    check("extra charm 7" in msg and "₹20" in msg and "total ₹20" in msg, "the message names the extra and the charge", msg)
    box = server.product_stamp([row(product_name="Asha", charm="5, 7", quantity="2")], WALLET, 2, W)[1]
    check(server.EXTRA_NOTE not in box, "two wallets with two charms: nothing extra", box)
    box = server.product_stamp([row(product_name="Riya", charm="1, 2, 3", caption="Happy journey")], "[set: passport cover] Caption Cover",
                               1, {"products_fixed": "Caption Passport Cover"})[1]
    check(server.EXTRA_NOTE not in box, "a Caption passport cover takes 3 charms", box)

    print("Missing details")
    box = server.product_stamp([row(product_name="")], WALLET, 1, W)[1]
    check(server.MISSING_NOTE in box, "no name: red note that the customer was asked", box)

    print("One heading per Direct on Product item")
    KADA = "[set: kada] Kada for men"
    t = txt([row(product_name="Vinay")], KADA, 1, {"kada": ["Silver Kada"]}) + txt([row(product_name="Ravi")], KADA, 1, {"kada": ["Golden Kada"]})
    check("SILVER KADA (1)\r\nVinay" in t and "GOLDEN KADA (1)\r\nRavi" in t, "Silver Kada and Golden Kada get their own headings", t)
    blocks = E.txt_blocks_for_page([row(product_name="Vinay")], KADA, 1, "1", {"kada": ["Silver Kada"]}) + \
        E.txt_blocks_for_page([row(product_name="Asha")], WALLET, 1, "2", {"wallet": ["MK Wallet"]}) + \
        E.txt_blocks_for_page([row(product_name="Dev")], "[set: pen] Pen", 1, "3", {"pen": ["ST Pen"]})
    t = E.build_txt(blocks)
    check(t.index("LEATHER STRIP NAMES") < t.index("ST PEN") < t.index("SILVER KADA"), "leather first, then items in their usual order", t)
    check("MK WALLET" not in t, "leather items stay in one leather strip list", t)

    print("Metal keychain front and back")
    MK = "[set: metal keychain] Name keychain"
    t = txt([row(order_id="1", product_name="Dev")], MK) + ""
    check(t == "METAL KEYCHAIN (1)\r\nDev\r\n", "one side: one list", t)
    blocks = E.txt_blocks_for_page([row(product_name="Dev")], MK, 1, "1") + \
        E.txt_blocks_for_page([row(product_name="Asha | 9000000001")], MK, 1, "2") + \
        E.txt_blocks_for_page([row(product_name="Front: Ravi, Back: Home")], MK, 1, "3")
    t = E.build_txt(blocks)
    check(t == "METAL KEYCHAIN (3)\r\nFront Name : Asha\r\nBack Name : 9000000001\r\n\r\nFront Name : Ravi\r\nBack Name : Home\r\n\r\nFront Name : Dev\r\n",
          "each keychain's front name with its back name under it", repr(t))
    t = E.build_txt(blocks + E.txt_blocks_for_page([row(product_name="Zoya")], WALLET, 1, "4"))
    check(t.startswith("LEATHER STRIP NAMES (1)\r\nZoya\r\n\r\nMETAL KEYCHAIN (3)\r\nFront Name : Asha"), "other items stay plain names", repr(t))
    t = E.build_txt(E.txt_blocks_for_page([row(product_name="Front: Asha, Back: Home")], MK, 2, "1"))
    check(t == "METAL KEYCHAIN (2)\r\n" + "\r\n\r\n".join(["Front Name : Asha\r\nBack Name : Home"] * 2) + "\r\n", "quantity 2: the pair twice", repr(t))
    page = E.list_html(E.entries_for_page(1, [row(product_name="Asha | 9000000001")], MK, 1, "") +
                       E.entries_for_page(2, [row(product_name="Dev")], MK, 1, ""), "a.pdf").replace("&nbsp;", " ")
    check("2 pieces" in page and "Front Name : Asha     Back Name : 9000000001   p.1" in page and "Front Name : Dev   p.2" in page and "SIDE" not in page,
          "the list page in front of the labels says the same", page)
    box = server.product_stamp([row(product_name="Asha | 9000000001")], MK, 1, {"products_fixed": "Metal Keychain"})[1]
    check(any("Name - Asha  Back side - 9000000001" in x for x in box) and server.EXTRA_NOTE not in box, "the back side is free", box)

    print("Staff confirm or drop the extra")
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                     json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        H = {"Authorization": f"Bearer {tok}"}
        o = c.post("/api/orders", headers=H, json={"order_id": "357900001111222233", "product_name": "Asha | Ravi", "charm": "5"}).json()
        found = server.label_missing([o], WALLET, 1, W)
        c.portal.call(server.save_extras, found)
        got = dict(c.portal.call(server.db().fetchrow, "SELECT extra_names FROM orders WHERE id=$1", o["id"]))
        check(got["extra_names"] == "Ravi", "the extra name waits for the payment", got)
        r = c.post(f"/api/orders/{o['id']}/extra-charms", headers=H, json={"confirm": False}).json()
        check(r["product_name"] == "Asha" and r["extra_names"] == "" and not r["extra_paid"], "dropped: made with the included name", r)
        o = c.post("/api/orders", headers=H, json={"order_id": "357900001111222244", "product_name": "Asha", "charm": "5, 7"}).json()
        c.portal.call(server.save_extras, server.label_missing([o], WALLET, 1, W))
        r = c.post(f"/api/orders/{o['id']}/extra-charms", headers=H, json={"confirm": True}).json()
        check(r["charm"] == "5, 7 (paid for extra)" and r["extra_paid"], "a label-time extra charm, paid", r)
        box = server.product_stamp([r], WALLET, 1, W)[1]
        check("MK Wallet  Name - Asha  Charm - 5, 7 (paid for extra)" in box and server.EXTRA_NOTE not in box, "the label then says paid", box)
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
