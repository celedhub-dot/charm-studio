"""Label details: each combo item's own charm ("Sunglass cover: 3"), the colour from the chat on the label, a second
piece's details added (not written over the first), and Meesho-only matching from the first 8+ digits of an Order ID.
Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_label_details.py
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

SCHEMA = "charm_test_label_details"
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
    print("Each combo item gets its own charm")
    COMBO = "[set: clutch, passport cover, leather keychain, sunglasses cover] Clutch combo"
    C4 = {"sku": "T-C4", "products_fixed": "3 Fold Clutch, MK Passport Cover, MK Keychain, Sunglasses Cover",
          "items_fixed": "clutch, passport cover, leather keychain, sunglasses cover"}
    o = row(product_name="Meera", charm="Green clutch: 44 (Bow) | Passport cover: 47 (Indian flag) | Sunglass cover: 3 (King) | Keychain combo: 20 (Eiffel tower)")
    box = server.product_stamp([o], COMBO, 1, C4)[1]
    for want in ("3 Fold Clutch  Name - Meera  Charm - 44 (Bow)", "MK Passport Cover  Name - Meera  Charm - 47 (Indian flag)",
                 "MK Keychain  Name - Meera  Charm - 20 (Eiffel tower)", "Sunglasses Cover  Name - Meera  Charm - 3 (King)"):
        check(want in box, f"listed: {want}", box)
    got = server.per_item("Sunglass cover: 3 | Passport cover: 47", ["passport cover", "sunglasses cover"], False)
    check(got == {"sunglasses cover": "3", "passport cover": "47"}, "'sunglass cover' never takes the passport cover's charm", got)
    check(server.per_item("Wallet: Asha | Keychain: Ravi", ["wallet", "metal keychain"]) == {"wallet": "Asha", "metal keychain": "Ravi"},
          "plain item labels still work")

    print("The colour the customer gave is on the label")
    box = server.product_stamp([row(product_name="Asha", charm="cross", colour="Red")], "Leather Diary", 1, None)[1]
    check(any("Name - Asha" in x and "Colour - Red" in x for x in box), "an item outside the colour-change list shows it too", box)
    box = server.combo_stamp([row(product_name="Asha", charm="5", colour="Black", notes="Item: Wallet")])[1]
    check("Charm: 5 · Colour: Black" in box, "combo box", box)

    print("A second piece's details are added, not written over the first")
    cur = {"product_name": "Ravi", "charm": "20 (Eiffel tower)", "colour": "Blue", "quantity": "2", "caption": "", "notes": ""}
    new = {"product_name": "Asha", "charm": "9 (Doctor)", "colour": "Lavender"}
    check(server.another_piece(cur, new, "Lavender colour purse: keep 9\nName: Asha"), "new name + other colour = the next piece")
    check(server.another_piece({**cur, "quantity": ""}, new, "Lavender purse 9, Asha"), "quantity not known yet: the next piece too")
    check(not server.another_piece({**cur, "quantity": "1"}, new, "Lavender purse 9, Asha"), "a Qty 1 order: a correction")
    check(not server.another_piece(cur, new, "sorry wrong, change it to Lavender, Asha"), "'change' / 'wrong': a correction")
    check(not server.another_piece(cur, {"product_name": "Asha"}, "Name: Asha"), "only a new name: a correction")
    check(not server.another_piece(cur, {"product_name": "Asha", "colour": "blue"}, "Asha blue"), "same colour: a correction")
    two = row(product_name="Ravi | Asha", charm="20 (Eiffel tower) | 9 (Doctor)", colour="Blue | Lavender", quantity="2")
    box = server.product_stamp([two], "[set: passport cover] Passport cover", 2, {"products_fixed": "Croco Passport Cover"})[1]
    check(any("Name - Ravi  Charm - 20 (Eiffel tower)  Colour - Blue" in x for x in box)
          and any("Name - Asha  Charm - 9 (Doctor)  Colour - Check Colour (Lavender" in x for x in box),
          "each cover with its own details (a Croco cover doesn't come in Lavender: Check Colour)", box)

    print("Meesho: the first 8+ digits of the Order ID find the order; Flipkart needs the whole ID")
    saved = [{"id": "m", "order_id": "364300000012"}, {"id": "f", "order_id": "OD43910000"}]
    m = server.match_orders(["364300000012345678_1"], saved)
    check([o["id"] for o in m] == ["m"] and server.label_status(["364300000012345678_1"], m) == "matched", "Meesho label: matched")
    check(server.partial_digits(["364300000012345678_1"], m) == 12, "the card says it matched on the 12 digits given")
    check(server.match_orders(["364300000099345678_1"], saved) == [], "a different digit: no match")
    check(server.match_orders(["OD439100000012345678"], saved) == [], "Flipkart label: a cut-off ID never matches")
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
