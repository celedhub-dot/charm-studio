"""Scan to Chat, and Database > Label database with its CSV. Made-up names and numbers.

    cd backend
    .venv/Scripts/python.exe tests/test_scan.py
"""
import asyncio
import csv
import io
import os
import secrets
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
SCHEMA = "charm_test_scan"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123", "RESET_PASSWORD": "",
                   "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "", "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "",
                   "NAME_READ_START_SECONDS": "9999"})


async def on_db(sql):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        return await conn.fetch(sql)
    finally:
        await conn.close()


drop = f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'
asyncio.run(on_db(drop))

import employees  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def sql(text):
    return asyncio.run(on_db(text.replace("~", f'"{SCHEMA}".')))


F1, F2, M1 = "OD100000000000000001", "OD100000000000000002", "200000000000000001_1"
try:
    with TestClient(server.app) as client:
        tok = client.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        tok = client.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                          json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
        head = {"Authorization": f"Bearer {tok}"}
        sql("INSERT INTO ~label_record (order_key, code, order_id, channel, shop, pay, sku, title, qty, buyer, address, city, state, pincode, custom, order_day, file, first_seen) VALUES "
            f"('{F1}','FMPP0000000001','{F1}','flipkart','celed','cod','Test-Wallet','Wallet [set: 1]',2,'Asha Test','=1 Test Road','Testpur','Delhi','110001','Asha','2026-12-20','a.pdf','2026-12-21T06:00:00Z'),"
            f"('{F2}','FMPP0000000002','{F2}','flipkart','celed','prepaid','Test-Pen','Pen',1,'Ravi Test','2 Test Road','Testpur','Delhi','110001','',NULL,'b.pdf','2026-12-22T06:00:00Z'),"
            f"('{M1}','1234567890123456','{M1}','meesho','meestuffs','cod','Test-Pen','Pen',1,'Meena Test','3 Test Road','Testpur','Delhi','110001','',NULL,'c.pdf','2026-12-23T06:00:00Z')")
        sql("INSERT INTO ~orders (id, order_id, product_name, charm, source, channel, customer_phone, order_date) VALUES "
            f"('o1','{F1}','Asha','','whatsapp','Test Shop','910000000001',NULL), ('o3','{M1[:10]}','Meena','5','whatsapp','Test Shop','910000000003','2026-12-19')")
        sql("INSERT INTO ~wa_contacts (number_label, customer_phone, name, last_preview, unread) VALUES "
            "('Test Shop','910000000001','Asha WA','Hello',2), ('Test Shop','910000000003','Meena WA','Hi',0), ('Test Shop','910000000002','Ravi WA','ok',0)")
        scan = lambda code: client.post("/api/label-scans", headers=head, json={"code": code}).json()  # noqa: E731
        listed = lambda: client.get("/api/label-scans", headers=head).json()["scans"]  # noqa: E731

        print("Scan to Chat")
        check(client.get("/api/label-scans").status_code == 401 and client.post("/api/label-scans", json={"code": "x"}).status_code == 401, "only after login")
        r = scan("fmpp0000000001 ")
        check(r["chat"]["phone"] == "910000000001" and r["chat"]["unread"] == 2 and r["label"]["sku"] == "Test-Wallet", "the barcode opens the chat of the order", r)
        check("address" not in r["label"], "the list doesn't carry the address")
        r = scan("1234567890123456")
        check(r["chat"]["phone"] == "910000000003", "a Meesho label whose customer gave a cut-off order ID", r)
        r = scan(F2)
        check(r["scanned"] == "FMPP0000000002" and r["chat"] is None and r["label"]["buyer"] == "Ravi Test", "an order ID works too; no chat yet", r)
        sql(f"INSERT INTO ~wa_messages (id, number_label, customer_phone, direction, body) VALUES ('m1','Test Shop','910000000002','in','my order {F2}')")
        check(scan("FMPP0000000002")["chat"]["phone"] == "910000000002", "a chat where only the order ID was written")
        check(scan(M1[:-2])["scanned"] == "1234567890123456", "an order ID without its _1")
        r = scan("ZZ99999999999")
        check(r["label"] is None and r["chat"] is None, "an unknown label is listed as not known", r)
        scan("FMPP0000000001")
        check([s["scanned"] for s in listed()] == ["FMPP0000000001", "ZZ99999999999", "1234567890123456", "FMPP0000000002"], "one row for each label, the last scanned first", [s["scanned"] for s in listed()])
        client.delete("/api/label-scans", headers=head, params={"code": "ZZ99999999999"})
        check(len(listed()) == 3, "one can be taken off the list")
        sql("UPDATE ~label_scans SET scanned_at = now() - interval '24 hours 1 minute' WHERE code = 'FMPP0000000002'")
        check("FMPP0000000002" not in [s["scanned"] for s in listed()], "gone after 24 hours")
        scan("FMPP0000000001")
        check(sql("SELECT count(*) AS n FROM ~label_scans")[0]["n"] == 2 and sql("SELECT count(*) AS n FROM ~label_record")[0]["n"] == 3, "and deleted; the label itself stays")

        print("Label database")
        get = lambda **k: client.get("/api/label-record", headers=head, params=k).json()  # noqa: E731
        ids = lambda **k: [x["order_id"] for x in get(**k)["labels"]]  # noqa: E731
        check(ids() == [M1, F2, F1], "all labels, newest first", ids())
        first = get(q="Meena")["labels"][0]
        check(first["custom"] == "Meena, Charm: 5" and first["order_day"] == "2026-12-19", "name, charm and order date saved later in the order", first)
        check(ids(channel="meesho") == [M1] and ids(pay="prepaid") == [F2] and ids(shop="celed") == [F2, F1], "platform, payment and shop")
        check(ids(start="2026-12-22", end="2026-12-22") == [F2] and ids(end="2026-12-21") == [F1], "days uploaded")
        check(client.get("/api/label-record", headers=head, params={"start": "x"}).status_code == 400, "a wrong date is refused")
        res = client.get("/api/label-record/export.csv", headers=head)
        rows = list(csv.DictReader(io.StringIO(res.content.decode("utf-8-sig"))))
        by = {r["Order ID"]: r for r in rows}
        check(len(rows) == 3 and "label-database-" in res.headers["content-disposition"], "CSV with every label", rows)
        check([by[F1][k] for k in ("Barcode number", "Platform", "Shop", "Payment", "Quantity", "Order date", "Product", "Customer name", "Pincode")]
              == ["FMPP0000000001", "Flipkart", "CELED HUB", "COD", "2", "2026-12-20", "Wallet", "Asha Test", "110001"], "with what the label says", by[F1])
        check(by[M1]["Barcode number"] == '="1234567890123456"' and by[F1]["Address"] == "'=1 Test Road", "long numbers stay whole, and no text runs as a formula", by)
        check(len(list(csv.reader(io.StringIO(client.get("/api/label-record/export.csv", headers=head, params={"channel": "meesho"}).text)))) == 2, "CSV of the filtered labels")
        check(client.get("/api/label-record/export.csv").status_code == 401, "only after login")

        print("Access")
        check(employees.refused("scan_label", {"scan"}) and not employees.refused("scan_label", {"chats"}), "Scan to Chat is switched off on its own")
        check(employees.refused("export_label_record", {"customer-database"}) and not employees.refused("label_record", {"customer-database"})
              and employees.refused("label_record", {"customer-database", "products"}), "the labels go with the Database page")
        check(employees.ENDPOINTS["export_label_record"] == ("customers", "exports"), "staff need the export permission for the CSV")
finally:
    asyncio.run(on_db(drop))
print(f"\nAll {passed} checks passed.")
