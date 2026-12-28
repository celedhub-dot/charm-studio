"""The app's pages, where no other test goes: passwords, bulk orders, the numbers page, templates, files, label PDFs, the
customer Excel file, publishing the order form, and what each says when WhatsApp, Meta, the mail service or the AI refuses.
A pretend internet answers the app's own calls: nothing real is contacted. Made-up names and numbers only.

    cd backend
    .venv/Scripts/python.exe tests/test_page_corners.py
"""
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import openpyxl
import pymupdf

from made_up_shop import Shop

import employees

NET = {}  # part of an address -> what it answers: (status, body), an error, or a function of the request


def internet(request):
    url = f"{request.method} {request.url}"
    for part, answer in reversed(list(NET.items())):
        if part in url:
            return answer(request) if callable(answer) else answer
    return 404, {"error": {"message": "nothing here"}}


DOWN = httpx.ConnectError("made-up: no connection")
shop = Shop("page_corners", internet, RESEND_API_KEY="made-up-mail-key", FRONTEND_URL="", CORS_ORIGINS="https://app.example.test", OCR_KEY="made-up")
s, check = shop.server, shop.check
P1, P2, GROUP = "919000001001", "919000001002", "g-120363000000001001"
A = "3600000000000010{:02}".format
MAILS = lambda: [json.loads(r.content) for r in shop.calls if "resend" in str(r.url)]  # noqa: E731


def xlsx(rows):
    wb, buf = openpyxl.Workbook(), io.BytesIO()
    for r in rows:
        wb.active.append(r)
    wb.save(buf)
    return buf.getvalue()


def pdf(*labels):
    doc = pymupdf.open()
    for text in labels:
        page = doc.new_page(width=600, height=800)
        for i, line in enumerate(text.splitlines()):
            page.insert_text((20, 30 + i * 13), line, fontsize=9)
    return doc.tobytes()


def label(oid, name="Test One", sku="TestWallet", title="Personalized Men Wallet with Name and Charm", qty=1):
    return (f"Customer Address\n{name}\n1 Test Road\nKanpur, Uttar Pradesh, 208001\nIf undelivered, return to:\nCELED HUB\nTest Road\n"
            f"Check the payable amount on the app\nProduct Details\nSKU\nSize\nQty\nColor\nOrder No.\n{sku}\nFree Size\n{qty}\nBlack\n{oid}\nTAX INVOICE\nDescription\nTotal\n{title}")


class PretendAI:
    """Stands in for the AI's own library."""
    answer, stop, made = "[]", "end_turn", []

    def __init__(self, **kw):
        PretendAI.made.append(kw)
        self.messages = self
        self.beta = SimpleNamespace(messages=self)

    async def create(self, **kw):
        if isinstance(PretendAI.answer, Exception):
            raise PretendAI.answer
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=PretendAI.answer)], stop_reason=PretendAI.stop,
                               usage=SimpleNamespace(input_tokens=10, output_tokens=2))


with shop as c:
    H = {"Authorization": f"Bearer {shop.owner()}"}

    def go(method, url, who=None, **kw):
        return c.request(method, "/api" + url, headers={**H, **(who or {})}, **kw)

    def says(r, status, words=""):
        return r.status_code == status and words.lower() in r.text.lower()

    with shop.part("The server itself"):
        check(c.get("/api/").json()["ok"] and c.get("/api/health").json()["ok"], "it answers, and so does its database")

    with shop.part("Passwords"):
        pw = lambda who, now, new: go("POST", "/account/password", who, json={"current_password": now, "new_password": new})  # noqa: E731
        check(says(go("POST", "/account/setup", json={"name": "X", "email": "x@x.test", "password": "mango-river-43"}), 409), "the account is set up once")
        check(says(pw(None, "wrong", "copper-lamp-31"), 400, "current password is wrong") and says(pw(None, "mango-river-42", "mango-river-42"), 400, "new one"), "owner: wrong or same password")
        r = pw(None, "mango-river-42", "copper-lamp-31")
        H["Authorization"] = f"Bearer {r.json()['token']}"
        check(go("GET", "/orders").status_code == 200, "owner: a new password, still logged in here")
        profile = lambda **kw: go("PUT", "/account/profile", json={"name": "Owner", "email": "owner@x.test", "current_password": "copper-lamp-31", **kw})  # noqa: E731
        check(says(profile(name=" "), 400, "name") and says(profile(email=employees.USERNAME), 400), "an empty name or the staff's login name as email is refused")
        check(go("GET", "/developer").json() == {"exists": False}, "no developer yet")
        for m, u, b in (("PATCH", "", {"key": "enabled", "enabled": True}), ("POST", "/reset-code", None), ("POST", "/temporary-password", None), ("POST", "/password", {"password": "nice-try-77"})):
            check(says(go(m, "/developer" + u, json=b), 404), f"no developer: {m} /developer{u}")
        shop.db("execute", "INSERT INTO developer_access (name, email, password_hash) VALUES ('Dev', 'dev@x.test', 'x')")
        shop.run(s.update_developer)
        check(says(go("POST", "/developer", json={"name": "D2", "email": "d2@x.test"}), 409) and says(go("PATCH", "/developer", json={"key": "odd", "enabled": True}), 400), "one developer only; unknown settings are refused")
        r = go("POST", "/developer/password", json={"password": "violet-boat-19", "must_change": True})
        check(r.json()["must_change"], "the owner sets the developer's password", r.text)
        first = c.post("/api/auth/login", json={"email": "dev@x.test", "password": "violet-boat-19"}).json()
        dev = {"Authorization": f"Bearer {first['token']}"}
        check(first["scope"] == "password" and says(pw(dev, "", "violet-boat-19"), 400, "different"), "the developer must choose another", first)
        check(pw(dev, "", "silver-kite-52").json()["scope"] == "enroll", "and then connects a phone")
        full = lambda **kw: {"Authorization": "Bearer " + s.make_token(**kw)["token"]}  # noqa: E731
        check(says(pw(full(developer=True), "wrong", "amber-road-88"), 400, "wrong") and "token" in pw(full(developer=True), "silver-kite-52", "amber-road-88").json(), "logged in: the current password is asked")
        r = go("POST", "/developer/temporary-password")
        check(len(r.json()["password"]) > 20 and r.headers["cache-control"] == "no-store", "a temporary password, shown once")
        go("PATCH", "/employee", json={"key": "enabled", "enabled": True})
        check(says(go("PATCH", "/employee", json={"key": "odd", "enabled": True}), 400), "staff: unknown settings are refused")
        temporary = go("POST", "/employee/temporary-password").json()["password"]
        staff = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": employees.USERNAME, "password": temporary}).json()["token"]}
        check(says(pw(staff, "", temporary), 400, "different") and pw(staff, "", "silver-kite-53").json()["scope"] == "enroll", "staff: the temporary password is changed first")
        row = lambda: shop.db("fetchrow", "SELECT * FROM employee_access")  # noqa: E731
        check(says(pw(full(employee=row()), "wrong", "amber-road-89"), 400, "wrong") and "token" in pw(full(employee=row()), "silver-kite-53", "amber-road-89").json(), "staff: the current password is asked")
        check(go("POST", "/employee/reset-code").json()["two_step"] is False, "staff: a lost phone")

    with shop.part("Forgotten password"):
        ask = lambda origin="https://app.example.test": c.post("/api/auth/forgot", json={"email": "owner@x.test"}, headers={"Origin": origin})  # noqa: E731
        links = lambda: [m["text"].split("token=")[1].split()[0] for m in MAILS() if "token=" in m["text"]]  # noqa: E731
        NET["resend.com"] = 200, {"id": "m1"}
        check(ask("https://elsewhere.test").json()["ok"] and not links(), "asked from another website: no email")
        check(ask().json()["ok"] and len(links()) == 1, "asked from the app: an email with the link")
        for answer in ((403, "no"), DOWN):
            NET["resend.com"] = answer
            check(ask().json()["ok"], "the mail service refuses: the page says the same")
        check([ask().status_code for _ in range(4)][-1] == 429, "asked too often")
        r = c.post("/api/auth/reset", json={"token": links()[0], "password": "green-cloud-61"})
        check(r.status_code == 200 and says(c.post("/api/auth/reset", json={"token": links()[0], "password": "green-cloud-62"}), 400, "expired"), "the link works once", r.text)
        H["Authorization"] = "Bearer " + c.post("/api/auth/login", json={"email": "owner@x.test", "password": "green-cloud-61"}).json()["token"]

    with shop.part("Orders"):
        r = go("POST", "/orders/bulk", json={"orders": [{"order_id": A(1), "product_name": "Asha", "source": "odd"}, {"order_id": A(2), "product_name": "Ravi", "order_date": "2026-12-01"}, {}]})
        check(r.json()["inserted"] == 2 and r.json()["orders"][0]["source"] == "manual", "many at once; empty ones are skipped", r.text)
        one, two = (o["id"] for o in r.json()["orders"])
        check(says(go("PATCH", f"/orders/{one}", json={}), 400) and says(go("PATCH", "/orders/none", json={"charm": "5"}), 404), "nothing to change, or no such order")
        r = go("PATCH", f"/orders/{one}", json={"customer_phone": "+91 90000 01001", "caption": " Travel \n\n far ", "order_date": ""})
        check(r.json()["customer_phone"] == P1 and r.json()["caption"] == "Travel\nfar", "phone and caption are tidied", r.text)
        check(says(go("GET", "/orders", params={"order_id": "!!"}), 400) and says(go("GET", "/orders", params={"start": "soon"}), 400, "date"), "a filter that can't be read")
        near = lambda days: (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()  # noqa: E731
        sheet = lambda **params: go("GET", "/orders/sheet.pdf", params=params or {"start": near(-1), "end": near(1)})  # noqa: E731
        check(all(r.content[:4] == b"%PDF" for r in (sheet(), sheet(order_id="999999999999"), sheet(phone=P1, title="Today"))), "the printed sheet")
        check(says(go("GET", "/orders/sheet.pdf"), 400, "choose a date") and says(sheet(start=near(0)), 400, "both") and says(sheet(start=near(0), end=near(100)), 400, "3 months"), "a sheet needs a day, a phone number or an order")
        go("POST", "/orders/bulk", json={"orders": [{"order_id": A(n), "product_name": f"Name {n}", "charm": "5", "notes": "note " * 30, "channel": f"Shop {n % 3}"} for n in range(10, 80)]})
        check(pymupdf.open(stream=sheet().content).page_count > 1, "72 orders take more than one page")
        with shop.instead(SHEET_MAX_ROWS=10):
            check(says(sheet(), 400, "narrow"), "too many for one sheet")
        check(go("GET", "/stats").json()["total_orders"] == 72, "the dashboard counts them")
        check(says(go("POST", "/orders/none/extra-charms", json={"confirm": True}), 404), "extra charms of an unknown order")
        twin = shop.save(P1, A(3), product_name="Asha | Zoya", charm="5 (Infinite love) | 7 (Star)", caption="Travel far")
        shop.db("execute", "UPDATE orders SET extra_names='Zoya', extra_charms='Asha: 9' WHERE id=$1", twin["id"])
        check(go("POST", f"/orders/{twin['id']}/extra-charms", json={"confirm": False}).status_code == 200 and shop.order(P1, A(3))["product_name"] == "Asha", "not paid: the extra name goes", shop.order(P1, A(3)))
        check(go("DELETE", f"/orders/{two}").json() == {"deleted": 1} and says(go("DELETE", f"/orders/{two}"), 404), "one order is deleted, once")
        check(go("DELETE", "/orders").json()["deleted"] == 72 and go("GET", "/stats").json()["total_orders"] == 0, "and all of them")

    with shop.part("Settings"):
        r = go("PUT", "/settings/label-order", json={"enabled": True, "couriers": [" Delhivery  Air ", ""], "groups": ["misc"], "sizes": {"az": [3, 3, 99]}})
        got = go("GET", "/settings").json()["label_order"]
        check(got["couriers"] == ["Delhivery Air"] and got["groups"][0] == "misc" and got["sizes"]["az"][:3] == [3, 1, 2], "the labels' order", r.text)
        check(says(go("GET", "/settings/gift-qr"), 404), "no payment QR yet")
        png = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False).tobytes("png")
        r = go("POST", "/settings/gift-qr", files={"file": ("qr.png", png, "image/png")})
        check(r.status_code == 200 and go("GET", "/settings/gift-qr").status_code == 200, "a payment QR is saved", r.text)
        check(go("DELETE", "/settings/gift-qr").json() == {"ok": True} and go("GET", "/settings/gift-qr").status_code == 404, "and removed")
        check(says(go("PUT", "/settings/ai", json={"extract_effort": "huge"}), 400, "effort"), "an unknown AI effort")
        check(says(go("POST", "/catalogue/product-names", json={"name": "Royal Wallet", "item": "odd"}), 400) and go("POST", "/catalogue/product-names", json={"name": " Royal  Wallet 9 ", "item": "wallet"}).json() == {"name": "Royal Wallet 9", "item": "wallet"}
              and says(go("POST", "/catalogue/product-names", json={"name": "royal wallet 9", "item": "wallet"}), 409), "a product name is added once")
        check(says(go("PUT", "/catalogue/listing", json={"shop": "S", "marketplace": "amazon", "sku": "X", "products": [{"name": "Royal Wallet 9"}]}), 400), "a listing of an unknown marketplace")
        check(says(go("POST", "/catalogue/import", data={"shop": " "}, files={"file": ("a.xlsx", b"x")}), 400, "shop") and says(go("POST", "/catalogue/import", data={"shop": "S"}, files={"file": ("a.xlsx", b"x")}), 400), "a listings file without a shop, or one that can't be read")
        check(go("GET", "/direct-price/skus", params={"q": "a"}).json() == {"skus": []}, "one letter finds no SKU")

    with shop.part("WhatsApp numbers"):
        s.WA_ALL.clear()
        TOKEN = "made-up-token-0123456789"
        add = lambda **kw: go("POST", "/wa/numbers", json={"label": "Meta", "phone_id": "1234567890", "token": TOKEN, **kw})  # noqa: E731
        check(says(add(label="?"), 400, "name") and says(add(token="short"), 400, "incomplete") and says(add(provider="360dialog", phone_id="12"), 400, "country code"), "what is typed is checked")
        for answer, words in (((400, {"error": {"message": "no such number"}}), "no such number"), (DOWN, "reach meta")):
            NET["graph.facebook.com"] = answer
            check(says(add(), 424, words), f"Meta says: {words}")
        NET["graph.facebook.com"] = 200, {"display_phone_number": "+91 90000 01000"}
        NET["/me/permissions"] = 200, {"data": [{"permission": "whatsapp_business_management", "status": "granted"}]}
        check(says(add(), 424, "can't send"), "a token that may not send")
        NET["/me/permissions"] = DOWN
        meta = add(waba_id="99887766").json()
        check(meta["display"] == "+91 90000 01000", "saved with the number Meta shows", meta)
        for answer, words in (((401, {"error": "bad key"}), "rejected"), (DOWN, "reach 360dialog")):
            NET["configs/webhook"] = answer
            check(says(add(provider="360dialog", label="D360", phone_id="919000001000"), 424, words), f"360dialog: {words}")
        NET["configs/webhook"] = 200, {}
        d360 = add(provider="360dialog", label="D360", phone_id="919000001000").json()
        check(d360["display"] == "+919000001000", "a 360dialog number", d360)
        check(says(add(label="meta", phone_id="555555"), 409, "already") and says(add(label="M2"), 409, "already"), "the same name or number twice")
        r = go("PATCH", f"/wa/numbers/{d360['id']}", json={"token": TOKEN + "9", "phone_id": "919000001009", "display": " D  360 ", "verify_token": "word", "staff_inquiries": True, "bot_mode": "ask"})
        check(r.json()["display"] == "D 360" and r.json()["has_verify_token"] and r.json()["staff_inquiries"], "changed", r.text)
        check("accepted" in go("POST", f"/wa/numbers/{d360['id']}/check").text and go("POST", f"/wa/numbers/{meta['id']}/check").json()["ok"], "checked again")
        check(says(go("POST", "/wa/numbers/none/check"), 404), "an unknown number")
        st = go("GET", "/wa/status").json()
        check(st["configured"] and st["numbers_saved"] == 2 and st["verify_token_set"] and st["callback_url"] == "https://api.example.test/api/wa/webhook", "the status page", st)
        test = lambda to=P1, text="hello", n="Meta": go("POST", "/wa/test-send", json={"logical_id": n, "to": to, "text": text})  # noqa: E731
        NET["/messages"] = 200, {"messages": [{"id": "wamid.t1"}]}
        check(test().json()["ok"] and test(n="D360").json()["ok"] and says(test(n="none"), 404) and says(test(to="?"), 400), "a test message")
        for answer in ((400, {"error": {"message": "not allowed"}}), (500, "not json"), DOWN):
            NET["/messages"] = answer
            check(says(test(), 502), "a test message WhatsApp refuses")
        broken = next(n for n in s.WA_ALL if n["label"] == "D360")
        secret, broken["token"] = broken["token"], None
        check(says(go("POST", f"/wa/numbers/{d360['id']}/check"), 400, "paste it again"), "a key that can't be read any more")
        broken["token"] = secret

    with shop.part("Templates"):
        BODY = {"name": "late", "language": "en", "status": "APPROVED", "components": [{"type": "BODY", "text": "Hi {{1}}: {{2}}"}]}
        NET["message_templates"] = 200, {"data": [BODY, "odd", {"name": "shop", "language": "en", "status": "APPROVED", "components": [{"type": "BODY", "text": "x"}, {"type": "BUTTONS", "buttons": [{"type": "CATALOG"}]}]}]}
        NET["configs/templates"] = 200, {"waba_templates": [BODY]}
        got = {n: go("GET", "/inbox/templates", params={"number": n, "refresh": True}).json()["templates"] for n in ("Meta", "D360")}
        check([t["name"] for t in got["D360"]] == ["late"] and [(t["name"], t["sendable"]) for t in got["Meta"]] == [("late", True), ("shop", False)], "read from Meta and 360dialog", got)
        for answer in ((500, "x"), DOWN):
            NET["message_templates"] = answer
            check(says(go("GET", "/inbox/templates", params={"number": "Meta", "refresh": True}), 502), "templates can't be read")
        NET["message_templates"] = 200, "not json"
        check(go("GET", "/inbox/templates", params={"number": "Meta", "refresh": True}).json()["templates"] == [], "an answer that isn't a list")
        NET["message_templates"] = 200, {"data": [BODY]}
        send = lambda **kw: go("POST", "/inbox/send-template", json={"number_label": "Meta", "to": P1, "name": "late", "language": "en", "body_params": ["Asha", "ready"], **kw})  # noqa: E731
        NET["/messages"] = 200, {"messages": [{"id": "wamid.t2"}]}
        check(send().status_code == 200 and says(send(to="12"), 400, "country code"), "sent")
        for answer in ((400, {"error": {"message": "no"}}), DOWN):
            NET["/messages"] = answer
            check(says(send(), 502), "a template WhatsApp refuses")
        NET["/messages"] = 200, {"messages": [{"id": "wamid.t3"}]}
        late = {"late_reply": {"name": "late", "language": "en"}, "maps": {"late|en": {"header": [], "body": ["{customer_name}", "{message}"]}}}
        s.SETTINGS["templates"] = late
        text = lambda t="see you", to=P1: go("POST", "/inbox/send", json={"number_label": "Meta", "to": to, "text": t})  # noqa: E731
        check(text().json().get("sent_as_template") == "late", "after 24 hours a reply goes as the late-reply template")
        late["maps"]["late|en"]["body"] = ["{message}"]
        check(says(text(), 409, "changed"), "the template got more blanks")
        late["late_reply"] = {"name": "gone", "language": "en"}
        late["maps"]["gone|en"] = {"header": [], "body": ["{message}"]}
        check(says(text(), 409, "isn't approved"), "the template is gone")
        s.SETTINGS["templates"] = {}

    with shop.part("Messages and files"):
        shop.run(s.record_message, "Meta", P1, "in", "text", "Hi", "in1", "received", "customer")
        for answer in ((400, {"error": {"message": "no"}}), DOWN):
            NET["/messages"] = answer
            check(says(text(), 502), "a reply WhatsApp refuses")
        NET["/messages"] = 200, {"messages": [{"id": "wamid.t4"}]}
        check(text().status_code == 200, "a reply")
        file = lambda data=png, mime="image/jpg", name="a.jpg", n="Meta": go("POST", "/inbox/send-media", data={"number_label": n, "to": P1, "caption": "look"}, files={"file": (name, data, mime)})  # noqa: E731
        for answer, words in (((400, {"error": {"message": "bad file"}}), "bad file"), (DOWN, "reach whatsapp"), ((200, "not json"), "id")):
            NET["/media"] = answer
            check(says(file(), 502, words), f"a photo WhatsApp doesn't take: {words}")
        NET["/media"] = 200, {"id": "m-1"}
        check(says(file(b""), 400, "empty") and says(file(mime="odd/type"), 400) and file().status_code == 200, "a photo is sent")
        NET["/messages"] = 400, {"error": {"message": "no"}}
        check(says(file(), 502), "the photo went up, the message is refused")
        shop.run(s.record_message, "D360", P1, "in", "text", "Hi", "in2", "received", "customer")
        NET["/messages"] = 200, {"messages": [{"id": "wamid.t5"}]}
        check(file(b"%PDF-1.4", "application/pdf", "bill.pdf", "D360").status_code == 200, "a PDF through 360dialog")

        def arrives(n, media, phone=P1, sender=""):
            number = "D360" if n.startswith("d") else "Meta"
            shop.db("execute", "INSERT INTO wa_messages (id, number_label, customer_phone, direction, kind, body, status, source, created_at, media_id, media_mime, sender) "
                    "VALUES ($1,$2,$3,'in','image','','received','customer',now(),$4,'image/png',$5)", n, number, phone, media, sender)
            return lambda: go("GET", f"/inbox/media/{n}")
        NET["/photo-1"] = 200, {"url": "https://lookaside.fbsbx.com/file-1", "mime_type": "image/png", "file_size": 10}
        NET["/file-1"] = 200, png
        check(arrives("m1", "photo-1")().content == png and arrives("d1", "gone-1")().status_code == 410, "a customer's photo; one WhatsApp no longer has")
        NET["gone-1"] = 200, {"url": "https://lookaside.fbsbx.com/file-1"}
        check(go("GET", "/inbox/media/d1").content == png, "through 360dialog")
        for n, info, there, status in (("m2", (200, {}), None, 410), ("m3", (200, {"url": "https://x.test/f3", "file_size": 10 ** 9}), None, 413), ("m4", (500, "x"), None, 502),
                                       ("m5", DOWN, None, 502), ("m6", (200, {"url": "https://x.test/f6"}), (404, ""), 410)):
            NET[f"/photo-{n}"], NET[f"/f{n[1]}"] = info, there or (200, b"x")
            check(arrives(n, f"photo-{n}")().status_code == status, f"a file that can't be shown: {status}")
        check(says(arrives("m7", "team:none")(), 410, "removed"), "a team file that was removed")
        z = zipfile.ZipFile(io.BytesIO(go("GET", f"/inbox/conversations/Meta/{P1}/export", params={"media": True}).content))
        check(sum(n.endswith(".png") for n in z.namelist()) >= 1 and any("omitted" in z.read(n).decode() for n in z.namelist() if n.endswith(".txt")), "the chat as a zip, with what is still there", z.namelist())
        check(says(go("POST", f"/team/Meta/{GROUP}/post", json={"text": "hi"}), 404) and says(go("POST", f"/team/Meta/{GROUP}/file", files={"file": ("a.txt", b"")}), 400, "empty"), "a team note in an unknown group")
        for u, m, b in ((f"/inbox/conversations/Meta/{P2}", "PATCH", {"pinned": True}), (f"/inbox/conversations/Meta/{P2}/bot-pause", "POST", {"paused": True}), (f"/inbox/conversations/Meta/{P2}/clear", "POST", None),
                        ("/inbox/messages/none/reread", "POST", None), (f"/saved-contacts/{P2}", "DELETE", None), ("/bot-learning/none", "PATCH", {"status": "approved"})):
            check(says(go(m, u, json=b), 404), f"nobody there: {m} {u}")
        check(says(go("PATCH", f"/inbox/conversations/Meta/{P1}", json={}), 400) and says(go("GET", "/customer-data", params={"having": "odd"}), 400), "nothing asked, or an unknown detail")
        inquiry = lambda status, phone=P1: go("PATCH", f"/inbox/staff-inquiries/Meta/{phone}", json={"status": status})  # noqa: E731
        check(says(inquiry("open", P2), 404) and inquiry("open").json() == {"ok": True} and inquiry("resolved").json() == {"ok": True} and says(inquiry("resolved"), 409), "a chat goes to the team and is closed once")
        check(go("POST", "/inbox/staff-inquiries/clear", json={"chats": []}).json() == {"cleared": 0}, "nothing to clear")
        hook = c.post(f"/api/wa/webhook/n/{d360['id']}/" + shop.db("fetchval", "SELECT webhook_key FROM wa_numbers WHERE id=$1", d360["id"]), content=b"not json")
        check(hook.status_code == 200, "360dialog sends something that can't be read: ignored", hook.text)

    with shop.part("Publishing the order form in Meta"):
        shop.run(s.load_wa_numbers)
        s.sync_order_forms_safe = s.sync_order_forms  # (a test's own schema never reaches Meta: here Meta is pretended)
        publish = lambda: go("POST", "/settings/order-form/publish")  # noqa: E731
        NET.update({"/flows": (400, {"error": "no flows"})})
        check(says(publish(), 502, "no flows"), "Meta refuses a new form")
        NET.update({"/flows": (200, {"id": "flow1"}), "flow1/assets": (400, "bad file")})
        check(says(publish(), 502, "bad file"), "Meta refuses its contents")
        NET.update({"flow1/assets": (200, {"validation_errors": [{"message": "a box is wrong"}]}), "flow1?fields": (200, {"status": "DRAFT", "validation_errors": [{"message": "a box is wrong"}]})})
        check(says(publish(), 502, "a box is wrong"), "Meta finds a mistake")
        NET.update({"flow1?fields": (200, {"status": "DRAFT", "preview": {"preview_url": "https://x.test/p"}}), "flow1/publish": (400, "not now")})
        check(says(publish(), 502, "not now"), "Meta doesn't publish it")
        NET["flow1/publish"] = 200, {"success": True}
        r = publish()
        check(r.status_code == 200 and all(n["live"] for n in r.json()["form"]["numbers"]) and s.ORDER_FORMS["Meta"]["live_id"] == "flow1" and s.QUERY_FORMS["Meta"]["live_id"] == "flow1", "published, and the bot uses it", r.text)
        s.ORDER_FORM_STATE["numbers"]["Meta"].update(live_id="old1", draft_version="old")
        shop.run(s.save_setting, "order_form", dict(s.ORDER_FORM_STATE))
        NET.update({"flow1?fields": (200, {"status": "PUBLISHED"}), "old1/deprecate": (200, {})})
        check(publish().status_code == 200 and any("old1/deprecate" in str(x.url) for x in shop.calls), "a newer form takes the old one's place")

    with shop.part("Customers"):
        labels = [label(A(20) + "_1"), label(A(21) + "_1", "Test Two", qty=6), label(A(22) + "_1", "Test Two")]
        r = go("POST", "/pdf/analyze", files={"file": ("a.pdf", pdf(*labels))})
        check(r.json()["summary"]["total_pages"] == 3, "labels are read", r.text[:300])
        r = go("POST", "/customers/returns", files={"file": ("r.csv", f"Sub Order No,Type of Return,Return Reason\n{A(20)}_1,RTO,refused\n".encode())})
        check(r.json()["rto"] == 1, "a returns report", r.text)
        for name, data in (("r.xls", b"x"), ("r.xlsx", b"PKx"), ("r.csv", b""), ("r.csv", b"a,b\n1,2\n")):
            check(says(go("POST", "/customers/returns", files={"file": (name, data)}), 400), f"a returns report that can't be read ({name})")
        check(go("POST", "/customers/returns", files={"file": ("r.xlsx", xlsx([["Order ID", "Return Type"], [A(21) + "_1", "Return"]]))}).json()["returns"] == 1, "a returns report as Excel")
        everyone = [{"key": "k", "name": n, "phone": P1 if n == "Asha" else "", "address": "1 Test Road", "city": "Kanpur", "state": "Uttar Pradesh", "pincode": "208001", "region": "North" if n == "Asha" else "",
                     "category": cat, "orders": 1, "pieces": 1, "returns": 0, "rto": 0, "suspicious": sus, "reasons": ["came back twice"] if sus else [], "order_ids": [A(20)], "marketplaces": ["meesho"], "last_order": "2026-12-01"}
                    for n, cat, sus in (("Asha", "normal", False), ("Ravi", "bulk", True))]

        async def everybody():
            s._customers.update(at=s.time.monotonic(), people=everyone)
            return everyone
        with shop.instead(customer_list=everybody):
            book = openpyxl.load_workbook(io.BytesIO(go("GET", "/customers/export.xlsx", params={"category": "bulk"}).content))
            check(book["Customers"].max_row == 2 and book["Suspicious"]["A2"].font.color.rgb.endswith("C0392B") and book["Normal (1-4)"]["B2"].value == f"+{P1}", "the Excel file: the customers shown, then a sheet each", book.sheetnames)
            s._customers["people"] = None
            found = lambda **q: [p["name"] for p in go("GET", "/customers", params=q).json()["customers"]]  # noqa: E731
            check((found(category="bulk"), found(suspicious="no"), found(suspicious="yes"), found(region="North"), found(state="Goa"), found(q="ravi"), found(q=A(20)[-6:])) ==
                  (["Ravi"], ["Asha"], ["Ravi"], ["Asha"], [], ["Ravi"], ["Asha", "Ravi"]), "the page's filters")
        s._customers["people"] = None

    with shop.part("Label PDFs"):
        kept = shop.save(P1, A(30), product_name="Asha", charm="5 (Infinite love)")
        for item, name in (("Wallet", "Ravi"), ("Pen", "Dev")):
            shop.save(P2, A(31), product_name=name, notes=f"Item: {item}")
        pages = pdf(label(A(30) + "_1"), label(A(32) + "_1", "Test Two"), label(A(32) + "_1"), "no order here", label(A(31) + "_1", title="Wallet Pen Combo"))
        fill = lambda data=pages, **form: go("POST", "/pdf/annotate", data=form, files={"file": ("a.pdf", data)})  # noqa: E731
        check(says(fill(overrides="[1"), 400, "overrides") and says(fill(b"nothing"), 400, "open pdf"), "what can't be read is refused")
        r = fill(position="middle", overrides=json.dumps({"1": "__none__", "2": kept["id"], "3": A(30)}), sort_labels="false")
        words = [p.get_text() for p in pymupdf.open(stream=r.content)]
        check(r.headers["x-matched-pages"] == "3" and r.headers["x-not-found-pages"] == "1" and sum("ORDER NOT FOUND" in w for w in words) == 1, "orders chosen by hand, one label left as it is", (dict(r.headers), words[-1][-300:]))
        check(fill(skip_unmatched="true", sort_labels="true").headers["x-not-found-pages"] == "3", "labels without an order are left as they are")
        check(says(fill(pdf("no order here"), output="txt", overrides='{"1": "__none__"}'), 400, "no names"), "no names to engrave")

        async def suspicious(rows, _):
            return ["SUSPICIOUS CUSTOMER: came back twice"] + [""] * (len(rows) - 1)
        with shop.instead(record_label_customers=suspicious):
            r = fill(skip_unmatched="true")
            check(any("SUSPICIOUS" in p.get_text() for p in pymupdf.open(stream=r.content)), "a suspicious customer's label says so")

        def cannot(*_, **__):
            raise s.PdfFailed("made-up")
        with shop.instead(make_filled_pdf=cannot):
            check(says(fill(), 503, "try again"), "the PDF can't be finished")
        look = lambda d, **kw: go("POST", "/pdf/preview", data={"page": 1, "details": d, **kw}, files={"file": ("a.pdf", pages)})  # noqa: E731
        check(says(look("{"), 400, "json") and says(look("{}", page=9), 400, "page"), "a preview that can't be made")
        check(all(look(d, position="middle").content[:4] == b"\x89PNG" for d in ("[]", '{"not_found": true, "id": "1"}', '{"not_found": true}', '{"product_name": "Asha", "check": true}')), "previews")
        check(says(go("POST", "/pdf/engraving-txt", files={"file": ("a.pdf", pdf("nothing"))}), 400, "no order ids"), "a PDF without orders")

    with shop.part("The AI"):
        s.claude_text = shop.real_ai
        s.AsyncAnthropic = PretendAI
        read = lambda text="Asha 5", **kw: go("POST", "/extract", json={"text": text, **kw})  # noqa: E731
        s._ai_client = None
        check(says(read(), 500, "ANTHROPIC_API_KEY") and says(read(" "), 400, "empty"), "without a key, or without a text")
        s.os.environ["ANTHROPIC_API_KEY"] = "made-up-key"
        row = {"order_id": A(40), "product_name": "Asha", "order_date": "2026-12-01"}
        PretendAI.answer = "Here it is: " + json.dumps([row, {**row, "charm": "5"}, "odd", {}]) + " done"
        r = read(effort="low").json()
        check(PretendAI.made[-1] == {"api_key": "made-up-key"} and r["orders"][0]["order_id"] == A(40), "an answer with words around it is read", r)
        r = go("POST", "/extract/bulk-file", files={"file": ("a.txt", ("Asha 5\n" * 9000).encode())}).json()
        check(len(r["orders"]) == 1 and r["orders"][0]["charm"] == "5", "a long file is read in parts, doubles are joined", {k: v for k, v in r.items() if k != "orders"})
        check(says(go("POST", "/extract/bulk-file", files={"file": ("a.txt", b"")}), 400, "empty"), "an empty file")
        for answer, stop in ((RuntimeError("busy"), "end_turn"), ("[]", "refusal")):
            PretendAI.answer, PretendAI.stop = answer, stop
            check(says(read(), 502, "failed") and says(go("POST", "/extract/bulk-file", files={"file": ("a.txt", b"Asha")}), 502, "failed"), f"the AI can't: {answer or stop}")
            check(says(go("POST", "/pdf/analyze", data={"model": s.EXTRACT_MODEL, "effort": "low"}, files={"file": ("a.pdf", pages)}), 502, "page 1"), "nor read a label")
        PretendAI.answer, PretendAI.stop = A(30) + "_1", "end_turn"
        s.ai_ready = lambda: False
        check(says(go("POST", "/pdf/analyze", data={"model": s.EXTRACT_MODEL}, files={"file": ("a.pdf", pages)}), 400, "configure"), "labels by AI need the key")
        s.ai_ready = lambda: True
        r = go("POST", "/pdf/analyze", data={"model": s.EXTRACT_MODEL, "effort": "low"}, files={"file": ("a.pdf", pages)}).json()
        check(all(p["detected_ids"] == [A(30) + "_1"] for p in r["pages"]), "labels read by the AI", r["summary"])
        check([s.parse_json_any(t) for t in ('x {"a": 1} y', "x [1", "none")] == [{"a": 1}, None, None], "answers that are not only JSON")
        with shop.instead(AI_PROVIDER="ollama", OLLAMA_MODEL=""):
            s._ai_client = None
            check(says(read(), 500, "OLLAMA_MODEL"), "another AI provider without a model")
            s.OLLAMA_MODEL = "made-up-model"
            check(says(read(), 500, "OLLAMA_API_KEY"), "or without its key")
            s.os.environ["OLLAMA_API_KEY"] = "made-up-key-2"
            PretendAI.answer = json.dumps({"orders": [row]})
            check(read().json()["orders"][0]["product_name"] == "Asha" and PretendAI.made[-1]["auth_token"] == "made-up-key-2", "and with both")
        s._ai_client = None

    with shop.part("The free reader of screenshots"):
        check(shop.run(s.ocr_health) == "not set up", "not set up")
        with shop.instead(OCR_URL="https://ocr.example.test"):
            for answer, health, text in (((200, {"text": "Order ID"}), "running", "Order ID"), ((503, ""), "answered 503", ""), (DOWN, "asleep or unreachable", "")):
                NET["ocr.example.test"] = answer
                check((shop.run(s.ocr_health), shop.run(s.ocr_text, b"x")) == (health, text), health)
