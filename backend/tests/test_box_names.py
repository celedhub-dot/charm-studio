"""Different names in one box of pencils (owner, 31 Dec 2026): 10 pencils and 1 name in a box, each extra name Rs 20 with its number
of pencils. In the order form, on the label, in the .txt file and in the answers to a missing name.
Run from backend/: python tests/test_box_names.py. Made-up data; no database, no messages."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DATABASE_URL", "postgresql://none")
os.environ.setdefault("AUTH_SECRET", "x" * 40)
import box_names as B  # noqa: E402
import engraving  # noqa: E402
import label_fit  # noqa: E402
import order_form as F  # noqa: E402
import products  # noqa: E402
from bot import detail_asks  # noqa: E402
from bot.keep_names import for_ai, join_names  # noqa: E402
from core import BOT_RULE, PRODUCT_EXTRA, apply_bot_rule  # noqa: E402
from whole_app import server  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    assert cond, f"FAILED: {label} {extra}"
    passed += 1
    print("  ok ", label)


products.register_custom_item("pencil y1", True, 0, "direct")
PRODUCT_EXTRA[:] = [("Pencil Y1", "pencil y1")]
PENCIL = {"title": "Pencil", "items": "Pencil Y1", "names": 1, "charms": 0, "extras": "paid"}
apply_bot_rule({**BOT_RULE, "categories": [*BOT_RULE["categories"], PENCIL]})
RULE = server.bot_rule
category = next(c for c in BOT_RULE["categories"] if c["title"] == "Pencil")
wallet = next(c for c in BOT_RULE["categories"] if c["title"] == "Wallet")

print("The setting")
check(category["pieces"] == 10 and wallet["pieces"] == 0 and B.PIECES == {"pencil y1": 10}, "a pencil box holds 10; a wallet isn't a box", (category, B.PIECES))
check(RULE.clean({**BOT_RULE, "categories": [{**PENCIL, "pieces": 12}]})["categories"][0]["pieces"] == 12, "the team can change the number")
check(RULE.clean({**BOT_RULE, "categories": [{**PENCIL, "charms": 1}]})["categories"][0]["pieces"] == 0, "an item with a charm is never a box")
check("1 name" in F.item_view(category)["note"] and "Rs 20" in F.item_view(category)["note"], "the form says it", F.item_view(category)["note"])

print("How a number is written")
for said, saved in (("Asha - 5 pencils", "Asha (5 pencils)"), ("5 pencil Asha", "Asha (5 pencils)"), ("Asha x 4 pcs", "Asha (4 pencils)"),
                    ("Asha (1 pencils)", "Asha (1 pencil)"), ("Virat 18", "Virat 18"), ("Asha", "Asha"), ("Ravi (4 pencils, paid)", "Ravi (4 pencils, paid)")):
    check(B.tidy(said) == saved, said, B.tidy(said))
check(B.tidy_all("Asha 5 pencils, Ravi 5 pencils") == "Asha (5 pencils) | Ravi (5 pencils)", "two in one line")
check(B.tidy_all("Asha 5 pcs, Ravi") == "Asha 5 pcs, Ravi" and B.tidy_all("Front: Asha, Back: Ravi") == "Front: Asha, Back: Ravi", "other products' names stay")

print("The names of each box")
for names, n, want in (
        (["Asha"], 1, [["Asha"]]), (["Asha"], 3, [["Asha"]] * 3), (["Asha", "Ravi"], 2, [["Asha"], ["Ravi"]]),
        (["Asha", "Ravi", "Dev"], 1, [["Asha", "Ravi", "Dev"]]), (["Asha", "Ravi"], 3, [["Asha"], ["Ravi"], []]),
        (["Asha (5 pencils)", "Ravi (5 pencils)", "Dev"], 2, [["Asha (5 pencils)", "Ravi (5 pencils)"], ["Dev"]]),
        (["Asha", "Ravi (4 pencils)"], 2, [["Asha", "Ravi (4 pencils)"], ["Asha"]]),
        (["Asha (20 pencils)"], 2, [["Asha (10 pencils)"]] * 2)):
    check(B.boxes(names, n, 10) == want, f"{names} in {n}", B.boxes(names, n, 10))
for names, want, fits in ((["Asha", "Ravi (4 pencils)", "Dev (3 pencils)"], [3, 4, 3], True), (["Asha", "Ravi", "Dev"], [4, 3, 3], True),
                          (["Asha (5 pencils)", "Ravi (4 pencils)"], [6, 4], False), (["Asha", "Ravi (10 pencils)"], [1, 10], False)):
    got = B.shares(names, 10)
    check(([k for _, k in got[0]], got[1]) == (want, fits), f"pencils of {names}", got)
A, R4, D3 = "Asha (3 pencils)", "Ravi (4 pencils)", "Dev (3 pencils)"
check(B.dropped([A, R4, D3], [R4, D3], 10) == ["Asha"] and B.shares(B.dropped([A, R4, D3], [D3], 10), 10) == ([("Asha", 6), ("Ravi", 4)], True),
      "not paid: the first name goes on those pencils")

print("What is still to pay")
check(B.settle([A, R4, D3], 1, 10, [], False) == ([A, R4, D3], [R4, D3], True), "two extra names")
check(B.settle([A, "Kabir (4 pencils)", D3], 1, 10, [A, R4, D3], True)[1:] == ([], True), "a paid name changed for another one: nothing more to pay")
kept, owed, _ = B.settle(["Asha", "Ravi (2 pencils)", "Dev (3 pencils)", "Neha (1 pencil)"], 1, 10, [A, R4, D3], True)
check(owed == ["Neha (1 pencil)"] and kept[1:3] == ["Ravi (2 pencils, paid)", "Dev (3 pencils, paid)"], "one more name: only that one", (kept, owed))
check(B.settle(["Asha"], 1, 10, [A, R4], False) == (["Asha"], [], True), "back to one name")

print("The order form")
CATS = BOT_RULE["categories"]
flow = F.flow_json(CATS, "x")
for screen in flow["screens"]:
    kids = screen["layout"]["children"]
    check(len(kids) <= 50, f"{screen['id']}: at most 50 parts", len(kids))
    for part in kids:
        label, first = part.get("label", ""), str(part.get("init-value", ""))
        if part["type"] == "Dropdown" and first:  # what is chosen at first is one of its choices
            check(F.prefill("1", "")[first[len("${data."):-1]] in [x["id"] for x in part["data-source"]], f"{screen['id']}: {label}")
        if isinstance(label, str) and not label.startswith("${"):
            check(len(label) <= 30 and (part["type"] not in ("TextInput", "Dropdown") or len(label) <= 20), f"{screen['id']}: {label}") if len(label) > 20 else None


def answer(**kw):
    own = {"order_id", "mode", "qty"}
    data = {"order_id": "360000000000000001", "mode": "single", "qty": "1", "item": "Pencil", **kw}
    return F.reply_text(json.dumps({k if k in own else f"a_{k}": v for k, v in data.items()}), CATS)


said = answer(name="Asha", many="3", box_two="Ravi", box_two_n="4", box_three="Dev", box_three_n="3")
item = F.parse_items(said)[0]
check("Name: Asha (3 pencils)" in said and "Extra name: Ravi (4 pencils), Dev (3 pencils)" in said, "three names with their pencils", said)
check((item["name"], item["xname"]) == (A, f"{R4} | {D3}"), "read back", item)
check("Name: Asha" in answer(name="Asha", many="1", box_two="Ravi", box_two_n="4") and "Ravi" not in answer(name="Asha", many="1", box_two="Ravi", box_two_n="4"),
      "1 name chosen: a name typed before isn't sent")
view = F.prefill("360000000000000001", f"{A} | {R4} | {D3}")
check((view["a_name"], view["a_many"], view["a_box_two"], view["a_box_two_n"], view["a_box_three"]) == ("Asha", "3", "Ravi", "4", "Dev"), "opened again: filled in", view)
check("Name: Asha (5 pencils)" in answer(name="Asha", many="2", box_two="Ravi", box_two_n="0"), "Share equally")
check(F.prefill("1", "Asha")["a_many"] == "1" and set(F.prefill("1", "Asha")) == set(F.ALL_KEYS), "one name: 1 name")

print("The label and the .txt file")
TITLE = "Customized Name Pencils 10 pcs in 1 pack"


def row(names, **kw):
    return {"id": "1", "order_id": "360000000000000001", "product_name": names, "charm": "", "notes": "", "quantity": "", "colour": "", "extra_names": "", **kw}


def made(o, qty=1):
    return [str(x) for x in server.product_stamp([o], TITLE, qty, None)[1]], engraving.txt_blocks_for_page([o], TITLE, qty, o["order_id"], None)


check(label_fit.label_takes(TITLE, 1) == 1 and label_fit.label_takes(TITLE, 2) == 2, "10 pcs in 1 pack is one box")
lines, txt = made(row("Asha"))
check(any("Name - Asha (all 10 pencils)" in x for x in lines) and engraving.build_txt(txt).split() == ["PENCIL", "Y1", "(10)"] + ["Asha"] * 10, "one name", (lines, txt))
three = f"{A} | {R4} | {D3}"
lines, txt = made(row(three, extra_names=f"{R4} | {D3}"))
check([x for x in lines if " - " in x and "pencils" in x] == ["Asha - 3 pencils", "Ravi - 4 pencils (extra)", "Dev - 3 pencils (extra)"]
      and any("ONLY AFTER PAYMENT" in x for x in lines), "three names, not paid yet", lines)
check(txt == [("pencil y1", ["Asha"] * 3 + ["Ravi (extra)"] * 4 + ["Dev (extra)"] * 3 + [""])], "the .txt until the payment is confirmed", txt)
lines, txt = made(row(three, extra_paid=True))
check("Ravi - 4 pencils (paid for extra)" in lines and not any("ONLY AFTER PAYMENT" in x for x in lines), "after the payment", lines)
check(txt == [("pencil y1", ["Asha"] * 3 + ["Ravi"] * 4 + ["Dev"] * 3 + [""])], "the .txt after the payment", txt)
lines, txt = made(row("Asha (3 pencils) | Ravi (4 pencils, paid) | Dev (3 pencils)", extra_names=D3))
check("Ravi - 4 pencils (paid for extra)" in lines and "Dev - 3 pencils (extra)" in lines and "Ravi" in txt[0][1] and "Dev (extra)" in txt[0][1], "one paid, one not", lines)
lines, txt = made(row("Asha (5 pencils) | Ravi (5 pencils) | Meena", extra_paid=True), 2)
check(engraving.build_txt(txt).startswith("PENCIL Y1 (20)") and "\r\n\r\nMeena" in engraving.build_txt(txt), "two boxes: an empty line between them", txt)
check(any("Check pencils" in x for x in made(row("Asha (5 pencils) | Ravi (4 pencils)"))[0]), "numbers that don't make 10: the team is told")
entries = engraving.entries_for_page(1, [row(three, extra_names=f"{R4} | {D3}")], TITLE, 1, "")
check(entries[0][1].startswith("Asha - 3 pencils / Ravi - 4 pencils (extra) / Dev - 3 pencils (extra)"), "the list page: one line a box", entries)
check(engraving.how_many("pencil y1", [entries[0][1]]) == 10, "and 10 pencils counted", entries)

print("Other products: as before")
W = "Customised Leather Wallet with Name and Charm"
o = row("Asha | Ravi", charm="12")
check(server.product_stamp([o], W, 1, None)[1] and "pencil" not in str(server.product_stamp([o], W, 1, None)).lower(), "a wallet's label")
check(engraving.txt_blocks_for_page([o], W, 2, "1", None) == [("leather", ["Asha"]), ("leather", ["Ravi"])], "a wallet's .txt", engraving.txt_blocks_for_page([o], W, 2, "1", None))

print("The chat")
check(join_names("Asha", R4, "4 pencil me Ravi likhna", 1) == f"Asha | {R4}", "a name for 4 of them goes next to the first", join_names("Asha", R4, "4 pencil me Ravi likhna", 1))
check(join_names(f"{A} | {R4} | {D3}", "Kabir", "Ravi ki jagah Kabir", 0) == f"{A} | Kabir (4 pencils) | {D3}", "another name on the same pencils",
      join_names(f"{A} | {R4} | {D3}", "Kabir", "Ravi ki jagah Kabir", 0))
check("number of pencils" in for_ai(f"{A} | {R4} | {D3}", 0), "the AI is told how they are saved")
check(B.told(f"{A} | {R4}", R4) == "\nAsha - 3 pencils\nRavi - 4 pencils (extra)" and B.told("Asha | Ravi", "") == "Asha | Ravi", "what the customer reads", B.told(f"{A} | {R4}", R4))

print("The answer to a missing name")
entry = {"item": "pencil y1", "label": "Pencil Y1", "name": "", "charm": "", "need": ["name"], "row": "1", "mode": "row"}
check(detail_asks.parse_detail_reply("Asha", [dict(entry)]) == {0: {"name": "Asha"}}, "one name", detail_asks.parse_detail_reply("Asha", [dict(entry)]))
for text in ("Asha 5 pencils, Ravi 5 pencils", "Asha - 5 pencils\nRavi - 5 pencils"):
    got = detail_asks.parse_detail_reply(text, [dict(entry)])
    check(got == {0: {"name": "Asha (5 pencils) | Ravi (5 pencils)"}}, repr(text), got)
check(detail_asks.add_piece(three, "", "Ravi", "Kabir", "", 0, 0)[0] == f"{A} | Kabir (4 pencils) | {D3}", "a changed name keeps its pencils")
print(f"\nALL {passed} CHECKS PASSED")
