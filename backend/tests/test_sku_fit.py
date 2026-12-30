"""Owner (24 Dec 2026): a label holds only what its SKU and quantity need. Forms sent again, two of the same item in a
combo and "same as Set 1" copies never print more pieces; more names or charms are "(extra)"; Caption passport cover
counts only when the SKU is one. Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_sku_fit.py
"""
import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

import asyncpg
import httpx
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

SCHEMA = "charm_test_sku_fit"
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
import label_text  # noqa: E402
from whole_app import server  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

passed, SENT = 0, []


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


async def fake_wa_post(cfg, path, payload):
    SENT.append(payload)
    return httpx.Response(200, json={"messages": [{"id": "wamid." + secrets.token_hex(8)}]}, request=httpx.Request("POST", "https://x.test"))


REAL = server.wa_post
server.wa_post = fake_wa_post


def row(at, name, charm="", colour="", notes="Item: Passport cover", **kw):
    return {"id": f"r{at}", "order_id": "OD100000000000000501", "created_at": f"2026-01-01T10:{at:02d}", "product_name": name,
            "charm": charm, "colour": colour, "notes": notes, "quantity": "", "caption": "", "extra_names": "", "extra_charms": "",
            "extra_paid": False, "extra_pens": "", "source": "whatsapp", **kw}


COVERS = {"sku": "Tan-&-Blue-Imported-Passportcover-combo", "products_fixed": "2 Imported Passport Cover",
          "items_fixed": "2 passport cover", "title": "Document Holder (4 Card Slots, Pack of 2)"}
ONE = {"sku": "Tan-Imported-Passportcover", "products_fixed": "Imported Passport Cover", "items_fixed": "passport cover", "title": "Document Holder"}
CAPTION = {"sku": "8000-caption-pc-tan", "products_fixed": "Caption Passport Cover", "items_fixed": "passport cover", "title": "Document Holder"}
KEYS = {"sku": "keys5", "products_fixed": "5 Metal Keychain", "items_fixed": "5 metal keychain", "title": "Metal keychain pack of 5"}
THREE = {"sku": "three", "products_fixed": "MK Wallet, MK Passport Cover, MK Keychain", "items_fixed": "wallet, passport cover, leather keychain",
         "title": "Wallet (Pack of 3)"}


def box(rows, listing, qty=1):
    lines = server.product_stamp(rows, label_text.listing_title(listing), qty, listing)[1]
    return [x for x in lines if "  Name - " in x], [str(x) for x in lines if isinstance(x, server.Alert)], [str(x) for x in lines]


def txt(rows, listing, qty=1):
    return E.build_txt(E.txt_blocks_for_page(rows, label_text.listing_title(listing), qty, "1"))


def missing(rows, listing, qty=1):
    return server.label_missing(rows, label_text.listing_title(listing), qty, listing)


P = "Imported Passport Cover  Name - "
try:
    print("Only the SKU's pieces")
    again = [row(20, "Asha K | Meena K", "1, 36 | 1, 36", "Pink | Navy Blue"), row(5, "Asha K | Asha K", "1, 36 | 1, 36", "Pink")]
    got, red, _ = box(again, COVERS)
    check(got == [P + "Asha K  Charm - 1, 36  Colour - Pink", P + "Meena K  Charm - 1, 36  Colour - Navy Blue"] and not red,
          "two saved rows on a SKU of 2 covers: 2 pieces, no extra", got)
    check(txt(again, COVERS).split("\r\n")[1:3] == ["Asha K", "Meena K"] and "(2)" in txt(again, COVERS), "the .txt has the same 2", txt(again, COVERS))
    got, red, _ = box([row(5, "Meena arora | Passport cover: ravi arora", "4 | 4", "Pink"), row(9, "Ravi arora | Passport cover: ravi arora", "26 | 26", "Peach")], COVERS)
    check(got == [P + "Meena arora  Charm - 4  Colour - Pink", P + "Ravi arora  Charm - 26  Colour - Peach"] and not red,
          "each name goes with its own charm and colour", got)
    got, _, _ = box([row(1, "NILA 22 / KAVI", "22, 20"), row(7, "Passport cover: NILA | Passport cover: KAVI", "Passport cover: 22 | Passport cover: 20",
                                                             "Passport cover: Red | Passport cover: Navy Blue")], COVERS)
    check(got == [P + "NILA  Charm - 22  Colour - Red", P + "KAVI  Charm - 20  Colour - Navy Blue"], "the latest form is used", got)
    two = "Front: Ram, Back: Om"
    keys = [row(k, " | ".join([n] * 5), notes="Item: Keychain") for k, n in ((1, "Ram"), (2, "Ram"), (3, "Ram"), (4, two))]
    got, _, _ = box(keys, KEYS)
    check(got == [f"Metal Keychain  Name - {two}"] * 5, "a pack of 5 keychains prints 5", got)
    got, red, _ = box([row(1, "Sam", "47", notes="Item: Wallet"), row(2, "Sam", "47"),
                       row(3, "Wallet: Sam | Passport cover: Sam | Leather keychain: Sam", "Wallet: 16 | Passport cover: 31, 1, 4 | Leather keychain: 47",
                           notes="Item: Leather keychain")], THREE)
    check(got == ["MK Wallet  Name - Sam  Charm - 16", "MK Passport Cover  Name - Sam  Charm - 31, 1, 4 (extra)", "MK Keychain  Name - Sam  Charm - 47"]
          and red == [server.EXTRA_NOTE], "a combo sent again: every item's own charm; the 3rd charm is extra", (got, red))
    got, red, _ = box([row(1, "Asha", "1"), row(2, "Ravi", "2"), row(3, "Dev", "3")], COVERS)
    check(got == [P + "Asha  Charm - 1", P + "Ravi, Dev (extra)  Charm - 2"] and red == [server.EXTRA_NOTE], "a third name on 2 covers is extra", got)
    got, _, _ = box([row(1, "Asha", "1"), row(2, "Ravi", "2")], COVERS)
    check(got == [P + "Asha  Charm - 1", P + "Ravi  Charm - 2"], "a name per row stays a name per piece", got)
    got, _, _ = box([row(1, "Asha | Ravi", "1 | 2", quantity="4")], COVERS)
    check(len(got) == 2, "a bigger quantity in the form adds no piece", got)
    shared = [row(1, "Asha", "1", _shared=True), row(2, "Ravi", "2", _shared=True)]
    check(not box(shared, ONE)[1], "an order on several labels: no name is called extra")
    _, red, _ = box([row(1, "Asha | Ravi | Asha | Asha", "47, 47 | 40")], COVERS)
    check("Check charm: 47, 47 | 40" in red, "charms that can't be told apart are written for the team", red)

    print("Caption passport cover")
    chose = [row(1, "Asha | Ravi", "1, 39, 4 | 1, 31, 28", notes="Item: Passport cover; Caption passport cover")]
    got, red, lines = box(chose, COVERS)
    check(got == [P + "Asha  Charm - 1, 39, 4 (extra)", P + "Ravi  Charm - 1, 31, 28 (extra)"], "not a Caption SKU: 2 charms a cover, the 3rd extra", got)
    check(red == [server.EXTRA_NOTE, server.NOT_CAPTION_NOTE] and not any("Notes:" in x for x in lines), "red check note, no Caption note", lines)
    trio = [row(1, "Asha / Ravi / Dev", "1, 2, 3", notes="Caption passport cover")]
    got, _, _ = box(trio, ONE)
    check(got == [P + "Asha, Ravi, Dev (extra)  Charm - 1, 2, 3 (extra)"], "3 names on a plain cover: 1 and 2 extra", got)
    check("Ravi (extra)\r\nDev (extra)" in txt(trio, ONE), "the .txt marks them (extra)", txt(trio, ONE))
    got, red, _ = box(trio, CAPTION)
    check(got == ["Caption Passport Cover  Name - Asha / Ravi / Dev  Charm - 1, 2, 3"] and not red, "a Caption SKU: all 3 free", (got, red))
    got, red, _ = box([row(1, "Asha", "1", notes="", caption="Happy journey")], ONE)
    check(got == [P + "Asha, Happy journey (extra)  Charm - 1"] and server.NOT_CAPTION_NOTE in red, "a caption line on a plain cover is extra", got)
    check("each cover includes 1 name and 2 charms" in server.details_ask_text("OD1", missing(trio, ONE)), "the customer is told why")

    with TestClient(server.app) as c:
        run = c.portal.call
        server.WA_ALL[:] = [{"logical_id": "Shop", "token": "x", "active": True, "bot_mode": "ask"}]
        cfg, phone, oid = server.WA_ALL[0], "919000000601", "100000000000000601"

        def saved(o=oid):
            async def get():
                return [server.row_dict(r) for r in await server.db().fetch(
                    f"SELECT {server.ORDER_SELECT} FROM orders WHERE order_id=$1 ORDER BY created_at, id", o)]
            return run(get)

        def put(o=oid, **kw):
            async def go():
                return await server.insert_order({"order_id": o, "channel": "Shop", "customer_phone": phone, "source": "whatsapp", **kw})
            return run(go)

        print("Saving the form")
        put(product_name="Asha", charm="1")
        put(product_name="Asha", charm="1", notes="Item: Passport cover")
        form = (f"Order form\nQuantity: 1\nCombo of 2 items\nOrder ID: {oid}\nPassport cover - Name: Asha, Charm: 1, 36, Colour: Navy Blue / Indigo\n"
                "Passport cover - Name: Ravi, Charm: 2, 31, 4, Colour: Lavender/Light Purple")
        shown = run(server.save_form_sets, "Shop", phone, oid, form)
        rows = [r for r in saved() if "|" in r["product_name"]]
        check(len(rows) == 1 and rows[0]["product_name"] == "Asha | Ravi" and rows[0]["colour"] == "Navy Blue / Indigo | Lavender/Light Purple",
              "two covers in one form: one row, a name and full colour each", saved())
        check(rows[0]["extra_charms"].startswith("Ravi: 4") and shown["extra"], "the 3rd charm waits for the payment", rows)
        check("Passport cover: Ravi" in shown["product_name"], "the customer sees both", shown)
        got, red, _ = box(saved()[::-1], COVERS)
        check(len(got) == 2 and "4 (King) (extra)" in got[1] and "(extra)" not in got[0], "the label: 2 pieces, the extra on Ravi's only", got)
        oid2 = "100000000000000602"
        put(oid2, product_name="Old", notes="Item: Passport cover")
        put(oid2, product_name="Older", notes="Item: Passport cover")
        run(server.save_form_sets, "Shop", phone, oid2,
            f"Order form\nQuantity: 2\nCombo of 2 items\nOrder ID: {oid2}\nPassport cover - Name: Asha, Charm: 1\nPassport cover - Name: Ravi, Charm: 2\n"
            "Set 2: Passport cover - Name: same as Set 1, Charm: same as Set 1\nSet 2: Passport cover - Name: same as Set 1, Charm: same as Set 1")
        rows = saved(oid2)
        check(len(rows) == 1 and rows[0]["product_name"] == "Asha | Ravi | Asha | Ravi", "a new form replaces the old rows; sets in order", rows)
        got, red, _ = box(rows, COVERS)
        check([x.split("Name - ")[1][:4] for x in got] == ["Asha", "Ravi"] and not red, "quantity 2 on a label for 1: 2 pieces, no extra", got)
        one = server.order_form.parse_items("Order form\nQuantity: 1\nPassport cover - Name: Asha / Ravi / Dev, Charm: 1, 2, 3")[0]
        check((one["name"], one["xname"]) == ("Asha", "Ravi | Dev"), "the 2nd and 3rd name without Caption are extra", one)

        print("Asking for the payment")
        oid3 = "100000000000000603"
        put(oid3, product_name="Asha | Ravi", charm="1 (Plane), 39 (Car), 4 (King) | 1 (Plane), 31 (Mr), 28 (Specs)", quantity="2",
            notes="Item: Passport cover; Caption passport cover")
        run(server.record_message, "Shop", phone, "in", "text", "hi", "c9", "received", "customer")
        asks = missing(saved(oid3), COVERS)
        for _ in range(2):  # a label downloaded twice moves the extras once
            run(server.save_extras, missing(saved(oid3), COVERS))
        r = saved(oid3)[0]
        check(r["charm"] == "1 (Plane), 39 (Car) | 1 (Plane), 31 (Mr)" and r["extra_charms"] == "Asha: 4 (King); Ravi: 28 (Specs)", "extras wait on the order", r)
        check(not missing(saved(oid3), COVERS), "asked already: not asked again")
        got, _, _ = box(saved(oid3), COVERS)
        check(got == [P + "Asha  Charm - 1 (Plane), 39 (Car), 4 (King) (extra)", P + "Ravi  Charm - 1 (Plane), 31 (Mr), 28 (Specs) (extra)"],
              "the next label shows each extra on its own piece", got)
        SENT.clear()
        ask = [{"order_id": oid3, "channel": "Shop", "phone": phone, "entries": asks}]
        server.ORDER_FORMS["Shop"] = {"live_id": "123", "live_keys": ["order_id"]}
        keep_on, server.BOT_RULE["menu_on"] = server.BOT_RULE.get("menu_on"), True
        check(run(server.send_detail_asks, ask) == 1, "the customer is asked")
        first = json.dumps(SENT[0], ensure_ascii=False)
        check("Edit details" in first and "extra charm 4 (King)" in first and "₹40" in first and "edit the form" in first, "the extras, the amount and the form to edit", first)
        check(len(SENT) == 2 and "₹40" in json.dumps(SENT[1], ensure_ascii=False) and "screenshot" in json.dumps(SENT[1]), "then the payment message", SENT[1:])
        n = len(SENT)
        check(run(server.send_detail_asks, ask) == 0 and len(SENT) == n, "once a day")
        server.BOT_RULE["menu_on"] = keep_on

        async def edited(paid):  # the customer edits the form instead of paying; everything is put back after
            await server.db().execute("UPDATE wa_contacts SET inquiry_photos=$2 WHERE customer_phone=$1", phone, paid)
            before = await server.db().fetch("SELECT id, notes, extra_charms FROM orders WHERE order_id=$1", oid3)
            await server.drop_unpaid("Shop", phone, oid3, "Order form\nPassport cover - Name: Asha, Charm: 1")
            after = await server.db().fetchrow("SELECT notes, charm, extra_charms FROM orders WHERE order_id=$1", oid3)
            state = await server.db().fetchval("SELECT inquiry_status FROM wa_contacts WHERE customer_phone=$1", phone)
            for b in before:
                await server.db().execute("UPDATE orders SET notes=$2, extra_charms=$3 WHERE id=$1", b["id"], b["notes"], b["extra_charms"])
            return dict(after), state
        after, state = run(edited, True)
        check(after["extra_charms"] and state == "open", "a payment screenshot came: an edited form keeps the extras", (after, state))
        after, state = run(edited, False)
        check(not after["extra_charms"] and after["charm"] == "1 (Plane), 39 (Car) | 1 (Plane), 31 (Mr)" and "Caption" not in after["notes"]
              and state == "resolved", "form edited instead: the unpaid extras and the waiting payment go", (after, state))
        r = run(server.confirm_extra_charms, r["id"], server.ExtraCharmsIn(confirm=True))
        got, red, _ = box([r], COVERS)
        check(got[0].endswith("4 (King) (paid for extra)") and got[1].endswith("28 (Specs) (paid for extra)") and server.EXTRA_NOTE not in red,
              "paid: each piece says (paid for extra)", got)
        oid4 = "100000000000000604"
        put(oid4, product_name="Asha", notes="Item: Passport cover")
        put(oid4, product_name="Ravi", notes="Item: Passport cover")
        put(oid4, product_name="Dev", notes="Item: Passport cover")
        run(server.save_extras, missing(saved(oid4), COVERS))
        held = next(r for r in saved(oid4) if r["extra_names"])
        check(held["extra_names"] == "Dev", "an extra name from another row waits", held)
        run(server.confirm_extra_charms, held["id"], server.ExtraCharmsIn(confirm=False))
        got, red, _ = box(saved(oid4), COVERS)
        check(got == [P + "Asha", P + "Ravi"] and not red and not missing(saved(oid4), COVERS), "dropped: gone from the label, never asked again", got)
    print(f"\nALL {passed} CHECKS PASSED")
finally:
    server.wa_post = REAL
    asyncio.run(drop())
    print(f"(dropped test schema {SCHEMA})")
