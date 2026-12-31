"""Whole made-up chats: a form without a charm, then the charm in the chat; a customer called Rakhi; and "sab theek hai" as the
answer to a missing name. Every name and number is made up. Faked WhatsApp and AI.

    cd backend
    .venv/Scripts/python.exe tests/test_charm_after_form.py
"""
from made_up_shop import LABEL, Shop

shop = Shop("charm_after_form")
s, say, check, order = shop.server, shop.say, shop.check, shop.order


def P(n):  # a customer
    return f"9190000007{n:02}"


def A(n):  # their order
    return f"3600000000000007{n:02}"


def form(n, *lines, qty=1):
    return "\n".join(["Order form", f"Quantity: {qty}", *([f"Combo of {len(lines)} items"] if qty == 1 else []), f"Order ID: {A(n)}", *lines])


def gives(**details):
    return {"action": "collect", **details}


def rows(n):
    return [(o["product_name"], o["charm"], o["extra_charms"] or "") for o in shop.orders(P(n))]


def chat(n, lines, names, charm, said, **more):
    """The form without a charm, then the charm; returns what the bot said and what is saved."""
    first = say(P(n), form(n, *lines, **more), turn=gives(order_id=A(n), product_name=names))
    out = say(P(n), said, turn=gives(charm=charm))
    return first, out, rows(n)


with shop as c:
    with shop.part("A form without a charm, then the charm in the chat"):
        SET = ["Wallet - Name: Asha Rao", "Pen - Name: Asha", "Metal keychain - Front side: AR"]
        first, out, got = chat(1, SET, "Wallet: Asha Rao | Pen: Asha | Metal keychain: AR", "7", "7")
        check("charm" in first.lower(), "the charm is asked for", first)
        check(("Asha Rao", "7 (Horse with anchor)", "") in got and len(got) == 3 and "7 (Horse with anchor)" in out, "it is saved on the wallet, and the customer sees it", (got, out))
        first, out, got = chat(2, ["Passport cover - Name: Asha 7", "Passport cover - Name: Ravi 12"],
                               "Passport cover: Asha 7 | Passport cover: Ravi 12", "7, 12", "7 and 12")
        check(got == [("Asha | Ravi", "7 (Horse with anchor) | 12 (Love)", "")], "two covers, '7 and 12': one each, and no extra to pay", (got, out))
        four = ("Ravi", "Meena", "Dev", "Tara")
        first, out, got = chat(3, [f"Passport cover - Name: {x}" for x in four], " | ".join(f"Passport cover: {x}" for x in four),
                               "Dev: 11 | Tara: 14 | Ravi: 7 | Meena: 44", "11 Dev\n14 Tara\n7 Ravi\n44 Meena")
        check(got == [("Ravi | Meena | Dev | Tara", "7 (Horse with anchor) | 44 (Bow) | 11 (Small camera) | 14 (Pirates)", "")], "four covers: every charm on its own person", (got, out))
        check("₹" not in out, "nothing extra is asked for", out)
        first, out, got = chat(4, ["Wallet - Name: Asha", "Passport cover - Name: Ravi", "Pen - Name: Dev"],
                               "Wallet: Asha | Passport cover: Ravi | Pen: Dev", "12", "12")
        check({("Asha", "12 (Love)", ""), ("Ravi", "12 (Love)", ""), ("Dev", "", "")} == set(got), "one charm for a wallet and a cover: on both, not on the pen", (got, out))
        first, out, got = chat(5, ["Wallet - Name: Asha", "Set 2: Wallet - Name: Ravi, Charm: same as Set 1"], "Asha", "5, 7", "5 and 7", qty=2)
        check(got == [("Asha | Ravi", "5 (Infinite love) | 7 (Horse with anchor)", "")], "two sets: a charm each", (got, out))
        first, out, got = chat(6, ["Wallet - Name: Asha", "Wallet - Name: Ravi", "Wallet - Name: Dev"],
                               "Wallet: Asha | Wallet: Ravi | Wallet: Dev", "5, 7", "5 and 7")
        note = shop.orders(P(6))[0]["notes"]
        check("Check charm: 5" in note and "7" in note and not any(x[1] or x[2] for x in got), "two charms for three wallets: the team is told, nothing guessed", (got, note))
        say(P(6), form(6, "Wallet - Name: Asha", "Wallet - Name: Ravi", "Wallet - Name: Dev"))
        check("Check charm: 5" in (shop.orders(P(6))[0]["notes"] or ""), "the form sent again without a charm: the team's note stays", shop.orders(P(6))[0]["notes"])
        say(P(6), form(6, "Wallet - Name: Asha, Charm: 5", "Wallet - Name: Ravi, Charm: 7", "Wallet - Name: Dev, Charm: 12"))
        check(rows(6) == [("Asha | Ravi | Dev", "5 (Infinite love) | 7 (Horse with anchor) | 12 (Love)", "")] and "Check charm" not in (shop.orders(P(6))[0]["notes"] or ""),
              "the charms given in the form: saved, and the note is gone", (rows(6), shop.orders(P(6))[0]["notes"]))
        say(P(1), form(1, *SET))
        check(("Asha Rao", "7 (Horse with anchor)", "") in rows(1) and len(rows(1)) == 3, "the same old form sent again: the charm stays", rows(1))
        say(P(1), form(1, "Wallet - Name: Asha Rao, Charm: 12", *SET[1:]))
        check(("Asha Rao", "12 (Love)", "") in rows(1), "another charm in the form: that one", rows(1))
        say(P(7), f"Order form\nQuantity: 1\nOrder ID: {A(7)}\nWallet - Name: Asha", turn=gives(order_id=A(7), product_name="Asha"))
        out = say(P(7), "5", turn=gives(charm="5"))
        check(rows(7) == [("Asha", "5 (Infinite love)", "")], "one item: as before", (rows(7), out))

    with shop.part("A customer called Rakhi"):
        say(P(20), f"{A(20)}\n\nRakhi Rao - 12", turn=gives(order_id=A(20), product_name="Rakhi Rao", charm="12"))
        say(P(20), f"Order form\nQuantity: 1\nOrder ID: {A(20)}\nDiary - Name: Rakhi Rao, Charm: 12", turn=gives(order_id=A(20), product_name="Rakhi Rao", charm="12"))
        out = say(P(20), f"{A(21)}\n\nMeena K - 7", turn=gives(order_id=A(21), product_name="Meena K", charm="7"))
        got = [(o["product_name"], o["charm"], o["notes"] or "") for o in shop.orders(P(20))]
        check(len(got) == 2 and {x[:2] for x in got} == {("Rakhi Rao", "12 (Love)"), ("Meena K", "7 (Horse with anchor)")} and not any("Rakhi" in x[2] for x in got),
              "their next order gets no Rakhi item, and keeps its charm", (got, out))

    with shop.part("Not a name"):
        shop.save(P(30), A(30), product_name="Asha", charm="5 (Infinite love)", notes="Item: Diary")
        ask = {"order_id": A(30), "entries": s.label_missing(shop.orders(P(30)), "[set: pen, diary] Diary and Pen", 1, None)}
        check(any(e["need"] == ["name"] for e in ask["entries"]), "the pen has no name", ask)
        say(P(30), "hello")
        shop.db("execute", "UPDATE wa_contacts SET details_ask=$3, details_ask_at=now() WHERE number_label=$1 AND customer_phone=$2", LABEL, P(30), ask)
        for text in ("Nothing is missing", "sab theek hai", "ek diary aur ek pen hai"):
            say(P(30), text)
        check([x[0] for x in rows(30) if x[0]] == ["Asha"], "'Nothing is missing', 'sab theek hai': nothing is saved as a name", rows(30))
        say(P(30), "Asha Rao")
        check("Asha Rao" in [x[0] for x in rows(30)], "the name itself still is", rows(30))
