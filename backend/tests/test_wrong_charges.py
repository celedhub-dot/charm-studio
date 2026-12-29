"""What costs extra and what doesn't (owner, 29 Dec 2026: customers were told wrong charges). No database and no AI.
Made-up names; the wording is how customers write.

    cd backend
    .venv/Scripts/python.exe tests/test_wrong_charges.py
"""
import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("DATABASE_URL", "postgresql://nobody:nothing@localhost:1/none")

import labels  # noqa: E402
import order_form as F  # noqa: E402
from bot.ask_ai import BOT_TURN_SYSTEM  # noqa: E402
from bot.extra_pens import extra_pens_said, pens_kept, pens_split, refused_pens, settle_pens, with_pen_names  # noqa: E402
from bot.which_order import edit_asked  # noqa: E402
from pieces import merge_extra_pens  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1


print("An extra pen (Rs 40): only when the customer asks for one")
for said in ("wallet aur pen", "wallet aur pen dono pe Asha", "diary aur pen pe naam Ravi", "keychain and another pen name Dev", "Wallet pe Asha aur pen pe Ravi",
             "pen aur wallet dono black", "Diary aur pen pr naam Asha hi hona chahiye", "charm 31 aur pen pe naam", "wallet 1 aur pen 1", "ek wallet aur pen ka combo",
             "maine do wallet aur pen order kiya hai", "2 wallet aur pens", "On one pen Asha and another pen Ravi", "one pen name Asha, another pen name Ravi",
             "ek pen pe Asha, ek aur pen pe Ravi", "Bich me 9 vala diary per lagana hai dono aur pen per name", "pen extra dark colour", "aur pen pe kya likhu",
             "I don't want extra pen", "extra pen nahi chahiye", "Ji nhi extra pen nhi chahiye", "no extra pen", "please do not add any extra pen", "I did not ask for an extra pen",
             "is there an extra pen in the box?", "extra pen kitne ka hai?", "extra pen ka price kya hai", "how much for one more pen?", "extra pen milega kya?", "Extra pen add karna mtlb???",
             "why extra pen?", "But I have a pen in my order already", "Diary with pen", "name Asha, charm 5", "2 no name = Ravi", "pen name Asha"):
    check(extra_pens_said(said) == "", said, extra_pens_said(said))
for said, n in (("please add 2 more pens", 2), ("ek aur pen chahiye", 1), ("one extra pen with name Ravi", 1), ("1 extra pen for Ravi", 1), ("add another pen", 1), ("I want one more pen", 1),
                ("I want an extra pen", 1), ("2 extra pens add kar do", 2), ("do aur pen chahiye", 2), ("extra pen add karna hai", 1), ("mujhe ek aur pen bhi chahiye", 1),
                ("need additional pen", 1), ("pen extra chahiye", 1), ("ek pen aur chahiye", 1), ("2 pens extra", 2), ("aur pen bhi chahiye", 1), ("add 2 more pens, how much?", 2),
                ("Diary pe Asha likhna.\nek aur pen chahiye", 1), ("don't forget 1 extra pen", 1)):
    check(extra_pens_said(said) == " | ".join(["-"] * n), said, extra_pens_said(said))
check(refused_pens("Ji nhi extra pen nhi chahiye") and refused_pens("cancel the extra pen") and not refused_pens("extra pen mat bhulna")
      and not refused_pens("don't forget the extra pen") and not refused_pens("1 extra pen chahiye"), "'no extra pen'")

print("What the AI read is checked against the customer's words")
OUT = lambda body: [{"direction": "in", "body": "Hi"}, {"direction": "out", "body": body}]  # noqa: E731
for saved, read, said, history, pens, others in (
        ("", "-", "Diary aur pen pe naam Asha", [], None, []),
        ("", "Asha", "Diary with pen\nAsha", [], None, ["Asha"]),
        ("", "Ravi", "2 no name = Ravi", [], None, ["Ravi"]),
        ("", "Ravi", "Dusre pen par Ravi", [], None, ["Ravi"]),
        ("", "Dev", "Dev", OUT("Your diary with pen also has a pen. What name should we print on the pen?"), None, ["Dev"]),
        ("", "Dev | Anu", "Dev\nAnu", OUT("Do you want to add 2 more pens? Extra pens are Rs 40 each."), "Dev | Anu", []),
        ("", "-", "Yes", OUT("If you'd like to add a pen, it costs Rs 40 per pen."), "-", []),
        ("", "-", "Add one pen", [], "-", []),
        ("", "-", "I want a pen with my order", [], "-", []),
        ("", "Ravi | Dev", "add pens for Ravi and Dev", [], "Ravi | Dev", []),
        ("", "Ravi", "1 extra pen for Ravi", [], "Ravi", []),
        ("-", "Ravi", "Ravi", [], "Ravi", []),
        ("- | -", "Asha", "Asha", [], "Asha | -", []),
        ("Asha | -", "Asha", "Asha", [], "Asha | Asha", []),
        ("Dev | Anu", "- | -", "Add 2 pens", [], "Dev | Anu", []),
        ("Dev | Anu", "Dev | Anu", "2 extra pens Dev and Anu", [], "Dev | Anu", []),
        ("Dev", "Dev | Anu", "one more pen for Anu", [], "Dev | Anu", []),
        ("Dev", "-", "add 1 more pen", [{"direction": "in", "body": "Add 1 more pen please"}], "Dev", []),
        ("Dev", "Ravi", "I have a pen in my order already, Ravi", [], None, ["Ravi"]),
        ("Dev", "-", "But I have a pen in my order right?", [], None, []),
        ("Dev", "Dev | -", "No, extra pen nahi chahiye", [], "", []),
        ("", "-", "extra pen nahi chahiye", [], None, []),
        ("", "", "add 2 more pens", [], "- | -", []),
        ("", "", "Asha, charm 5", [], None, [])):
    got = settle_pens(saved, read, said, history)
    check(got == (pens, others), f"{saved!r} + {read!r} from {said!r}", got)
for a, b, now in (("- | -", "Asha | Ravi", "Asha | Ravi"), ("Asha", "Ravi", "Asha | Ravi"), ("", "- | -", "- | -"), ("Ravi", "Ravi", "Ravi"), ("Ravi | Dev", "- | -", "Ravi | Dev"),
                  ("Ravi | -", "- | -", "Ravi | -"), ("Ravi", "ravi", "Ravi"), ("Ravi", "Ravi | -", "Ravi | -")):
    check(merge_extra_pens(a, b) == now, f"{a!r} and {b!r}", merge_extra_pens(a, b))
check(with_pen_names("Asha", "", ["Ravi"], False) == "Asha | Ravi" and with_pen_names("Asha", "", ["asha"], False) == ""
      and with_pen_names("Diary: Asha | Pen: -", "", ["Ravi"], True) == "Pen: Ravi" and with_pen_names("Asha", "", ["Ravi"], True) == "Pen: Ravi"
      and with_pen_names("", "Diary: Asha", ["Ravi"], True) == "Diary: Asha | Pen: Ravi", "a name for the order's own pen is kept, never over another name")
check(pens_split({"extra_pens": "Ravi", "extra_paid": True}) == (["Ravi"], []) and pens_split({"extra_pens": "Ravi (paid for extra) | Dev", "extra_paid": False})
      == (["Ravi (paid for extra)"], ["Dev"]), "a paid pen is never charged again")
check(pens_kept({"extra_pens": "Ravi", "extra_paid": True}, True) == "Ravi (paid for extra)" and pens_kept({"extra_pens": "Ravi", "extra_paid": True}, False) == "Ravi"
      and pens_kept({"extra_pens": "Dev", "extra_paid": False}, True) == "Dev" and pens_kept({}, True) == "", "a paid pen beside a new extra charm stays paid")
rows = [{"extra_pens": "Ravi (paid for extra) | Dev", "extra_paid": False}]
check([str(x) for x in labels.extra_pen_lines(rows)[0]] == ["Pen  Name - Ravi (paid for extra)", "Pen  Name - Dev (extra)"] and labels.extra_pen_lines(rows)[1], "the label shows which is paid",
      labels.extra_pen_lines(rows))

print("An extra name or charm (Rs 20): one more than the order has")
for said in ("my address is 12 Rose Street, name Asha", "Name: Asha Address: 12 Rose Street", "additional details: name Asha", "please add my name Asha", "I just placed the order\nPlease add the name is Asha",
             "Name Asha add kar dijiye", "There will be no charm, just add my name", "In pen - Asha (front side)\nAnother side - Ravi\nCharm 31", "Why charge for extra? One diary one name each",
             "But it shows extra 20 for another name?", "I have given only 1 name and 2 charms so why are you taking extra charge", "When will we get the charms, or should I order another time",
             "I don't want extra charm", "Charm 5 also added right?", "I don’t need extra charms", "No need of another charm", "Bina extra name ke hi bhej dijiye",
             "Okay then please proceed without additional charm and name", "What extra name", "For one keychain name will be Asha\nFor another keychain Name will be Ravi",
             "Aur ek m name likhiye ga", "Nam bhi dalna hai", "Please add my name and charm", "name too Asha hi likhna hai", "Change that my love to another name",
             "I want to change the name as well as the symbol", "Don’t add any charm if it's possible"):
    check(edit_asked(said) != "extra", said, edit_asked(said))
for said in ("add one more charm", "31 bhi add krna hai charm", "one more name", "ek aur charm chahiye", "extra name add karna hai", "I want extra charm", "logo bhi add karna hai", "another charm please",
             "Can I add number 9 charm too??", "How to pay extra money or extra charm", "Can u please add 3 charms", "2 Charm add ho skte hai"):
    check(edit_asked(said) == "extra", said, edit_asked(said))
check(edit_asked("add charm 5", "") == "" and edit_asked("add charm 5", "7 (Butterfly)") == "extra" and edit_asked("add charm no 5", "5 (Infinite love)") == ""
      and edit_asked("one more charm", "") == "extra", "the first charm is free, and so is the one on the order")
check(edit_asked("Remove extra name") == "change" and edit_asked("You have to change that my love to another name") == "change" and edit_asked("Instead of charm 1 please add charm 11") == "change", "a change, not an extra")

print("The order form's Extra boxes")
CATS = [{"title": "Wallet", "names": 1, "charms": 1, "extras": "paid"}, {"title": "Passport cover", "names": 1, "charms": 2, "extras": "caption"}]
for boxes, line in (({"name": "Asha", "charm": "5", "xname": "Ravi", "xcharm": "7"}, "Name: Asha, Charm: 5, Extra name: Ravi, Extra charm: 7"),
                    ({"charm": "5", "xname": "Asha"}, "Name: Asha, Charm: 5"), ({"name": "-", "xname": "Asha"}, "Name: Asha"), ({"name": "Asha", "xname": "asha "}, "Name: Asha"),
                    ({"name": "Asha", "xname": "No"}, "Name: Asha"), ({"name": "Asha", "xname": "no need", "xcharm": "none"}, None), ({"name": "Asha", "xcharm": "5"}, "Name: Asha, Charm: 5"),
                    ({"name": "Asha", "charm": "5", "xcharm": "5"}, "Name: Asha, Charm: 5"), ({"name": "❤️", "xname": "⭐"}, "Name: ❤️, Extra name: ⭐")):
    text = F.reply_text(json.dumps({F._key(F.SLOTS[0], k): v for k, v in {"item": "Wallet", **boxes}.items()}), CATS)
    check(line is None or f"Wallet - {line}" in text.splitlines(), str(boxes), text)
form = "Order form\nQuantity: 1\nOrder ID: 360000000000000801\nPassport cover - Name: {}, Charm: 5"
check([F.parse_items(form.format(n))[0]["xname"] for n in ("Asha / Asha", "Asha / Ravi", "Asha", "Asha / Nil")] == ["", "Ravi", "", "Nil"], "the same name again on a passport cover is not one more name")
blank = F.parse_items(form.format("- / Ravi"))[0]
check("Ravi" in blank["name"] + blank["xname"], "a blank first name never loses the second one", blank)

print("At label time")
wallet = {"id": "x", "order_id": "360000000000000801", "product_name": "Asha", "charm": "5, 5", "colour": "", "quantity": "", "notes": "", "caption": "", "extra_names": "",
          "extra_charms": "", "extra_paid": False, "extra_pens": "", "source": "whatsapp"}
extra = lambda **k: [(e["extra_names"], e["extra_charms"]) for e in labels.label_details([{**wallet, **k}], "Customized Name Wallet", 1, None)]  # noqa: E731
check(extra() == [([], [])] and extra(charm="5, 7") == [([], ["7"])] and extra(product_name="Asha | Asha", charm="5") == [([], [])]
      and extra(product_name="Asha | Ravi", charm="5") == [(["Ravi"], [])], "the same name or charm again is not one more", (extra(), extra(charm="5, 7")))

print("The AI's prices are the owner's")
check("Gift wrap costs Rs 40" in BOT_TURN_SYSTEM and "Rs 30" not in BOT_TURN_SYSTEM, "gift wrap is Rs 40")
print(f"All {passed} checks passed.")
