"""Direct order price: the costing sheet, the lowest price, and that only the owner ever sees a cost.

Runs the real app against a throwaway Postgres schema ("charm_test_directprice"). Every cost here is made up.

    cd backend
    .venv/Scripts/python.exe tests/test_direct_price.py
"""
import asyncio
import io
import os
import secrets
import sys
from pathlib import Path

import asyncpg
import openpyxl
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_directprice"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123", "RESET_PASSWORD": "",
                   "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "test", "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "", "RESEND_API_KEY": "",
                   "NAME_READ_START_SECONDS": "9999"})


async def drop():
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    await conn.close()


asyncio.run(drop())

import direct_price  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def sheet(rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


HEAD = ["SKU", "Box/Small box", "Lamp", "Total Sku Price", "Packing Cost", "Listed on"]
GOOD = [["MADE-UP COSTS"], HEAD, ["  Unit Price", 41, 12.5, None, None, None],
        ["Box-Red", 1, None, "=1", 3, "Meesho"], ["Box-Lamp-Combo", 2, 1, "=1", 9, "Flipkart"], ["No-Packing", None, 1, "=1", None, ""],
        ["Lamp-One", None, 1, "=1", 3, ""], ["Two-Box-Combo", 1, None, "=1", 3, ""], ["Nothing-Filled", None, None, "=0", 3, ""]]

try:
    print("The costing sheet")
    got = direct_price.parse_costs(sheet(GOOD))
    check(got["items"] == [{"name": "Box / Small box", "cost": 41.0}, {"name": "Lamp", "cost": 12.5}], "items with their unit price, all its names kept", got["items"])
    check([s["sku"] for s in got["skus"]] == ["Box-Red", "Box-Lamp-Combo", "No-Packing", "Lamp-One", "Two-Box-Combo"] and got["skipped"] == 1, "a SKU without items is left out and counted")
    check(got["skus"][1]["parts"] == {"Box / Small box": 2.0, "Lamp": 1.0} and got["skus"][2]["packing"] is None and got["packing"] == 3.0, "combo contents and packing", got)
    for bad in ([["Name", "Price"], ["x", 1]], [HEAD, [None] * 6]):
        try:
            direct_price.parse_costs(sheet(bad))
            check(False, "a wrong sheet is refused")
        except ValueError:
            check(True, "a wrong sheet is refused with a reason")

    with TestClient(server.app) as c:
        H = lambda t: {"Authorization": f"Bearer {t}"}  # noqa: E731
        t = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        own = c.post("/api/account/setup", headers=H(t), json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        ask = lambda tok, **kw: c.post("/api/direct-price/quote", headers=H(tok), json={"weight": "500", **kw})  # noqa: E731
        box = lambda n=1: {"kind": "item", "name": "Box / Small box", "quantity": n}  # noqa: E731

        print("Before the owner sets it")
        check(c.get("/api/direct-price/items", headers=H(own)).json()["ready"] is False and ask(own, lines=[box()]).status_code == 409, "nothing is quoted")

        print("Upload and rules")
        r = c.post("/api/direct-price/import", headers=H(own), files={"file": ("costs.xlsx", sheet(GOOD))})
        check(r.json() == {"items": 2, "skus": 5, "skipped": 1}, "uploaded", r.text)
        check(c.get("/api/direct-price/items", headers=H(own)).json()["ready"] is False, "still not ready without the profit")
        r = c.put("/api/direct-price/costs", headers=H(own), json={"min_profit": 10, "packing": 3, "gst": 0})
        check(r.json()["min_profit"] == 10 and r.json()["skus"] == 5 and r.json()["short"] == ["Two-Box-Combo"], "profit saved; a combo with one item is listed", r.text)
        check(c.post("/api/direct-price/import", headers=H(own), files={"file": ("x.xlsx", b"not a sheet")}).status_code == 400
              and c.get("/api/direct-price/costs", headers=H(own)).json()["skus"] == 5, "a broken file changes nothing")

        print("The lowest price")
        r = ask(own, lines=[box()]).json()
        check(r["items"] == 54 and r["shipping"] == 100 and r["lowest"] == 154 and r["owner"]["profit"] == 10, "41 + 3 packing + 10 profit + 100 shipping", r)
        for weight, charge in (("500", 100), ("700", 200), ("1000", 300)):
            check(ask(own, lines=[box()], weight=weight).json()["shipping"] == charge, f"shipping {weight}: Rs {charge}")
        check(ask(own, lines=[box()], weight="more").status_code == 400 and ask(own, lines=[box()], weight="more", shipping=450).json()["lowest"] == 504,
              "above 1 kg the team types the charge")
        check(ask(own, lines=[box()], shipping=5).json()["shipping"] == 100, "up to 1 kg a typed charge is not used")
        r = ask(own, lines=[box(3), {"kind": "sku", "name": "Box-Lamp-Combo", "quantity": 2}], extras=2).json()
        check(r["items"] == 3 * 54 + 2 * 114 - 1 and r["extras"] == 40 and r["pieces"] == 5 and r["lowest"] == 389 + 40 + 100,
              "items and combos together, profit on every piece, extra charms at Rs 20", r)
        check(ask(own, lines=[{"kind": "sku", "name": "No-Packing"}]).json()["items"] == 26, "no packing in the sheet: the usual one; rounded up")
        check(ask(own, lines=[{"kind": "sku", "name": "Unknown"}]).status_code == 400 and ask(own, lines=[box(0)]).status_code == 422, "an unknown SKU or no quantity is refused")
        r = ask(own, lines=[{"kind": "sku", "name": "Two-Box-Combo"}])
        check(r.status_code == 400 and "one by one" in r.text, "a combo with one item in the sheet is not priced")
        r = ask(own, lines=[box()], market=199.5).json()
        check(r["up_to"] == 199 and not r["market_below"] and r["owner"]["profit_at_market"] == 55.5, "market price higher: the room up to it", r)
        r = ask(own, lines=[box()], market=120).json()
        check(r["market_below"] and r["up_to"] is None and r["lowest"] == 154, "market price lower: a warning, never below the lowest", r)
        c.put("/api/direct-price/costs", headers=H(own), json={"min_profit": 10, "packing": 3, "gst": 10, "items": [{"name": "Box / Small box", "cost": 50}]})
        check(ask(own, lines=[box()]).json()["items"] == 68, "a changed cost and GST count at once")
        check(c.get("/api/direct-price/skus", headers=H(own), params={"q": "box"}).json()["skus"] == ["Box-Red", "Two-Box-Combo", "Box-Lamp-Combo"], "SKU search")

        print("Only the owner sees costs")
        c.portal.call(server.db().execute, "UPDATE employee_access SET enabled=true, permissions='{}', hidden=NULL")
        c.portal.call(server.db().execute, "INSERT INTO developer_access (email) VALUES ('dev@x.test')")
        server.DEVELOPER.update(enabled=True, version=1, hidden=None)
        row = c.portal.call(server.db().fetchrow, "SELECT * FROM employee_access")
        staff = server.make_token(employee=row)["token"]
        dev = server.make_token(developer=True)["token"]
        for who, tok in (("staff", staff), ("developer", dev)):
            r = ask(tok, lines=[box()], market=300)
            check(r.status_code == 200 and r.json()["lowest"] == 168 and "owner" not in r.json(), f"{who}: the price, no cost or profit", r.text)
            check(set(c.get("/api/direct-price/items", headers=H(tok)).json()) == {"ready", "items", "extra_price", "weights"}, f"{who}: item names only")
            for m, u in (("GET", "/costs"), ("PUT", "/costs"), ("POST", "/import")):
                check(c.request(m, "/api/direct-price" + u, headers=H(tok)).status_code == 403, f"{who}: refused {m} {u}")
        c.portal.call(server.db().execute, "UPDATE employee_access SET hidden=ARRAY['direct-price']")
        check(ask(staff, lines=[box()]).status_code == 403, "switched off for staff: refused")
        check({"direct_price_costs", "save_direct_price_costs", "import_direct_price_costs"} <= server.LOCKED, "costs also need the phone code")
        check("price_" not in str(c.get("/api/settings", headers=H(staff)).json()) and "min_profit" not in c.get("/api/settings", headers=H(own)).text, "not in the shared settings")
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    asyncio.run(drop())
