"""Products & SKUs search: every word in any order, product ID, item types, short forms (kc, pp), spelling slips,
best match first, filters, and the New-from-labels list narrowed the same way. Made-up SKUs and IDs.

    cd backend
    .venv/Scripts/python.exe tests/test_product_search.py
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

SCHEMA = "charm_test_product_search"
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


import product_search as PS  # noqa: E402


def L(sku, title, products="", market="meesho", shop="Test Shop", pid=None, active=True, items=""):
    return {"shop": shop, "marketplace": market, "product_id": pid or "pid-" + sku, "sku": sku, "title": title,
            "items": items, "items_fixed": "", "products_fixed": products, "active": active}


ROWS = [
    L("Green Clutch, passport cover, sunglass cover,& Keychain Combo", "Casual Green Leather Wallet (Pack of 4)",
      "3 Fold Clutch, MK Passport Cover, MK Keychain, Sunglasses Cover", "flipkart", pid="LSTTEST0001"),
    L("TST-BLUE-DIARY", "Personalized Name Leather Diary (Blue)", "Leather Diary"),
    L("TST-WALLET-BLK", "Premium Mens Wallet Black", "MK Wallet"),
    L("TST-KEY-RING", "Custom Engraved Key Chain with Name", "", items="metal keychain"),
    L("TST-SUN-01", "Sunglass Cover with Name", "Sunglasses Cover", active=False),
    L("TST-WALLET", "Wallet", "MK Wallet", "flipkart", shop="Other Shop"),
]
VOCAB = PS.vocabulary(ROWS)


def skus(q, rows=ROWS):
    return [r["sku"] for r in PS.search(rows, q, VOCAB)[0]]


try:
    print("Every word, in any order")
    check(skus("clutch green combo")[0].startswith("Green Clutch"), "'clutch green combo' finds the green clutch combo", skus("clutch green combo"))
    check(skus("diary blue") == ["TST-BLUE-DIARY"], "'diary blue'")
    check(skus("diary black") == [], "a word that isn't there: no match")

    print("Product ID, item types, short forms, spelling slips")
    check(skus("LSTTEST0001")[0].startswith("Green Clutch"), "by product ID")
    check("TST-KEY-RING" in skus("keychain"), "'keychain' finds 'Key Chain' and the item type")
    check("TST-KEY-RING" in skus("kc"), "'kc' is keychain")
    check(skus("pp cover")[0].startswith("Green Clutch"), "'pp cover' is passport cover")
    check("TST-SUN-01" in skus("sunglass"), "'sunglass' finds sunglasses")
    check("TST-KEY-RING" in skus("keychian"), "'keychian' (slip) finds keychain")
    check("TST-WALLET-BLK" in skus("walet") and "TST-WALLET-BLK" in skus("wallets"), "'walet' and 'wallets' find wallet")

    print("Best match first")
    check(skus("tst-wallet")[0] == "TST-WALLET", "the exact SKU first", skus("tst-wallet"))
    check(skus("TST-WALLET-B")[0] == "TST-WALLET-BLK", "then an SKU starting with it")
    got = skus("wallet")
    check(got.index("TST-WALLET-BLK") < got.index("Green Clutch, passport cover, sunglass cover,& Keychain Combo"),
          "a word in the SKU beats a word only in the title", got)
    check(PS.search(ROWS, "kc", VOCAB)[1] == [["kc", "keychain"]], "the forms used are returned (for highlighting)")

    print("Endpoints: filters, and New from labels narrowed the same way")
    with TestClient(server.app) as c:
        tok = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = c.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                     json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        H = {"Authorization": f"Bearer {tok}"}
        ins = ("INSERT INTO catalogue_products (shop, marketplace, product_id, sku, title, items, items_fixed, products_fixed, active) "
               "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)")
        c.portal.call(server.db().executemany, ins, [tuple(r[k] for k in ("shop", "marketplace", "product_id", "sku", "title", "items",
                                                                          "items_fixed", "products_fixed", "active")) for r in ROWS])
        c.portal.call(server.db().execute, "INSERT INTO label_new_skus (marketplace, sku, title) VALUES "
                      "('meesho','TST-NEW-KC','Custom keychain'),('flipkart','TST-NEW-PEN','Metal pen')")
        c.portal.call(server.load_catalogue)
        get = lambda **p: c.get("/api/catalogue/listings", headers=H, params=p).json()  # noqa: E731
        r = get(q="wallet")
        check(r["total"] >= 2 and r["listings"][0]["sku"] in ("TST-WALLET", "TST-WALLET-BLK"), "search", r["total"])
        check([x["sku"] for x in get(q="wallet", marketplace="flipkart", shop="Other Shop")["listings"]] == ["TST-WALLET"], "marketplace + shop")
        check([x["sku"] for x in get(status="inactive")["listings"]] == ["TST-SUN-01"], "inactive only")
        check([x["sku"] for x in get(contents="unset")["listings"]] == ["TST-KEY-RING"], "contents not set")
        check(get(q="kc")["terms"] == [["kc", "keychain"]], "terms for highlighting")
        check({x["shop"] for x in get()["shops"]} == {"Test Shop", "Other Shop"}, "shops for the filter")
        new = lambda **p: [x["sku"] for x in c.get("/api/catalogue/new-skus", headers=H, params=p).json()]  # noqa: E731
        check(set(new()) == {"TST-NEW-KC", "TST-NEW-PEN"} and new(q="kc") == ["TST-NEW-KC"] and new(marketplace="flipkart") == ["TST-NEW-PEN"],
              "New from labels: search and marketplace")
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
