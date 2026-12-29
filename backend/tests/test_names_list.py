"""An order of several pieces: every name the customer gives is kept, whatever the list looks like, and each on its own
piece. No database, no AI. Made-up names only.

    cd backend
    .venv/Scripts/python.exe tests/test_names_list.py
"""
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
os.environ.update({"DATABASE_URL": "postgresql://nobody@localhost/none", "AUTH_SECRET": "x" * 48, "ANTHROPIC_API_KEY": ""})

from whole_app import server  # noqa: E402

engraving, passed = server.engraving, 0
NAMES = ["Asha", "Ravi", "Meena", "Kabir", "Zoya", "Tarun", "Neha", "Veer", "Tina", "Omkar"]
KEY = "[set: keychain] House Keychain"
SET = "[set: diary, pen] Diary Pen Set"
FRONT = "Sunrise Residency"


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def row(names, charm="", notes="", quantity="", rid="r1", **more):
    return {"id": rid, "order_id": "360000000000000901", "product_name": names, "charm": charm, "colour": "", "quantity": quantity,
            "notes": notes, "caption": "", **more}


def two(back, front=FRONT):
    return f"Front: {front}, Back: {back}"


def asked(names, qty=10, title=KEY, **more):
    return server.label_missing([row(" | ".join(names), **more)], title, qty, None)


def names_of(said, entries):
    """{line number: name} of what the reply gives."""
    return {k + 1: v["name"] for k, v in server.parse_detail_reply(said, entries).items() if "name" in v}


print("Long lists are kept whole")
long = " | ".join(two(f"{n} Kumar Sharma {k}", "The Sunrise Residency Apartments") for k in range(5) for n in NAMES)
order = server.build_order({"order_id": "360000000000000901", "product_name": long})
check(order["product_name"] == long and len(long) > 3000, "50 pieces with front and back, on a new order", len(long))
check(server.whole(long, 6000) == long and server.whole("Asha | Ravi | Meena", 14) == "Asha | Ravi", "a limit never cuts inside a name")
check(server.whole("x" * 50, 20) == "x" * 20, "one endless word is still cut")

print("What the label counts")
for title, qty, names, pieces, blank in (
        (KEY, 10, NAMES[:6], 10, 4), (KEY, 10, NAMES, 10, 0), (KEY, 10, NAMES[:5], 10, 0), (KEY, 3, NAMES[:1], 3, 0),
        ("[set: 5 keychain] Pack of 5", 2, NAMES[:6], 10, 4), (KEY, 30, NAMES + NAMES[:9], 30, 11)):
    got = engraving.label_pieces([row(" | ".join(names))], title, qty)
    check((sum(n for *_, n in got), sum(n for _, _, x, n in got if not x)) == (pieces, blank),
          f"{len(names)} names on {pieces} pieces: {blank} without a name", got)
for saved in ("", "1", "6", "10"):
    got = engraving.label_pieces([row(" | ".join(NAMES[:6]), quantity=saved)], KEY, 10)
    check(sum(n for _, _, x, n in got if not x) == 4, f"the label's quantity counts, not the saved one ({saved or 'none'})", got)
got = engraving.label_pieces([row("Asha | - | Meena")], KEY, 3)
check([str(x) for _, _, x, _ in got] == ["Asha", "", "Meena"], "a name not given yet keeps its place", got)
box = server.product_stamp([row(" | ".join(NAMES[:6]))], KEY, 10, None)[1]
check(server.MISSING_NOTE in box, "the red note is on the label", box)

print("The check message says exactly what is missing")
six = asked([two(n) for n in NAMES[:6]])
text = server.details_ask_text("360000000000000901", six)
check([e["need"] for e in six] == [[]] * 6 + [["name"]] * 4, "10 pieces, 6 names: a line for each of the 10", six)
check("4 names are missing" in text and "7 - your name\n8 - your name\n9 - your name\n10 - your name" in text and "10. " in text, "the four are asked by number", text)
thirty = asked(NAMES + NAMES[:9], 30)
text = server.details_ask_text("360000000000000901", thirty)
check(len(thirty) == 30 and "11 names are missing" in text and "(and so on, up to 30)" in text, "30 pieces are asked for too", text[-300:])
none = asked([], 3)
text = server.details_ask_text("360000000000000901", none)
check(len(none) == 1 and none[0]["pieces"] == 3 and "one name for all 3 pieces, or 3 names" in text, "no name at all: one for all, or one each", text)

print("The customer's list, however it is written")
WANT = {7: "Neha", 8: "Veer", 9: "Tina", 10: "Omkar"}
plain = asked(NAMES[:6])
for said in ("7 - Neha\n8 - Veer\n9 - Tina\n10 - Omkar", "7. Neha\n8. Veer\n9. Tina\n10. Omkar", "7) Neha\n8) Veer\n9) Tina\n10) Omkar",
             "7- Neha 8- Veer 9- Tina 10- Omkar", "7.Neha, 8.Veer, 9.Tina, 10.Omkar", "7 Neha\n8 Veer\n9 Tina\n10 Omkar",
             "7: Neha\n8: Veer\n9: Tina\n10: Omkar", "(7) Neha\n(8) Veer\n(9) Tina\n(10) Omkar", "10 - Omkar\n9 - Tina\n8 - Veer\n7 - Neha",
             "Neha\nVeer\nTina\nOmkar", "Neha, Veer, Tina, Omkar", "Neha, Veer, Tina and Omkar", "Neha | Veer | Tina | Omkar",
             "1. Neha\n2. Veer\n3. Tina\n4. Omkar", "Names:\nNeha\nVeer\nTina\nOmkar\nThank you", "Remaining names\n7 - Neha\n8 - Veer\n9 - Tina\n10 - Omkar\nPlease send fast",
             "\n".join(f"{k}. {n}" for k, n in enumerate(NAMES, 1)), "\n".join(NAMES), "House Keychain - Neha\nHouse Keychain - Veer\nHouse Keychain - Tina\nHouse Keychain - Omkar",
             "7 - Name: Neha\n8 - Name: Veer\n9 - Name: Tina\n10 - Name: Omkar", "7 - Neha\n8 - Veer\n9 - Tina\n10 - Omkar\nKab tak milega?"):
    check(names_of(said, plain) == WANT, repr(said[:60]), server.parse_detail_reply(said, plain))
back = server.details_ask_text("360000000000000901", plain)
check(server.parse_detail_reply(back, plain) == {}, "our own message sent back unchanged saves nothing", server.parse_detail_reply(back, plain))
filled = back
for k, n in WANT.items():
    filled = filled.replace(f"{k}. House Keychain - Name: ?", f"{k}. House Keychain - Name: {n}")
check(names_of(filled, plain) == WANT, "our message sent back filled in", names_of(filled, plain))

print("Only what is certain is saved")
check(names_of("7 - Neha\n9 - Tina", plain) == {7: "Neha", 9: "Tina"}, "two of the four, by number: the others stay open")
check(names_of("3 - Meena Rao", plain) == {3: "Meena Rao"}, "a correction by number")
check(names_of("3 - Meena Rao\n7 - Neha\n8 - Veer\n9 - Tina\n10 - Omkar", plain) == {3: "Meena Rao", **WANT}, "a correction and the missing names")
for said in ("Neha\nVeer", "1. Neha\n2. Veer", "Neha", "12 - Neha", "7 - Neha\n7 - Veer", "1. Neha\n2. Veer\n3. Tina\n4. Omkar\n5. Asha Rao",
             "2 pieces of Neha\n2 pieces of Veer", "jaldi bhejo please", "Same name on all"):
    check(server.parse_detail_reply(said, plain) == {}, f"left to the AI: {said!r}", server.parse_detail_reply(said, plain))

print("Front and back")
BACKS = {k: two(n) for k, n in WANT.items()}
for said in ("7 - Neha\n8 - Veer\n9 - Tina\n10 - Omkar", "And Back side\n7 - Neha\n8 - Veer\n9 - Tina\n10 - Omkar",
             "Back side names:\n" + "\n".join(f"{k} - {n}" for k, n in enumerate(NAMES, 1)), "Front side - Sunrise Residency\nBack side\nNeha\nVeer\nTina\nOmkar",
             "7 - Back: Neha\n8 - Back: Veer\n9 - Back: Tina\n10 - Back: Omkar",
             "\n".join(f"{k} - Front: {FRONT}, Back: {n}" for k, n in WANT.items()), "\n".join(f"{k} - Front: {FRONT}\nBack: {n}" for k, n in WANT.items())):
    check(names_of(said, six) == BACKS, f"the front name stays: {said[:50]!r}", server.parse_detail_reply(said, six))
check(names_of("2 - Ravi Kumar", six) == {2: two("Ravi Kumar")}, "a corrected back name keeps its front")
check(names_of("2 - Front: Moon Villa", six) == {2: two("Ravi", "Moon Villa")}, "a corrected front keeps its back")
check(names_of("Front side\n7 - A1\n8 - A2\n9 - A3\n10 - A4\nBack side\n7 - Neha\n8 - Veer\n9 - Tina\n10 - Omkar", six) ==
      {k: two(n, f"A{k - 6}") for k, n in WANT.items()}, "a list of fronts, then a list of backs")
one = [{"item": "keychain", "label": "House Keychain", "name": two("Asha", "Home"), "charm": "", "need": []},
       {"item": "pen", "label": "ST Pen", "name": "", "charm": "", "need": ["name"]}]
check(server.parse_detail_reply("House Keychain - Home", one) == {}, "one side sent back is no change", server.parse_detail_reply("House Keychain - Home", one))

print("No name yet for any piece")
check(names_of("Asha", none) == {1: "Asha"}, "one name is for all three")
for said in ("Asha\nRavi\nMeena", "1. Asha\n2. Ravi\n3. Meena", "Asha, Ravi, Meena", "1 - Asha 2 - Ravi 3 - Meena"):
    check(names_of(said, none) == {1: "Asha | Ravi | Meena"}, f"three names: one each: {said!r}", names_of(said, none))
check(server.parse_detail_reply("Asha\nRavi", none) == {}, "two names for three pieces: not guessed")
wallets = asked([], 3, "[set: wallet] Leather Wallet")
got = server.parse_detail_reply("Asha, charm 5\nRavi, charm 9\nMeena, charm 11", wallets)[0]
check(got["name"] == "Asha | Ravi | Meena" and [x.split(" ")[0] for x in got["charm"].split(" | ")] == ["5", "9", "11"], "each with its own charm", got)

print("Several sets of a combo")
three = server.label_missing([row("Asha | Ravi | Meena", notes="Item: Pen", rid="p"), row("Asha | Ravi | Meena", "9", "Item: Diary", rid="d")], SET, 5, None)
need = {k + 1: e["label"] for k, e in enumerate(three) if e["need"]}
check(sorted(need.values()) == ["Diary (Set 4)", "Diary (Set 5)", "ST Pen (Set 4)", "ST Pen (Set 5)"], "5 sets, 3 names: sets 4 and 5 are asked for", need)
by_label = lambda said: {three[k - 1]["label"]: n for k, n in names_of(said, three).items()}  # noqa: E731
want = {"ST Pen (Set 4)": "Neha", "Diary (Set 4)": "Neha", "ST Pen (Set 5)": "Veer", "Diary (Set 5)": "Veer"}
for said in ("Neha\nVeer", "Set 4 - Neha\nSet 5 - Veer", "1. Neha\n2. Veer", "Neha, Veer",
             "Diary - Neha\nPen - Neha\nDiary - Veer\nPen - Veer"):
    check(by_label(said) == want, f"one name for each missing set: {said!r}", by_label(said))
first_two = dict(list(need.items())[:2])
check(by_label("\n".join(f"{n} - {x}" for n, x in zip(first_two, ("Neha", "Veer")))) == dict(zip(first_two.values(), ("Neha", "Veer"))),
      "a number is the number in our list: the other two items are asked for again", first_two)
check(server.per_item("Diary: Asha | Pen: Asha | Diary: Ravi | Pen: Ravi", ["diary", "pen"], True) == {"diary": "Asha | Ravi", "pen": "Asha | Ravi"},
      "names written set by set are all kept")
check(server.per_item("Keychain: Front: Asha | Back: Ravi | Pen: Tina", ["keychain", "pen"], True) == {"keychain": "Front: Asha, Back: Ravi", "pen": "Tina"},
      "two sides on two parts are one keychain's")

print("Each answer goes to its own place")
add = server.add_piece
check(add("Asha | Ravi", "", "", "Omkar", "", 9, 10) == ("Asha | Ravi | - | - | - | - | - | - | - | Omkar", ""), "the tenth name stays the tenth")
check(add("Asha | Ravi | - | Omkar", "", "", "Meena", "", 2, 4) == ("Asha | Ravi | Meena | Omkar", ""), "the place left open is filled")
check(add("Asha | Asha", "", "Asha", "Ravi", "", 1, 0) == ("Asha | Ravi", ""), "the second of two equal names")
check(add("Asha | Ravi", "4 | 5", "", "Meena", "9", 2, 3) == ("Asha | Ravi | Meena", "4 | 5 | 9"), "with its own charm")
check(server.add_labelled("Diary: Asha | Pen: Ravi", "diary", "Asha Rao") == "Diary: Asha Rao | Pen: Ravi", "a name written with its item is changed in its place")
check(server.add_labelled("Diary: Asha | Pen: Ravi", "pen", "Tina", 1) == "Diary: Asha | Pen: Ravi | Pen: Tina", "and a second one is added")

print("A long reply goes out in several messages")
parts = server.text_parts("\n".join(f"{k}. {two(n)}" for k, n in enumerate(NAMES * 15, 1)))
check(len(parts) > 1 and all(len(p) <= 4000 for p in parts) and sum(p.count("Front:") for p in parts) == 150, "cut after a line, nothing left out", [len(p) for p in parts])
check(all(re.match(r"\d+\. ", p) for p in parts) and server.text_parts("Thanks") == ["Thanks"], "each message starts with a whole line")

print("A very long note on the label")
long_note = "Item: Wallet; " + "please print in gold and pack each one alone " * 20 + "; Check charm: 88"
shown = server.label_note(long_note)
check(len(shown) < 520 and "READ THE FULL NOTE ON THE ORDERS PAGE" in shown and shown.endswith("Check charm: 88"), "shortened with a pointer, and what staff must check stays", shown)
check(server.label_note("gift wrap; Check charm: 88") == "gift wrap; Check charm: 88" and server.label_note(None) == "", "a normal note is printed as it is")
print(f"\nALL {passed} CHECKS PASSED")
