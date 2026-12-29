"""2-step login, the developer's login, the settings lock, page switches and the alert emails to the owner.

Runs the real app on a throwaway schema; no email leaves this computer.

    .venv/Scripts/python.exe tests/test_two_step.py
"""
import asyncio
import os
import re
import secrets
import sys
import time
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
SCHEMA = "charm_test_" + secrets.token_hex(6)
os.environ.update({"DB_SCHEMA": SCHEMA, "AUTH_SECRET": secrets.token_urlsafe(48), "ADMIN_PASSWORD": "legacy-pass-123", "ANTHROPIC_API_KEY": "",
                   "OLLAMA_API_KEY": "", "RESET_PASSWORD": "", "RESEND_API_KEY": "re_test_fake", "FRONTEND_URL": "http://localhost:3000",
                   "WA_NUMBERS": ""})

from whole_app import server  # noqa: E402
import security  # noqa: E402
import employees  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

mails, links, passed = [], [], 0
mail_works = {"value": True}


async def fake_send_email(to, subject, text, body_html):
    mails.append((to, subject, text))
    return mail_works["value"]


async def fake_reset(to, name, link):
    links.append((to, link.split("token=")[1]))
    return True

server.send_email, server.send_reset_email = fake_send_email, fake_reset


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def sql(q, *a):
    async def go():
        conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0, server_settings={"search_path": SCHEMA})
        try:
            return await conn.fetch(q, *a)
        finally:
            await conn.close()
    return asyncio.run(go())


clock = {"step": int(time.time() // 30)}
real_time = time.time


def code(key):
    """The next code nobody used yet: the clock moves on half a minute instead of the test waiting for it."""
    clock["step"] += 1
    security.time.time = lambda: clock["step"] * 30 + 5
    return security.totp_code(key, clock["step"])


def mailed(text):
    for _ in range(40):
        if any(text in m[1] for m in mails):
            return True
        real_sleep(0.05)
    return False


real_sleep = time.sleep


class Person:
    def __init__(self, c, email, password):
        self.c, self.email, self.password, self.key, self.token, self.unlock, self.device, self.backup = c, email, password, "", "", "", "", []

    def h(self, unlock=True):
        return {"Authorization": f"Bearer {self.token}", **({"X-Unlock": self.unlock} if unlock and self.unlock else {})}

    def keep(self, r):
        d = r.json()
        self.token, self.unlock = d.get("token", self.token), d.get("unlock", self.unlock)
        self.device, self.backup = d.get("device", self.device), d.get("backup_codes", self.backup)
        return d

    def go(self, method, url, unlock=True, **kw):
        return self.c.request(method, "/api" + url, headers=self.h(unlock), **kw)

    def first_step(self, device=""):
        r = self.c.post("/api/auth/login", json={"email": self.email, "password": self.password, "device": device})
        if r.status_code == 200 and "token" in r.json():
            self.keep(r)
        return r

    def login(self, trust=False):
        t = self.first_step().json()["ticket"]
        r = self.c.post("/api/auth/code", json={"ticket": t, "code": code(self.key), "trust": trust})
        assert r.status_code == 200, r.text
        return self.keep(r)

    def connect(self, password="", trust=False):
        r = self.go("POST", "/two-step/start", json={"password": password})
        assert r.status_code == 200, r.text
        self.key = r.json()["key"].replace(" ", "")
        assert r.json()["qr"].startswith("data:image/svg+xml") and r.headers["cache-control"] == "no-store"
        r = self.go("POST", "/two-step/confirm", json={"code": code(self.key), "trust": trust})
        assert r.status_code == 200, r.text
        return self.keep(r)


def main():
    print("Codes (RFC 6238 examples)")
    rfc = security.base64.b32encode(b"12345678901234567890").decode()
    for at, want in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")):
        check(security.totp_code(rfc, at // 30) == want, f"the code at {at}")
    check(security.totp_match(rfc, "287082", 89) == 1 and security.totp_match(rfc, "287082", 125) is None, "half a minute late is fine, more is not")

    with TestClient(server.app) as c:
        t = c.post("/api/auth/login", json={"password": "legacy-pass-123"}).json()["token"]
        own = Person(c, "owner@example.com", "mango-river-42")
        own.keep(c.post("/api/account/setup", headers={"Authorization": f"Bearer {t}"},
                        json={"name": "Priya", "email": own.email, "password": own.password}))

        print("The owner before connecting a phone")
        check(own.first_step().json()["scope"] == "full", "the login works as before")
        check(own.go("GET", "/saved-contacts").status_code == 200, "settings open as before")
        me = own.go("GET", "/auth/me").json()
        check(me["role"] == "owner" and me["two_step"]["on"] is False, "the app is told the 2-step login is off")
        r = own.go("POST", "/developer", json={"name": "Dev", "email": "dev@example.com"})
        check(r.status_code == 409, "no developer login before the owner's own phone")
        check(own.go("POST", "/two-step/start", json={"password": "wrong-one-1"}).status_code == 400, "connecting a phone needs the password")

        print("Connecting the owner's phone")
        other = own.token
        own.first_step()
        r = own.go("POST", "/two-step/start", json={"password": own.password})
        check(own.go("POST", "/two-step/confirm", json={"code": "000000"}).status_code == 400, "a wrong first code connects nothing")
        check(own.first_step().json().get("scope") == "full", "and the login still works without a code")
        d = own.connect(own.password)
        check(len(d["backup_codes"]) == 10 and len(set(d["backup_codes"])) == 10, "ten backup codes")
        check(c.get("/api/orders", headers={"Authorization": f"Bearer {other}"}).status_code == 401, "every other device is logged out")
        check(own.go("GET", "/orders").status_code == 200, "this device stays in")
        check(mailed("2-step login was turned on for the Owner"), "the owner gets an email")
        rows = [dict(r) for r in sql("SELECT * FROM two_step")]
        check(own.key not in str(rows) and not any(b in str(rows) or b.replace("-", "") in str(rows) for b in d["backup_codes"]),
              "the key and backup codes are not readable in the database")

        print("Logging in with a code")
        r = own.first_step()
        check(set(r.json()) == {"step", "ticket"}, "the right password alone gives no login")
        ticket = r.json()["ticket"]
        for path in ("/orders", "/auth/me", "/account"):
            check(c.get("/api" + path, headers={"Authorization": f"Bearer {ticket}"}).status_code == 401, f"the ticket opens nothing ({path})")
        r = c.post("/api/account/password", headers={"Authorization": f"Bearer {ticket}"}, json={"new_password": "steal-this-99"})
        check(r.status_code == 401, "nor changes the password")
        now = code(own.key)
        check(c.post("/api/auth/code", json={"ticket": "nonsense", "code": now}).status_code == 401, "a made-up ticket is refused")
        r = c.post("/api/auth/code", json={"ticket": ticket, "code": now[:3] + " " + now[3:]})
        check(r.status_code == 200, "the right code lets in (a space in it is fine)")
        own.keep(r)
        check(security.read_token(server.signing_key(), own.token)["exp"] - clock["step"] * 30 < 86500 and "device" not in r.json(),
              "a device that isn't trusted is logged out after a day")
        r = c.post("/api/auth/code", json={"ticket": own.first_step().json()["ticket"], "code": now})
        check(r.status_code == 400 and "already used" in r.json()["detail"], "the same code never works twice")
        for path in ("/orders", "/auth/me"):
            check(c.get("/api" + path, headers={"Authorization": f"Bearer {own.unlock}"}).status_code == 401, f"the settings key is not a login ({path})")

        print("Trusted device")
        own.login(trust=True)
        r = own.first_step(own.device)
        check(r.json().get("scope") == "full" and "ticket" not in r.json(), "a trusted device needs only the password")
        check(own.first_step("made-up-device").json().get("step") == "code", "a made-up device key does not count")
        sql("UPDATE trusted_devices SET expires_at = now() - interval '1 minute'")
        check(own.first_step(own.device).json().get("step") == "code", "after 30 days the code is asked again")

        print("Backup code")
        one = own.backup[0]
        r = c.post("/api/auth/code", json={"ticket": own.first_step().json()["ticket"], "code": one.upper()})
        check(r.status_code == 200, "a backup code lets in")
        own.keep(r)
        check(own.go("GET", "/auth/me").json()["two_step"]["backup_codes_left"] == 9, "nine left")
        r = c.post("/api/auth/code", json={"ticket": own.first_step().json()["ticket"], "code": one})
        check(r.status_code == 400, "it works only once")
        check(mailed("A backup code was used for the Owner"), "the owner gets an email")
        server._code_tries.clear()

        print("Sensitive settings")
        own.login()
        doors = [("GET", "/employee"), ("GET", "/developer"), ("GET", "/saved-contacts"), ("GET", "/catalogue"), ("GET", "/settings/bot-rule"),
                 ("GET", "/account/logins"), ("GET", "/system/status"), ("POST", "/account/logout-others"), ("POST", "/employee/reset-code"),
                 ("POST", "/two-step/backup-codes"), ("POST", "/settings/order-form/publish"), ("DELETE", "/wa/numbers/none")]
        for m, u in doors:
            check(own.go(m, u, unlock=False).status_code == 423, f"locked without a fresh code: {m} {u}")
        r = own.go("POST", "/account/password", unlock=False, json={"current_password": own.password, "new_password": "tulip-anchor-58"})
        check(r.status_code == 423, "locked: changing the password")
        check(own.go("GET", "/orders", unlock=False).status_code == 200 and own.go("GET", "/wa/numbers", unlock=False).status_code == 200, "the other pages stay open")
        check(own.go("GET", "/saved-contacts").status_code == 200, "open right after the login's code")
        clock["step"] += 31
        security.time.time = lambda: clock["step"] * 30 + 5
        check(own.go("GET", "/saved-contacts").status_code == 423, "locked again after 15 minutes")
        own.keep(own.go("POST", "/two-step/unlock", json={"code": code(own.key)}))
        check(own.go("GET", "/saved-contacts").status_code == 200, "a new code opens them")

        print("Guessing")
        t = own.first_step().json()["ticket"]
        got = [c.post("/api/auth/code", json={"ticket": t, "code": "000000"}).status_code for _ in range(7)]
        check(got[:5] == [400] * 5 and got[5:] == [429] * 2, "five wrong codes, then a 15-minute stop", got)
        check(c.post("/api/auth/code", json={"ticket": t, "code": code(own.key)}).status_code == 429, "even the right code waits then")
        server._code_tries.clear()

        print("The developer's login")
        r = own.go("POST", "/developer", json={"name": "Dev", "email": own.email})
        check(r.status_code == 400, "it can't have the owner's email")
        r = own.go("POST", "/developer", json={"name": "Dev", "email": "Dev@Example.com", "password": "12345678"})
        check(r.status_code == 400, "a weak password is refused")
        r = own.go("POST", "/developer", json={"name": "Dev", "email": "Dev@Example.com", "password": "copper-lamp-31"})
        check(r.status_code == 200 and r.json()["password"] == "", "added, with the password the owner chose")
        dev = Person(c, "dev@example.com", "copper-lamp-31")
        check(dev.first_step().json()["scope"] == "enroll", "first login: connect a phone")
        check(dev.go("GET", "/orders").status_code == 403, "nothing opens before that")
        r = dev.go("POST", "/account/password", json={"new_password": "steal-this-99"})
        check(r.status_code == 403, "nor can the password be changed")
        dev.connect()
        me = dev.go("GET", "/auth/me").json()
        check(me["role"] == "developer" and me["email"] == "dev@example.com" and dev.go("GET", "/orders").status_code == 200, "then the app opens")
        check(own.go("GET", "/orders").status_code == 200, "the owner stays logged in")
        for m, u, b in (("GET", "/developer", None), ("PATCH", "/developer", {"key": "enabled", "enabled": True}), ("POST", "/developer/reset-code", None),
                        ("POST", "/developer/password", {"password": "nice-try-77"}), ("PUT", "/account/session", {"session_days": 7})):
            check(dev.go(m, u, json=b).status_code == 403, f"only the owner: {m} {u}")
        check(dev.go("GET", "/employee").status_code == 200, "the developer can manage staff")
        r = dev.go("PUT", "/account/profile", json={"name": "Dev", "email": own.email, "current_password": dev.password})
        check(r.status_code == 400, "the developer can't take the owner's email")
        dev.go("PUT", "/account/profile", json={"name": "Dev Two", "email": dev.email})
        check(own.go("GET", "/auth/me").json()["name"] == "Priya" and dev.go("GET", "/auth/me").json()["name"] == "Dev Two", "each changes only their own name")
        bad = {**dev.h(False), "X-Unlock": own.unlock}
        check(c.get("/api/employee", headers=bad).status_code == 423, "one person's settings key is no use to another")

        print("Pages switched off for the developer")
        for page, m, u in (("orders", "GET", "/orders/export.csv"), ("customer-database", "GET", "/customers"), ("set-whatsapp", "POST", "/wa/numbers"),
                           ("set-employee", "GET", "/employee"), ("set-security", "GET", "/account/logins")):
            own.go("PATCH", "/developer", json={"key": f"show:{page}", "enabled": False})
            check(dev.go(m, u, json={} if m == "POST" else None).status_code in (403, 422) and page in dev.go("GET", "/auth/me").json()["hidden"], f"{page} is off")
        check(dev.go("GET", "/saved-contacts").status_code == 200, "a page that is on still works")
        check(own.go("GET", "/customers").status_code == 200, "the owner sees everything")
        own.go("PATCH", "/developer", json={"key": "show:customer-database", "enabled": True})
        check(dev.go("GET", "/customers").status_code == 200, "switched on again")
        own.go("PATCH", "/developer", json={"key": "show:set-employee", "enabled": True})
        check(own.go("PATCH", "/developer", json={"key": "show:nothing", "enabled": True}).status_code == 400, "an unknown page is refused")

        print("Developer: forgotten password, lost phone, switched off")
        dev.login(trust=True)
        c.post("/api/auth/forgot", json={"email": dev.email})
        check(links and links[-1][0] == dev.email, "the reset link goes to the developer's own email")
        old = dev.token
        check(c.post("/api/auth/reset", json={"token": links[-1][1], "password": "silver-gate-20"}).status_code == 200, "new password set")
        check(c.get("/api/orders", headers={"Authorization": f"Bearer {old}"}).status_code == 401, "their devices are logged out")
        dev.password = "silver-gate-20"
        check(dev.first_step(dev.device).json().get("step") == "code", "the email link alone does not get in: the code is still asked, on the trusted device too")
        check(own.go("GET", "/orders").status_code == 200 and own.first_step().status_code == 200, "the owner's password is unchanged")
        own.go("POST", "/developer/reset-code")
        check(dev.first_step().json()["scope"] == "enroll", "after the owner resets the lost phone, a new one is connected")
        dev.connect()
        own.go("PATCH", "/developer", json={"key": "enabled", "enabled": False})
        check(dev.go("GET", "/orders").status_code == 401 and dev.first_step().status_code == 401, "switched off: out at once, and no way back in")
        n = len(links)
        c.post("/api/auth/forgot", json={"email": dev.email})
        check(len(links) == n, "and no reset link")
        own.go("PATCH", "/developer", json={"key": "enabled", "enabled": True})
        server._login_failures.clear()

        print("Staff")
        r = own.go("POST", "/employee/password", json={"password": "11111111"})
        check(r.status_code == 400, "a weak staff password is refused")
        check(own.go("POST", "/employee/password", json={"password": "paper-boat-64"}).status_code == 200, "the owner sets the staff password")
        staff = Person(c, employees.USERNAME, "paper-boat-64")
        check(staff.first_step().json()["scope"] == "enroll", "staff connect their own phone")
        staff.connect()
        check(staff.go("GET", "/orders").status_code == 200 and staff.go("GET", "/employee").status_code == 403, "then see only what is allowed")
        check(staff.go("GET", "/settings/bot-rule", unlock=False).status_code == 423 and staff.go("GET", "/settings/bot-rule").status_code == 200, "the lock holds for staff too")
        check(staff.go("GET", "/saved-contacts").status_code == 403, "Saved contacts is off for staff at first")
        own.go("PATCH", "/employee", json={"key": "show:set-saved", "enabled": True})
        check(staff.go("GET", "/saved-contacts").status_code == 200, "until the owner switches it on")
        own.go("PATCH", "/employee", json={"key": "show:orders", "enabled": False})
        check(staff.go("GET", "/orders/export.csv").status_code == 403 and "orders" in staff.go("GET", "/auth/me").json()["hidden"], "Orders switched off")
        for page in ("set-employee", "set-security"):
            check(own.go("PATCH", "/employee", json={"key": f"show:{page}", "enabled": True}).status_code == 400, f"{page} can never be given to staff")
        own.go("POST", "/employee/password", json={"password": "river-stone-11", "must_change": True})
        staff.password = "river-stone-11"
        check(staff.first_step().json()["scope"] == "password", "a password to be changed at the first login")
        r = staff.go("POST", "/account/password", json={"new_password": "hill-cloud-52"})
        check(set(r.json()) == {"step", "ticket"}, "after choosing it the phone code is still asked")
        staff.password = "hill-cloud-52"
        staff.login()
        check(staff.go("GET", "/customer-data").status_code == 200, "then the app opens")

        print("Changing the owner's password")
        own.login()
        r = own.go("POST", "/account/password", json={"current_password": own.password, "new_password": "tulip-anchor-58"})
        own.keep(r)
        own.password = "tulip-anchor-58"
        check(own.go("GET", "/saved-contacts").status_code == 200 and staff.go("GET", "/customer-data").status_code == 401, "this device stays in, all others are out")
        check(security.read_token(server.signing_key(), own.token)["exp"] - clock["step"] * 30 < 86500, "it does not make the login longer")
        check(mailed("The Owner's password was changed"), "the owner gets an email")
        mails.clear()
        own.go("PUT", "/account/profile", json={"name": "Priya", "email": "new@example.com", "current_password": own.password})
        check(mailed("login email was changed"), "changing the email sends an alert")
        real_sleep(0.2)
        check({m[0] for m in mails} == {"new@example.com", "owner@example.com"}, "to the new and the old address")
        own.email = "new@example.com"
        check(not any(x in str(mails) for x in (own.password, own.key, *own.backup)), "no password, key or code in any email")

        print("Everything lost: the emergency password")
        server.RESET_PASSWORD = "emergency-pass-9"
        r = c.post("/api/auth/login", json={"email": own.email, "password": "emergency-pass-9"})
        check(r.json()["scope"] == "password", "it only lets the owner choose a new password")
        own.keep(r)
        check(own.go("GET", "/orders").status_code == 403, "nothing else opens")
        check(own.keep(own.go("POST", "/account/password", json={"new_password": "brand-new-pass-5"}))["scope"] == "enroll", "then a new phone must be connected")
        server.RESET_PASSWORD, own.password = "", "brand-new-pass-5"
        check(own.first_step().json()["scope"] == "enroll", "and it can't be skipped by logging in again")
        check(own.go("GET", "/orders").status_code == 403, "nothing opens without a phone")
        own.connect()
        check(own.go("GET", "/orders").status_code == 200, "then the app opens")
        check(mailed("emergency reset password was used"), "the owner gets an email")

        print("A failed alert email is shown")
        mail_works["value"] = False
        own.go("POST", "/two-step/backup-codes")
        for _ in range(40):
            seen = own.go("GET", "/account/logins").json()
            if any(e["method"] == "alert_email" and not e["success"] for e in seen):
                break
            real_sleep(0.1)
        check(any(e["method"] == "alert_email" and not e["success"] for e in seen), "in Recent activity")
        check(len({e["who"] for e in seen}) >= 1 and own.go("GET", "/orders").status_code == 200, "and nothing else is disturbed")

    with TestClient(server.app) as c:
        own.c = c
        own.login()
        check(own.go("GET", "/orders").status_code == 200, "the code still works after a restart")
    print(f"\nAll {passed} checks passed.")


try:
    main()
finally:
    security.time.time = real_time

    async def drop():
        conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)
        await conn.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
        await conn.close()
    asyncio.run(drop())
