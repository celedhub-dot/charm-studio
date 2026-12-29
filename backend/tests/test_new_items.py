"""'+ New Item' on Products & SKUs: a product name with its name / charm / engraving needs.

Runs the real app against a throwaway Postgres schema ("charm_test_new_items") in the database from backend/.env.
Made-up product names only.

    cd backend
    .venv/Scripts/python.exe tests/test_new_items.py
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

SCHEMA = "charm_test_new_items"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123",
                   "RESET_PASSWORD": "", "WA_NUMBERS": "", "ANTHROPIC_API_KEY": ""})


async def drop_schema():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    await conn.close()


asyncio.run(drop_schema())

import catalogue as cat  # noqa: E402
import engraving  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed, failures = [], []


def check(label, cond, extra=""):
    (passed if cond else failures).append(label)
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {extra}"))


def H(t):
    return {"Authorization": f"Bearer {t}"}


try:
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers=H(tok), json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]

        def add(**body):
            return c.post("/api/catalogue/items", headers=H(tok), json=body)

        # a built-in kind named in it, with the same needs: works like that item
        r = add(name="Royal  Wallet", name_required=True, charms=1, engraving="leather")
        check("Royal Wallet works like a wallet", r.status_code == 200 and r.json()["item"] == "wallet", r.text)
        r = add(name="Kids Bottle", name_required=True, charms=0, engraving="direct")
        check("Kids Bottle works like a bottle", r.json().get("item") == "bottle", r.text)
        # different needs from the built-in kind: an item of its own
        r = add(name="Leather Laptop Sleeve", name_required=True, charms=2, engraving="leather")
        d = r.json()
        check("a new leather item is its own item", d.get("item") == "leather laptop sleeve" and d["charms"] == 2
              and d["engraving"] == "Leather Strip", d)
        r = add(name="Name Plate", name_required=True, charms=0, engraving="direct")
        check("a new direct item", r.json().get("item") == "name plate" and r.json()["engraving"] == "Direct on Product", r.text)
        r = add(name="Gift Ribbon", name_required=False, charms=3, engraving="leather")
        check("no name: a plain item, no charms", r.json().get("item") == "plain item" and r.json()["charms"] == 0, r.text)
        check("a name already in the list is refused", add(name="mk wallet", charms=1).status_code == 409)
        check("a name twice is refused", add(name="Royal Wallet", charms=1).status_code == 409)

        # every item shows in the product names list (the dropdowns), with its needs
        names = {n["name"]: n for n in c.get("/api/catalogue/product-names", headers=H(tok)).json()["names"]}
        check("new items are in the dropdown list", all(n in names for n in ("Royal Wallet", "Kids Bottle", "Leather Laptop Sleeve",
                                                                             "Name Plate", "Gift Ribbon")), sorted(names))
        check("the list shows charms and engraving", names["Leather Laptop Sleeve"]["charms"] == 2
              and names["Name Plate"]["engraving"] == "Direct on Product" and names["MK Wallet"]["engraving"] == "Leather Strip",
              names["Leather Laptop Sleeve"])

        # an SKU can hold the new items
        r = c.put("/api/catalogue/listing", headers=H(tok), json={"shop": "Test", "marketplace": "meesho", "sku": "T-SLEEVE-PLATE",
                                                                   "products": [{"name": "Leather Laptop Sleeve"}, {"name": "Name Plate"}]})
        check("an SKU saves with the new items", r.status_code == 200 and r.json()["items_fixed"] == "leather laptop sleeve, name plate", r.text)
        title = cat.product_text(r.json())
        check("the bot asks a name and charm for the set", cat.needs_for(title)["name"] and cat.needs_for(title)["charm"], cat.needs_for(title))
        check("2 charms included for the sleeve", server.free_charms("leather laptop sleeve", False) == 2)
        blocks = engraving.txt_blocks_for_page([{"order_id": "1", "product_name": "Asha", "notes": "", "quantity": ""}], title, 1, "1")
        secs = [s for s, _ in blocks]
        check("engraving.txt: the sleeve on the leather strip, the plate under its own heading",
              secs == ["leather", "name plate"], blocks)
        check("the new heading is in the txt file", "NAME PLATE (1)" in engraving.build_txt(blocks), engraving.build_txt(blocks))

    # after a restart the new items still work (loaded from the database)
    cat.NEEDS.pop("name plate", None)
    server.CUSTOM_CHARMS.clear()
    with TestClient(server.app) as c:
        check("custom items load again at start", cat.NEEDS.get("name plate") == (True, False)
              and server.free_charms("leather laptop sleeve", False) == 2)
finally:
    asyncio.run(drop_schema())

print()
print(f"ALL {len(passed)} CHECKS PASSED" if not failures else f"{len(failures)} FAILED: {failures}")
sys.exit(1 if failures else 0)
