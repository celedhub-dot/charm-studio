"""Owner (24 Dec 2026): Products & SKUs shows every item with its main category and colours, filled by the team; the
label prints a customer's colour the item doesn't come in as a red "Check Colour". Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_item_colours.py
"""
import asyncio
import os
import secrets
import sys
from pathlib import Path

import asyncpg
import fitz
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
SCHEMA = "charm_test_item_colours"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": ""})


async def drop():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    finally:
        await conn.close()


asyncio.run(drop())
import bot_rule as B  # noqa: E402
import catalogue as cat  # noqa: E402
import label_text  # noqa: E402
import label_pdf  # noqa: E402
import order_form as F  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def row(name, charm, colour, notes="", **kw):
    return {"id": "r1", "order_id": "OD100000000000000701", "created_at": "2026-01-01T10:00", "product_name": name, "charm": charm,
            "colour": colour, "notes": notes, "quantity": "", "caption": "", "extra_names": "", "extra_charms": "", "extra_paid": False,
            "extra_pens": "", "source": "whatsapp", **kw}


COMBO = {"sku": "c", "products_fixed": "MK Wallet, Diary, ST Pen", "items_fixed": "wallet, diary, pen", "title": "Combo"}
COVERS = {"sku": "p", "products_fixed": "2 MK Passport Cover", "items_fixed": "2 passport cover", "title": "Covers"}


def stamp(rows, listing):
    return server.product_stamp(rows, label_text.listing_title(listing), 1, listing)


def lines(rows, listing):
    return [x for x in stamp(rows, listing)[1] if "Name - " in x]


try:
    print("The label")
    got = lines([row("Asha", "5", "Wallet: Purple | Diary: Red | Pen: Blue")], COMBO)
    check([x.split("Colour - ")[1] if "Colour - " in x else "" for x in got] == ["Check Colour (Purple)", "", "Red"],
          "each item of a combo by its own list; a pen has no colour", got)
    got = lines([row("Asha | Ravi", "5 | 6", "Black | -")], COVERS)
    check("Colour - Black" in got[0] and "Colour" not in got[1], "a cover without a colour prints none", got)
    got = lines([row("Asha | Ravi", "5 | 6", "Black | Blue | Pink")], COVERS)
    check(all("Colour - Check Colour (Black | Blue | Pink)" in x for x in got), "colours that can't be told apart: check, never left out", got)
    boxes, doc = label_pdf.Boxes(), fitz.open()
    page = doc.new_page()
    boxes.place(page, 40, 40, boxes.make(stamp([row("Asha", "5", "Wallet: Purple | Diary: Red")], COMBO), 300, 8, 700))
    for _ in boxes.finish(doc):
        pass
    doc = fitz.open(stream=doc.tobytes(), filetype="pdf")
    spans = [(s["text"], s["color"]) for b in doc[0].get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]]
    red = " ".join(t.strip() for t, c in spans if c == 0xC0392B)
    check(red == "Check Colour (Purple)", "only the Check Colour words are red", spans)
    if len(sys.argv) > 1:
        doc[0].get_pixmap(dpi=170, clip=fitz.Rect(30, 30, 350, 180)).save(sys.argv[1])

    print("Items, main categories and colours")
    plain = B.clean({})
    same = B.set_item(plain, ["MK Wallet"], "Wallet", "Black, Blue, Brown, Tan, Green, Red, Grey".split(", "))
    check(same == plain, "saving an item as it is changes nothing (no new form)")
    text = F.flow_text(plain["categories"], "")
    r = B.set_item(plain, ["2 Fold Clutch"], "Ladies wallet", ["Pink"])
    L = lambda rule, prod, kind, col: B.label_colour(rule, prod, kind, col, cat.items_in)  # noqa: E731
    check(L(r, "2 Fold Clutch", "clutch", "pink") == "Pink" and L(r, "3 Fold Clutch", "clutch", "pink") == B.CHECK_COLOUR
          and L(r, "3 Fold Clutch", "clutch", "tan") == "Tan", "items sharing a line are changed on their own")
    check(F.flow_text(r["categories"], "") != text, "the form gets the new colour")
    moved = B.set_item(plain, ["Croco Passport Cover"], "Card", ["Black"])
    check(B.item_rules(moved, cat.items_in) == B.item_rules(plain, cat.items_in), "moving an item changes no other item's free names and charms")

    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        H = {"Authorization": f"Bearer {tok}"}
        tok = c.post("/api/account/setup", headers=H, json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        H = {"Authorization": f"Bearer {tok}"}
        d = c.get("/api/catalogue/item-colours", headers=H).json()
        by = {i["name"]: i for i in d["items"]}
        check(set(n for n, _ in cat.PRODUCT_NAMES) <= set(by) and len(d["categories"]) == 16, "every item and all 16 main categories are listed")
        check(by["Imported Wallet"]["also"] == ["Premium Wallet", "Grain Wallet"] and by["Bottle"]["category"] == "" and by["ST Pen"]["state"] == "none",
              "other names go with their item", by["Imported Wallet"])
        put = lambda **b: c.put("/api/catalogue/item-colours", headers=H, json=b)  # noqa: E731
        d = put(name="MK Wallet", category="Wallet", colours=["Black", "Purple", "purple"]).json()
        check(next(i for i in d["items"] if i["name"] == "MK Wallet")["colours"] == ["Black", "Purple"] and "Purple" in d["colours"], "a new colour, once")
        check("Colour - Purple" in lines([row("Asha", "5", "Wallet: Purple")], COMBO)[0], "the label takes it at once")
        d = put(name="Imported Wallet", category="Wallet", colours=["Tan"]).json()
        check("Imported Wallet / Premium Wallet / Grain Wallet: Tan" in server.BOT_RULE["categories"][0]["colours"], "its other names too")
        check(put(name="Nothing Such", category="Wallet", colours=[]).status_code == 404 and put(name="MK Wallet", category="Nope", colours=[]).status_code == 400
              and put(name="MK Wallet", category="Wallet", colours=["Red, Blue"]).status_code == 400, "wrong entries are refused")
        new = lambda **b: c.post("/api/catalogue/categories", headers=H, json=b)  # noqa: E731
        d = new(title="Fridge magnet", names=1, charms=0, colour=True).json()
        check(d["categories"][-1]["title"] == "Fridge magnet" and new(title="fridge  magnet").status_code == 400 and new(title="A, B").status_code == 400,
              "a new main category, once")
        r = c.post("/api/catalogue/items", headers=H, json={"name": "Acrylic Magnet", "name_required": True, "charms": 0, "engraving": "direct",
                                                             "category": "Fridge magnet", "colours": ["White", "Orange"]})
        check(r.status_code == 200, "a new item with its category and colours", r.text)
        d = c.get("/api/catalogue/item-colours", headers=H).json()
        it = next(i for i in d["items"] if i["name"] == "Acrylic Magnet")
        check((it["category"], it["colours"], it["own"]) == ("Fridge magnet", ["White", "Orange"], True), "it is listed with them", it)
        check(cat.items_in("Fridge magnet") == ["acrylic magnet"], "the form's new category is understood as its item")
        both = {"sku": "m", "products_fixed": "MK Wallet, Acrylic Magnet", "items_fixed": "wallet, acrylic magnet", "title": "Combo"}
        got = lines([row("Asha", "5", "Black", "Item: Wallet"), {**row("Ravi", "", "Pink", "Item: Fridge magnet"), "id": "r2"}], both)
        check(got == ["MK Wallet  Name - Asha  Charm - 5  Colour - Black", "Acrylic Magnet  Name - Ravi  Colour - Check Colour (Pink)"], "its label", got)
        check(c.post("/api/catalogue/items", headers=H, json={"name": "Odd Magnet", "category": "Nope"}).status_code == 400
              and "odd magnet" not in server.product_table(), "a wrong category saves nothing")
        c.portal.call(server.load_settings)
        check("Fridge magnet" in [x["title"] for x in server.BOT_RULE["categories"]], "kept after a restart")
        check("Acrylic Magnet" in c.get("/api/catalogue/product-names", headers=H).text, "the item can be picked for a SKU")
        if server.FORM_SYNC["task"]:
            c.portal.call(lambda: server.FORM_SYNC["task"].cancel())
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
