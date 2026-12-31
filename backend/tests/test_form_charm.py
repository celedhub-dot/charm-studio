"""The charm a customer writes in the chat after a form without one goes on its own item; a person called Rakhi is not a
product; and an answer like "sab theek hai" is not a name. Made-up names; no database, nothing sent.

    cd backend
    .venv/Scripts/python.exe tests/test_form_charm.py
"""
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")
os.environ.update({"AUTH_SECRET": secrets.token_urlsafe(48), "WA_NUMBERS": "", "ANTHROPIC_API_KEY": ""})

import catalogue as cat  # noqa: E402
import order_form  # noqa: E402
import order_names  # noqa: E402
from bot.detail_asks import parse_detail_reply  # noqa: E402
from bot.form_charm import fill, open_boxes  # noqa: E402
from bot.product import apply_product, item_answers  # noqa: E402

passed, failed = 0, []


def check(ok, label, extra=""):
    global passed
    if ok:
        passed += 1
        print("  ok ", label)
    else:
        failed.append(label)
        print("  FAILED:", label, extra)


def form(*lines, qty=1):
    return "\n".join(["Order form", f"Quantity: {qty}", "Combo of 2 items", "Order ID: 360000000000000901", *lines])


def put(text, charm, names="", items=()):
    """The charm of every item after the chat's charm is put in, and what isn't clear."""
    got, unclear = fill(text, [(names, charm, list(items))])
    each = [i["charm"] for i in order_form.parse_items(got)] or [i["charms"] for i in order_form.parse_sets(got)]
    return each, unclear


COVERS = form("Passport cover - Name: Asha", "Passport cover - Name: Ravi")
SET = form("Wallet - Name: Asha", "Pen - Name: Asha R", "Metal keychain - Front side: Asha")
TWO = form("Wallet - Name: Asha", "Passport cover - Name: Ravi")

print("The chat's charm goes into the form")
check(put(SET, "9 (Doctor)") == (["9", "", ""], ""), "one charm: on the wallet, never on the pen or metal keychain", put(SET, "9 (Doctor)"))
check(put(TWO, "22") == (["22", "22"], ""), "one charm for two items that take one: on both", put(TWO, "22"))
check(put(COVERS, "9 (Doctor), 12 (Love)") == (["9", "12"], ""), "'9 and 12' for two covers: one each", put(COVERS, "9 (Doctor), 12 (Love)"))
check(put(COVERS, "9 (Doctor) | 12 (Love)") == (["9", "12"], ""), "the same, read as a list")
check(put(TWO, "Passport cover: 46 (Red heart) | Wallet: 5 (Infinite love)") == (["5", "46"], ""), "each item named: on its own item")
check(put(COVERS, "Ravi: 12 (Love) | Asha: 13 (Love)") == (["13", "12"], ""), "each person named: on their own cover")
FOUR = form(*(f"Passport cover - Name: {n}" for n in ("Ravi", "Meena", "Dev", "Nilam")))
got = put(FOUR, "11 (Camera) | 14 (Pirates) | 9 (Doctor) | 44 (Bow)", "Dev | Nilam | Ravi | Mina")
check(got == (["9", "44", "11", "14"], ""), "'11 Dev, 14 Nilam, 9 Ravi, 44 Mina': by name, also spelt a little differently", got)
got = put(FOUR, "11 (Camera) | 14 (Pirates)", "Dev | Someone Else")
check(got == (["", "", "11", ""], "14 (Pirates)"), "a name that is none of them: never on another cover, the team is told", got)
check(put(FOUR, "5, 9, 12, 13") == (["5", "9", "12", "13"], ""), "four numbers for four covers: in order")
got = put(form("Passport cover - Name: -", "Passport cover - Name: Ravi"), "12 (Love), 13 (Love)")
check(got == (["", "12, 13"], ""), "two charms, one cover without a name: both on the named cover (it takes two)", got)
THREE = form("Wallet - Name: Asha", "Wallet - Name: Ravi", "Wallet - Name: Dev")
check(put(THREE, "5, 9") == (["", "", ""], "5, 9"), "two charms for three wallets: not guessed, the team is told", put(THREE, "5, 9"))
check(put(form("Wallet - Name: Asha, Charm: 7", "Passport cover - Name: Ravi"), "22")[0] == ["7", ""], "a charm in the form: the form counts")
check(put(SET, "-") == (["", "", ""], ""), "'no charm' stays no charm")
check(put(SET, "logo: sent as image") == (["", "", "logo: sent as image"], ""), "a logo goes on the metal keychain", put(SET, "logo: sent as image"))
check(put(form("Pen - Name: Asha", "Diary - Name: Asha, Colour: Blue"), "9 (Doctor)") == (["", "9"], ""), "a diary with a pen: on the diary")
got = fill(form("Passport cover - Name: Asha 9", "Passport cover - Name: Ravi 12"), [("", "9 (Doctor), 12 (Love)", [])])[0]
check([(i["name"], i["charm"]) for i in order_form.parse_items(got)] == [("Asha", "9"), ("Ravi", "12")], "the charm written behind each name is not engraved", got)
got = fill(form("Passport cover - Name: Asha 18", "Passport cover - Name: Ravi 12"), [("", "9 (Doctor), 12 (Love)", [])])[0]
check("Asha 18" in got and "Ravi 12" in got, "another number behind a name stays", got)
SETS = "Order form\nQuantity: 2\nOrder ID: 1\nWallet - Name: Asha, Charm: same as Set 1\nSet 2: Wallet - Name: Ravi, Charm: same as Set 1".replace(", Charm: same as Set 1\nSet", "\nSet")
check(put(SETS, "5, 9") == ([["5", "9"]], ""), "two sets, two charms: one each", put(SETS, "5, 9"))
check(put(SETS, "5") == ([["5", "5"]], ""), "two sets, one charm: on both", put(SETS, "5"))
check(put(TWO, "9 (Doctor)", "Asha", ["wallet"]) == (["9", ""], ""), "a charm that is saved on the wallet stays the wallet's")
check(put(TWO, "9 (Doctor)", "Asha", ["diary"]) == (["", ""], ""), "an item the new form doesn't have: its charm goes with it")
check(open_boxes(COVERS) and not open_boxes("Order form\nQuantity: 1\nWallet - Name: Asha") and not open_boxes("22"), "only a form for several items")

print("A person called Rakhi")
for text in ("Rakhi Rao - 12", "OD430000000000000001\n\nRakhi Rao - 12 (Love)", "blue wala hi rakhiyega", "name Rakhi", "print kara do", "kal tak kara denge"):
    check(cat.items_in(cat.own_words(text)) == [], f"{text!r}: no product", cat.items_in(cat.own_words(text)))
for text, item in (("rakhi pe Asha likhna", "rakhi"), ("I ordered rakhi for my bhai", "rakhi"), ("customised rakhi", "rakhi"), ("rakhi bracelet", "rakhi"),
                   ("silver kara", "kada"), ("kara pe Asha", "kada"), ("wallet for Rakhi", "wallet")):
    check(cat.items_in(cat.own_words(text)) == [item], f"{text!r}: {item}", cat.items_in(cat.own_words(text)))
check(cat.items_in("Name Customised Rudraksh Rakhi for Bhai") == ["rakhi"], "a rakhi in the shop's titles is still a rakhi")
fields = {}
apply_product(fields, cat.own_words("Order form\nQuantity: 1\nOrder ID: 1\nDiary - Name: Rakhi Rao, Charm: 12"), from_words=True)
check(not fields.get("_items") and not fields.get("_no_charm"), "a diary for Rakhi: one item, with its charm", fields)
fields = {}
apply_product(fields, cat.own_words("Order form\nCombo of 2 items\nWallet - Name: Asha\nLadies wallet - Name: Rakhi"), from_words=True)
check(set((fields.get("_items") or "").split(",")) == {"wallet", "purse"}, "a combo in the form is still a combo", fields)
check(item_answers("Rakhi Rao - 12") == [] and item_answers("Wallet - Rakhi") == [("wallet", "name", "Rakhi")], "'Wallet - Rakhi' is a name", item_answers("Wallet - Rakhi"))
check(order_names.item_names(["Raj - Rakhi"]) == [] and order_names.item_names(["Asha (on rakhi)"]) == [(["rakhi"], "Asha")], "'Raj - Rakhi' are two people")

print("What is said about the order is not a name")
E = [{"item": "pen", "label": "ST Pen", "name": "", "charm": "", "need": ["name"]}, {"item": "diary", "label": "Diary", "name": "Asha", "charm": "5", "need": []}]
for text in ("Nothing is missing", "ek diary aur ek pen hai", "kuch missing nahi hai\nsab theek hai", "sab theek hai", "wahi hai sab", "haan\nsahi hai", "name nahi likha kya",
             "aisi banani hai", "photo bhej diya", "kab tak", "nahi", "sir", "please check"):
    check(parse_detail_reply(text, E) == {}, f"{text!r}", parse_detail_reply(text, E))
for text, name in (("Asha Rao", "Asha Rao"), ("Name: Tu hi hai", "Tu hi hai"), ("Missing you", "Missing you"), ("Sahil", "Sahil"), ("Rakhi", "Rakhi"),
                   ("My only one", "My only one"), ("Pen - Nahin Khan", "Nahin Khan"), ("Asha\nsab theek hai", "Asha")):
    check(parse_detail_reply(text, E) == {0: {"name": name}}, f"{text!r} is the name", parse_detail_reply(text, E))
M = [{"item": "pen", "label": f"ST Pen ({k})", "name": "", "charm": "", "need": ["name"], "set": k} for k in (1, 2)]
check(parse_detail_reply("Asha\nRavi\nsab theek hai", M) == {0: {"name": "Asha"}, 1: {"name": "Ravi"}}, "two names and a remark: the two names",
      parse_detail_reply("Asha\nRavi\nsab theek hai", M))

print(f"\n{passed} checks passed" if not failed else f"\n{len(failed)} FAILED: " + "; ".join(failed))
sys.exit(bool(failed))
