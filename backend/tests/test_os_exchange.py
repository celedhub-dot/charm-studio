"""Packet scans both ways and the SKU items, between this app and a made-up CELED Business OS. Made-up numbers.

    cd backend
    .venv/Scripts/python.exe tests/test_os_exchange.py
"""
import asyncio
import json
import os
import secrets
import sys
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
SCHEMA = "charm_test_os_exchange"
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123", "RESET_PASSWORD": "",
                   "WA_NUMBERS": "", "ANTHROPIC_API_KEY": "", "AI_PROVIDER": "anthropic", "OCR_URL": "", "OCR_KEY": "",
                   "NAME_READ_START_SECONDS": "9999"})


async def on_db(sql, *args):
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


asyncio.run(on_db(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))

from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


class OS(BaseHTTPRequestHandler):
    """The Business OS: keeps every message and answers with `says`."""
    got, says, code, shares, meanwhile = [], {}, 200, 0, None

    def answer(self, code, out):
        out = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.headers["authorization"] != "Bearer label_test" or OS.code != 200:
            return self.answer(OS.code if OS.code != 200 else 401, {"error": "Please sign in."})
        OS.got.append((self.path, body))
        if OS.meanwhile:
            OS.meanwhile, act = None, OS.meanwhile
            act()
        self.answer(200, {"saved": 0, "twice": 0, "refused": [], "packets": [], "gone": [], "news": 0, **OS.says})

    def do_GET(self):
        OS.shares += 1
        self.answer(200, {"photos": {}, "skus": [], "codes": [], "packets": []})

    def log_message(self, *_):
        pass


web = ThreadingHTTPServer(("127.0.0.1", 0), OS)
threading.Thread(target=web.serve_forever, daemon=True).start()
SITE = f"http://127.0.0.1:{web.server_port}"
M1, C1, C2 = "346000000000000001_1", "VL0000000000001", "FMPP0000000002"
server.SHARE_LOOK_S = server.EXCHANGE_LOOK_S = 9999  # here the rounds are made by the test
with TestClient(server.app) as client:
    tok = client.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
    tok = client.post("/api/account/setup", headers={"Authorization": f"Bearer {tok}"},
                      json={"name": "Owner", "email": "o@x.test", "password": "mango-river-42"}).json()["token"]
    head = {"Authorization": f"Bearer {tok}"}
    sql = lambda q: client.portal.call(server.db().fetch, q)  # noqa: E731
    scan = lambda code, kind="sent", **k: client.post("/api/packets", headers=head, json={"code": code, "kind": kind, **k})  # noqa: E731
    undo = lambda code, way="out": client.delete("/api/packets", headers=head, params={"code": code, "way": way})  # noqa: E731
    here = lambda: {(r["code"], r["kind"], r["who"] == "os") for r in sql("SELECT * FROM packet_scans")}  # noqa: E731
    waits = lambda: {(r["code"], r["way"]) for r in sql("SELECT * FROM packet_changes")}  # noqa: E731
    sync = lambda: client.get("/api/business-os/sync", headers=head).json()  # noqa: E731
    today, noon = server.shop_today(), "T12:00:00+05:30"

    def a_round(hour=12, **due):
        """One round of the worker, as if it were that hour, and what it sent."""
        OS.got.clear()
        server._due.update({"hold": 0.0, **due})
        server.WORK_HOURS = range(24) if hour in range(9, 21) else range(0)
        client.portal.call(server.exchange)
        return dict(OS.got)

    print("Not connected")
    sql(f"INSERT INTO label_record (order_key, order_id, code, channel, sku, shop) VALUES ('{M1}', '{M1}', '{C1}', 'meesho', 'TEST-1', 'celed')")
    sql("INSERT INTO catalogue_products (shop, marketplace, product_id, sku, title, products_fixed) VALUES ('CELED HUB', 'flipkart', 'P1', 'TEST-1', 'Wallet', '2 MK Wallet, ST Pen'), "
        "('CELED HUB', 'meesho', 'P2', 'Not-Set', 'Pen', '')")
    check(scan(M1).json()["result"] == "new" and here() == {(C1, "sent", False)}, "a scan counts at once")
    check(a_round() == {} and waits() == {(C1, "out")}, "and waits for the connection")

    print("Connected")
    r = client.post("/api/business-os", headers=head, json={"url": SITE, "key": "label_test", "history": False})
    check(r.status_code == 200, "connected", r.text)
    sql("DELETE FROM packet_changes")  # scanned before this was built
    got = a_round()
    at = sql("SELECT at FROM packet_scans")[0]["at"]
    s = got["/api/labelscans"]
    check(s["gone"] == [] and s["list"] and [x[:3] for x in s["scans"]] == [[C1, "sent", "meesho"]] and s["scans"][0][3][:19] == at.isoformat()[:19], "the scans of the last days go out, by the number of the label", s)
    i = got["/api/labelitems"]
    check(i["listings"] == [["TEST-1", "2 MK Wallet, ST Pen"]] and "MK Wallet" in i["names"], "and what each SKU holds", i["listings"])
    s = sync()
    check(s["scans_sent"] and s["scans_took"] and s["items_sent"] and s["scans_waiting"] == 0 and not s["both_error"] and not s["scans_refused"], "the page says when", s)
    check(a_round() == {}, "nothing new: nothing is sent, and it is asked only every 10 minutes")

    print("Scans made here")
    check(scan(C2, channel="flipkart").status_code == 200 and scan("SF0000000000003", "return", channel="meesho", shop="celed").status_code == 200, "two scans")
    check(scan(C1, "rto").status_code == 200 and scan("VL0000000000004", "cancelled").status_code == 200, "one came back, one will not go out")
    s = a_round(hour=22)["/api/labelscans"]
    check(sorted(x[:3] for x in s["scans"]) == [[C2, "sent", "flipkart"], ["SF0000000000003", "return", "meesho"], [C1, "rto", "meesho"]] and not s["list"], "go out within a minute, also in the evening; not the packet that stays", s)
    undo(C2), undo("VL0000000000004")
    s = a_round()["/api/labelscans"]
    check(s["gone"] == [[C2, "out"]] and s["scans"] == [], "a scan that was taken back is taken back there", s)
    OS.meanwhile = lambda: scan(C2, channel="flipkart")
    scan(C2, channel="flipkart"), undo(C2)
    a_round()
    check(waits() == {(C2, "out")}, "scanned again while the message was on its way: it goes out once more", waits())
    check([x[0] for x in a_round()["/api/labelscans"]["scans"]] == [C2] and not waits(), "and then nothing waits")
    sql("INSERT INTO packet_changes (code, way) SELECT 'VL00000001' || lpad(n::text, 3, '0'), 'out' FROM generate_series(1, 35) n")
    a_round(list=0.0)
    sizes = [(len(b["gone"]), b["list"]) for p, b in OS.got if p == "/api/labelscans"]
    check(sizes == [(15, False), (15, False), (5, True)] and not waits(), "many go in parts", sizes)

    print("Scans made there")
    old = (today - timedelta(days=1)).isoformat()
    OS.says = {"packets": [["VL0000000000007", "sent", "meesho", old], [M1, "return", "meesho", old], [C2, "sent", "flipkart", old]]}
    check("/api/labelscans" not in a_round(hour=22, list=0.0) and "/api/labelscans" not in a_round(list=time.time() + 300), "at night nothing is asked, and by day not before its time")
    a_round(list=0.0)
    check(here() == {(C1, "sent", False), (C1, "rto", False), (C2, "sent", False), ("SF0000000000003", "return", False), ("VL0000000000007", "sent", True)}, "come over; what was scanned here stays", here())
    scan("VL0000000000007")
    undo("VL0000000000007")
    server._due.update(hold=0.0)
    client.portal.call(server.take_packets, OS.says["packets"])
    check(("VL0000000000007", "sent", True) not in here(), "one that was taken back here doesn't return before the Business OS knows")
    check(a_round()["/api/labelscans"]["gone"] == [["VL0000000000007", "out"]], "and the Business OS hears of it")
    ms = lambda hours: (time.time() + hours * 3600) * 1000  # noqa: E731
    OS.says = {"packets": [["VL0000000000008", "sent", "meesho", today.isoformat()]]}
    a_round(list=0.0)
    OS.says = {"gone": [["VL0000000000008", "out", ms(-30)], [M1, "back", ms(0.1)], [C2, "out", ms(-1)]]}
    a_round(list=0.0)
    check(here() == {(C1, "sent", False), (C2, "sent", False), ("SF0000000000003", "return", False)}, "taken back there: gone here too, but not what was scanned here after that", here())

    print("New reports there")
    OS.says, n = {"news": ms(0)}, OS.shares
    server._photos.update(asked=time.time() - 3000)
    a_round(list=0.0)
    check(OS.shares == n + 1, "its new SKUs and barcode numbers are asked for at once")
    a_round(list=0.0)
    check(OS.shares == n + 1, "once")
    OS.says = {}

    print("SKU items")
    check("/api/labelitems" not in a_round(items=0.0), "unchanged: not sent again")
    sql("UPDATE catalogue_products SET products_fixed = 'ST Pen', updated_at = now() WHERE sku = 'Not-Set'")
    check(["Not-Set", "ST Pen"] in a_round(items=0.0)["/api/labelitems"]["listings"], "a change goes out within 10 minutes")
    server._state["items"] = (server.now_utc() - timedelta(days=1, minutes=5)).isoformat()
    check("/api/labelitems" in a_round(items=0.0) and "/api/labelitems" not in a_round(items=0.0), "and all of them once a day")

    print("Something is wrong")
    OS.says = {"refused": [[C2, "Several packets have this code."]]}
    scan("VL0000000000009")
    a_round()
    s = sync()
    check(s["scans_refused"].startswith("1 of the last scans") and "Several packets" in s["scans_refused"] and s["scans_waiting"] == 0, "a scan that can't be saved there is said, not tried for ever", s)
    OS.says, OS.code = {}, 500
    scan("VL0000000000010")
    a_round()
    s = sync()
    check("error 500" in s["both_error"] and s["scans_waiting"] == 1 and scan("VL0000000000011").status_code == 200, "it is away: scanning goes on, and the scans wait", s)
    OS.code = 200
    OS.got.clear()
    client.portal.call(server.exchange)
    check(not OS.got, "not tried again at once")
    OS.code = 401
    a_round()
    check("older version" in sync()["both_error"] and server._due["hold"] > time.time() + 3000, "an older version there is asked once an hour")
    OS.code = 200
    s = client.post("/api/business-os/sync", headers=head).json()
    check(s["scans_waiting"] == 0 and not s["both_error"] and not s["scans_refused"] and {p for p, _ in OS.got} == {"/api/labelscans", "/api/labelitems"}, "Sync now does all of it at once", s)

    print("A new address")
    client.post("/api/business-os", headers=head, json={"url": SITE.replace("127.0.0.1", "localhost"), "key": "label_test", "history": False})
    got = a_round()
    check(len(got["/api/labelscans"]["scans"]) == 6 and "/api/labelitems" in got, "a moved Business OS gets the scans of the last days and the items", got["/api/labelscans"])

asyncio.run(on_db(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
print(f"\nAll {passed} checks passed")
