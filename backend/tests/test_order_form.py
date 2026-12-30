"""BOT Rule sheet: the WhatsApp order form (its Flow JSON, its answer read as a message, sent once after the Order ID)
and the item rules (no extra name/charm on pens, leather keychains, bracelets, chains and luggage tags; 3 free names
and charms on a Caption passport cover; MK / Imported / Alpha keychains are leather). Made-up numbers and names.

    cd backend
    .venv/Scripts/python.exe tests/test_order_form.py
"""
import asyncio
import json
import os
import re
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")
os.environ.update({"DB_SCHEMA": "charm_test_order_form", "AUTH_SECRET": secrets.token_urlsafe(48), "WA_NUMBERS": "",
                   "ANTHROPIC_API_KEY": "", "OCR_URL": "", "OCR_KEY": ""})

import catalogue as cat  # noqa: E402
import engraving as E  # noqa: E402
import label_fit  # noqa: E402
import order_names  # noqa: E402
import order_form as F  # noqa: E402
from whole_app import server  # noqa: E402

passed = 0


def check(cond, label, extra=""):
    global passed
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")
    passed += 1
    print(f"  ok  {label}")


def row(**kw):
    return {"order_id": "1", "quantity": "", "notes": "", "charm": "", "caption": "", **kw}


print("The form's Flow JSON")
CATS = server.BOT_RULE["categories"]
flow = F.flow_json(CATS)
screens = {s["id"]: s for s in flow["screens"]}
check(len(screens) == len(flow["screens"]), "screen ids are unique")
check(all(re.fullmatch(r"[A-Z_]+", i) for i in screens), "screen ids are capital letters and _ only")
targets, problems = [], []


def walk(node, screen):
    if isinstance(node, dict):
        act = node.get("on-click-action")
        if act:
            if act["name"] == "navigate":
                targets.append(act["next"]["name"])
            elif act["name"] == "complete" and not screen.get("terminal"):
                problems.append(f"{screen['id']}: complete on a screen that isn't terminal")
            pay = act.get("payload") or {}
            want = set(screens[act["next"]["name"]]["data"]) if act["name"] == "navigate" else {*F.ALL_KEYS, "photos"}
            if set(pay) != want:
                problems.append(f"{screen['id']}: payload keys differ from the next screen's data")
            for v in pay.values():
                if not isinstance(v, str):
                    continue
                m = re.fullmatch(r"\$\{(data|form)\.(\w+)\}", v) if v.startswith("${") else None
                if v.startswith("${") and not m:
                    problems.append(f"{screen['id']}: bad reference {v}")
                if m and m.group(1) == "data" and m.group(2) not in screen["data"]:
                    problems.append(f"{screen['id']}: {v} not in the screen's data")
                if m and m.group(1) == "form" and m.group(2) not in names_on(screen):
                    problems.append(f"{screen['id']}: {v} is no box on the screen")
        if node.get("type") == "TextInput" and len(node["label"]) > 20:
            problems.append(f"{screen['id']}: label too long {node['label']}")
        if node.get("type") == "Footer" and len(node["label"]) > 35:
            problems.append(f"{screen['id']}: footer label too long")
        if node.get("type") == "NavigationList" and len(node["list-items"]) > 20:
            problems.append(f"{screen['id']}: more than 20 list items")
        for v in node.values():
            walk(v, screen)
    elif isinstance(node, list):
        for v in node:
            walk(v, screen)


def data_refs_ok(screen):
    refs = re.findall(r"\$\{data\.(\w+)\}", json.dumps(screen))
    return [r for r in refs if r not in screen["data"]]


def names_on(screen):
    return {c.get("name") for c in screen["layout"]["children"] if isinstance(c, dict)}


def shown(expr, data):
    """Whether a box shows: "${data.show_x}" or a formula "`${data.show_x} && (${data.qty} == '2')`"."""
    if expr.startswith("${data."):
        return data[expr[7:-1]]
    py = re.sub(r"\$\{data\.(\w+)\}", lambda m: repr(data[m.group(1)]), expr[1:-1]).replace("&&", "and").replace("||", "or")
    return eval(py)


for s in flow["screens"]:
    walk(s["layout"], s)
check(not problems, "every action, payload and box is valid", problems[:5])
check(not any(data_refs_ok(sc) for sc in flow["screens"]), "every ${data...} a screen uses is declared on it",
      {sc["id"]: data_refs_ok(sc) for sc in flow["screens"] if data_refs_ok(sc)})
check(set(targets) <= set(screens), "every 'next' screen exists", set(targets) - set(screens))
check(set(screens) - set(targets) == {"ORDER"}, "every screen can be reached from the Order ID screen")
pick = [c for c in screens["ITEM_ONE_OF_ONE"]["layout"]["children"] if c["type"] == "Dropdown"][0]["data-source"]
check([i["title"] for i in pick][:3] == ["Wallet", "Passport cover", "Pen"] and len(pick) == 16,
      "the item dropdown follows the sheet's 16 categories (Card holder added 26 Dec 2026)")
mode = screens["MODE"]["layout"]["children"]
check(mode[1]["name"] == "qty" and [x["id"] for x in mode[1]["data-source"]] == [str(n) for n in range(1, 51)], "quantity 1 to 50 right under the choice")
check([i["title"] for i in mode[0]["data-source"]]
      == ["Single item", "Combo of 2", "Combo of 3", "Combo of 4"]
      and screens["ITEM_TWO_OF_TWO"].get("terminal") and screens["ITEM_THREE_OF_THREE"].get("terminal")
      and not screens["ITEM_THREE_OF_FOUR"].get("terminal"),
      "single, or a combo of 2, 3 or 4 as separate choices; the last item sends the details")
last = [c for c in screens["ITEM_FOUR_OF_FOUR"]["layout"]["children"] if c["type"] == "Dropdown"][0]["data-source"]
check(not any(i["id"] == F.NO_ITEM for i in last + pick), "Combo of 3 has its own screens: no 'No 4th item' choice")
got = F.reply_text(json.dumps({"order_id": "123", "mode": "combo", "a_item": "Pen", "a_name": "Asha", "b_item": "Belt",
                               "c_item": "Pen", "c_name": "Ravi", "d_item": F.NO_ITEM}), CATS)
check(got == "Order form\nCombo of 3 items\nOrder ID: 123\nPen - Name: Asha\nBelt - no name or charm needed\nPen - Name: Ravi",
      "'No 4th item' is left out of the answer", got)


def boxes(title, qty="1"):
    """The boxes the item screen shows once a category is picked in the dropdown."""
    item = next(i for i in pick if i["title"] == title)
    act = item["on-select-action"]
    check(act["name"] == "update_data", f"{title}: picking it updates the boxes on the same screen")
    pay = {**act["payload"], "qty": qty}
    out = []
    for c in screens["ITEM_ONE_OF_ONE"]["layout"]["children"]:
        if c.get("type") in ("TextInput", "RadioButtonsGroup") and shown(c["visible"], pay):
            out.append(pay["name_label"] if c["label"] == "${data.name_label}" else c["label"])
    return out


check(boxes("Wallet") == ["Name", "Charm number", "Extra name (Rs 20)", "Extra charm (Rs 20)"], "wallet: name, charm and the paid extras")
check(boxes("Pen") == ["Name"] and boxes("Leather keychain") == ["Name", "Charm number"],
      "pen: one name; leather keychain: one name and charm, no extras", (boxes("Pen"), boxes("Leather keychain")))
check(boxes("Metal keychain") == ["Front side name", "Back side name"], "metal keychain: front and back", boxes("Metal keychain"))
check(boxes("Wallet", "3") == ["Name", "Charm number", "Set 2: Name", "Set 2: Charm number", "Set 3: Name", "Set 3: Charm number"],
      "wallet, quantity 3: a name and charm for each set, no paid extras", boxes("Wallet", "3"))
check(boxes("Pen", "2") == ["Name", "Set 2: Name"] and boxes("Belt", "5") == [], "quantity boxes follow the item", boxes("Pen", "2"))
name_boxes = [c for s in flow["screens"] for c in s["layout"]["children"] if c["type"] == "TextInput" and c["name"] != "order_id" and "charm" not in c["name"]]
check(name_boxes and all(c["max-chars"] == 16 for c in name_boxes), "every name box takes 16 letters at most")
check(max(len(s["layout"]["children"]) for s in flow["screens"]) <= 50, "Meta's limit: 50 components a screen")
def ifs(node, depth=0):
    """(depth of each If, whether it holds a Footer)"""
    if isinstance(node, dict):
        here = depth + (node.get("type") == "If")
        got = [(here, any(x.get("type") == "Footer" for x in node["then"] + node["else"]))] if node.get("type") == "If" else []
        return got + [x for v in node.values() for x in ifs(v, here)]
    return [x for v in node for x in ifs(v, depth)] if isinstance(node, list) else []
check(ifs(flow) and all(d == 1 for d, _ in ifs(flow)), "Meta: a button never sits in an If inside another If", ifs(flow))
seen = [c["visible"] for s in flow["screens"] for c in s["layout"]["children"] if "visible" in c]
check(all(re.fullmatch(r"\$\{data\.\w+\}|`.*`", v) for v in seen), "Meta: a show/hide rule is ${data.x} or a formula in backticks")
for choice, path in (("single", ["ITEM_ONE_OF_ONE"]), ("combo2", ["ITEM_ONE_OF_TWO", "ITEM_TWO_OF_TWO"]),
                     ("combo3", ["ITEM_ONE_OF_TWO", "ITEM_TWO_OF_FOUR", "ITEM_THREE_OF_THREE"]),
                     ("combo4", ["ITEM_ONE_OF_TWO", "ITEM_TWO_OF_FOUR", "ITEM_THREE_OF_FOUR", "ITEM_FOUR_OF_FOUR"])):
    at, went = "MODE", []
    while not screens[at].get("terminal"):
        foot = screens[at]["layout"]["children"][-1]
        if foot["type"] == "If":
            foot = foot["then" if foot["condition"].endswith(f"== '{choice}'") else "else"][0]
        at = foot["on-click-action"]["next"]["name"]
        went.append(at)
    check(went == path, f"{choice}: its item screens in order", went)
check("Combo of 2 items" in F.reply_text(json.dumps({"order_id": "123", "mode": "combo2", "a_item": "Pen", "a_name": "Asha",
      "b_item": "Pen", "b_name": "Ravi"}), CATS), "the combo choice is in the answer")
big = F.reply_text(json.dumps({"order_id": "123", "mode": "single", "qty": "12", "a_item": "Wallet", "a_name": "Asha", "a_charm": "12",
                               "a_more": "Ravi, 5\n\nMeena"}), CATS)
sets = F.parse_sets(big)[0]
check(len(sets["names"]) == 12 and sets["names"][:4] == ["Asha", "Ravi", F.SAME, "Meena"] and sets["charms"][1:4] == ["5", F.SAME, F.SAME],
      "more than 10 sets: one line a set, a blank line is Set 1's", sets)
again = F.prefill("123", " | ".join(["Asha", "Ravi"] + ["Asha"] * 10), " | ".join(["12 (Love)", "5 (King)"] + ["12 (Love)"] * 10))
check(again["qty"] == "12" and again["a_more"].splitlines()[0].startswith("Ravi, 5"), "and the lines come back when editing", again["a_more"])
check(boxes("Belt") == [], "belt: nothing to fill", boxes("Belt"))
check(boxes("Passport cover") == ["Name", "Charm number", "2nd name", "2nd charm", "3rd name", "3rd charm", "Caption passport cover?"],
      "passport cover: room for 3 names and charms, with the Caption question", boxes("Passport cover"))
out_of = {}
for sc in flow["screens"]:
    out_of[sc["id"]] = set()
    def nexts(node, sid=sc["id"]):
        if isinstance(node, dict):
            if node.get("name") == "navigate":
                out_of[sid].add(node["next"]["name"])
            for v in node.values():
                nexts(v)
        elif isinstance(node, list):
            for v in node:
                nexts(v)
    nexts(sc)
check({k: set(v) for k, v in flow["routing_model"].items()} == out_of and flow["routing_model"]["MODE"] == ["ITEM_ONE_OF_ONE", "ITEM_ONE_OF_TWO"],
      "Meta: every route is listed, also those of a button in an If", flow["routing_model"])
def routes(sid, seen=()):
    return 1 if not out_of[sid] else sum(routes(n, seen + (sid,)) for n in out_of[sid] if n not in seen)
check(max(len(v) for v in out_of.values()) <= 4 and routes("ORDER") <= 4,
      "Meta's limit: few routes out of any screen", {k: routes(k) for k in out_of})
print("Colour box (BOT Rule sheet: only categories marked colour yes)")
import bot_rule as B
RULE = B.clean({})
by = {o["title"]: o["on-select-action"]["payload"] for o in pick}
check(by["Wallet"]["show_colour"] and [x["id"] for x in by["Wallet"]["colour_options"]] ==
      ["Black", "Blue", "Brown", "Tan", "Green", "Red", "Grey", "White", F.NOT_REQUIRED], "Wallet: its items' colours and Not required", by["Wallet"])
check(len(by["Passport cover"]["colour_options"]) == 18, "Passport cover: the 14 imported colours too", by["Passport cover"]["colour_options"])
check(not by["Pen"]["show_colour"] and not by["Metal keychain"]["show_colour"] and not by["Heart Box"]["show_colour"], "no Colour box where the sheet says No")
check(by["Card holder"]["show_name"] and not by["Card holder"]["show_charm"] and not by["Card holder"]["show_xname"] and by["Card holder"]["show_colour"], "Card holder: one name and a colour, no charm")
check({c["title"] for c in RULE["categories"] if c["colour"]} == {"Wallet", "Passport cover", "Diary", "Ladies wallet", "Leather keychain",
      "Sunglasses cover", "Luggage tag", "Card holder"}, "the 8 categories with a colour option")
colour_box = [c for c in flow["screens"][2]["layout"]["children"] if c.get("name", "").endswith("_colour")]
check(colour_box and colour_box[0]["type"] == "Dropdown" and colour_box[0]["data-source"] == "${data.colour_options}" and not colour_box[0]["required"],
      "an optional Colour dropdown on each item screen", colour_box)
ans = F.reply_text(json.dumps({"order_id": "123456789012", "a_item": "Wallet", "a_colour": "Black", "a_name": "Asha",
                               "mode": "combo", "b_item": "Diary", "b_colour": F.NOT_REQUIRED, "b_name": "Ravi"}), RULE["categories"])
check("Wallet - Name: Asha, Colour: Black" in ans and "Diary - Name: Ravi" in ans and "Not" not in ans, "the colour is in the answer; Not required is left out", ans)
import catalogue as cat
L = lambda prod, kind, col: B.label_colour(RULE, prod, kind, col, cat.items_in)  # noqa: E731
check(L("MK Wallet", "wallet", "black") == "Black" and L("MK Wallet", "wallet", "pink") == B.CHECK_COLOUR, "label: a colour the item comes in, else Check Colour")
check(L("Hornbull Wallet", "wallet", "White") == "White" and L("Texture Wallet", "wallet", "White") == B.CHECK_COLOUR, "each item has its own colours")
check(L("Imported Passport Cover", "passport cover", "light purple") == "Lavender/Light Purple", "another name for a colour")
check(L("Plain Ladies Wallet", "ladies wallet", "black") == "" and L("Pen", "pen", "blue") == "" and L("Rakhi", "bracelet", "red") == "",
      "colour 'Not required' for the item: no colour on the label, not Check Colour")
check(L("Ladies Wallet", "ladies wallet", "black") == "Black" and L("Ladies Wallet", "ladies wallet", "pink") == B.CHECK_COLOUR
      and L("Silver Kada", "bracelet", "gold") == B.CHECK_COLOUR, "only that item: others in the same category are still checked")
check(L("Mystery item", "unknown", "blue") == "blue" and L("MK Wallet", "wallet", "Not required") == "", "an item the sheet doesn't list keeps the colour; Not required prints nothing")
too_long = []
for sc in flow["screens"]:
    for comp in sc["layout"]["children"]:
        for it in comp.get("list-items") or []:  # NavigationList: title 30, description 20 (Meta refuses at run time)
            mc = it["main-content"]
            if len(mc["title"]) > 30 or len(mc.get("description", "")) > 20:
                too_long.append((sc["id"], mc))
        ds = comp.get("data-source")
        for it in (ds if isinstance(ds, list) else []):  # Dropdown / radio: title 30, description 300
            if len(it["title"]) > 30 or len(it.get("description", "")) > 300:
                too_long.append((sc["id"], it["title"]))
too_long += [o["title"] for p in by.values() for o in p["colour_options"] if len(o["title"]) > 30]
check(not too_long, "every option's text fits Meta's limits (checked when a customer opens it)", too_long)
check(len(F.flow_text(CATS)) < 1_000_000, "the form is well under Meta's size limit")

print("The form's answer becomes the message the bot reads")
ans = {"order_id": "123456789012", "mode": "combo", "a_item": "Wallet", "a_name": "Rahul", "a_charm": "12", "a_xname": "Priya",
       "b_item": "Metal keychain", "b_name": "Ravi", "b_back": "98765", "c_item": "Belt", "d_item": "${data.d_item}"}
got = F.reply_text(json.dumps(ans), CATS)
check(got == "Order form\nCombo of 3 items\nOrder ID: 123456789012\nWallet - Name: Rahul, Charm: 12, Extra name: Priya\n"
             "Metal keychain - Front side: Ravi, Back side: 98765\nBelt - no name or charm needed", "combo answer", got)
pp = F.reply_text(json.dumps({"order_id": "1", "a_item": "Passport cover", "a_name": "Asha", "a_name_two": "Ravi",
                              "a_name_three": "Dev", "a_charm": "1", "a_charm_two": "2", "a_charm_three": "3", "a_caption": "yes"}), CATS)
check("Passport cover - Name: Asha / Ravi / Dev, Charm: 1, 2, 3, Caption passport cover: yes" in pp, "caption passport cover", pp)
check(F.reply_text("not json", CATS) == "" and F.reply_text("{}", CATS) == "", "a broken answer gives nothing")
msg = {"type": "interactive", "interactive": {"type": "nfm_reply", "nfm_reply": {"response_json": json.dumps(
    {"order_id": "123456789012", "a_item": "Pen", "a_name": "Dev", "flow_token": "order-form"})}}}
check(server.message_content(msg) == ("text", "Order form\nOrder ID: 123456789012\nPen - Name: Dev"),
      "the webhook reads the form's answer as text", server.message_content(msg))

print("Quantity: a name and charm for each set")
ans = {"order_id": "123456789012", "mode": "combo", "qty": "3", "a_item": "Wallet", "a_name": "Asha", "a_charm": "12", "a_colour": "Black",
       "a_s2_name": "Ravi", "a_s2_charm": "5", "a_s9_name": "Never", "b_item": "Belt", "c_item": "Metal keychain", "c_name": "Dev, A", "c_back": "98",
       "c_s3_name": "Om", "d_item": F.NO_ITEM}
got = F.reply_text(json.dumps(ans), CATS)
check("Quantity: 3" in got and "Set 2: Wallet - Name: Ravi, Charm: 5" in got and "Set 3: Wallet - Name: same as Set 1" in got
      and "Set 3: Metal keychain - Name: Om" in got and "Never" not in got, "a line for each set", got)
check(not re.search("Set 2|same as", F.first_set(got)) and "Wallet - Name: Asha" in F.first_set(got), "the AI reads the first set only", F.first_set(got))
check(F.parse_sets(F.reply_text(json.dumps({**ans, "qty": "1"}), CATS)) == [], "one set: read as before")
rows = {r["item"]: r for r in server.form_set_rows(got, [])}
check(rows["wallet"]["product_name"] == "Asha | Ravi | Asha" and rows["wallet"]["charm"].count("|") == 2
      and rows["wallet"]["charm"].split(" | ")[1].startswith("5 (") and rows["wallet"]["colour"] == "Black", "wallet: names and charms set by set", rows)
check(rows["metal keychain"]["product_name"] == "Front: Dev, A, Back: 98 | Front: Dev, A, Back: 98 | Om" and not rows["metal keychain"]["charm"],
      "metal keychain: front and back kept, no charm", rows)
long = "A Very Long Saved Name"
r = server.form_set_rows("Order form\nQuantity: 2\nOrder ID: 1\nPen - Name: -\nSet 2: Pen - Name: Ravi", [row(product_name=f"{long} | Dev")])
check(r[0]["product_name"] == f"{long} | Ravi", "a longer name saved before is kept when its box is left blank", r)
r = server.form_set_rows("Order form\nQuantity: 2\nOrder ID: 1\nWallet - Name: Asha, Charm: 12\nSet 2: Wallet - Name: Ravi, Charm: 99", [])
check(r[0]["charm"].endswith("| -") and r[0]["check"] == "Check charm: Set 2 - 99", "a charm that isn't on the chart is never saved", r)
p = F.prefill("1", "Wallet: Asha | Pen: Dev | Wallet: Ravi | Pen: Om", "12 (Love) | - | 5 | -")
check((p["qty"], p["a_name"], p["a_s2_name"], p["b_name"], p["b_s2_name"], p["a_s2_charm"], p["b_charm"]) == ("2", "Asha", "Ravi", "Dev", "Om", "5", ""),
      "Edit details opens with every set filled in", p)
p = F.prefill("1", "Asha | Ravi | Dev", "12, 5, 6")
check((p["qty"], p["a_name"], p["a_s3_name"], p["a_s3_charm"]) == ("3", "Asha", "Dev", "6"), "one product, 3 names: 3 sets", p)
wal = [row(product_name="Asha | Ravi | Asha", charm="12 (Love) | 5 (Infinite love) | 6 (Black moustache)", quantity="3", notes="Item: Wallet"),
       row(product_name="Dev | Om | Dev", quantity="3", notes="Item: Pen")]
lines = server.product_stamp(wal, "[set: wallet, pen] Combo", 3, None)[1]
w = [x for x in lines if "Charm - " in x]
check([x.split("Charm - ")[1].split(" ")[0] for x in w] == ["12", "5", "6"], "label for 3 sets: each set has its own charm, also with the same name", lines)
lines = server.product_stamp(wal, "[set: wallet, pen] Combo", 1, None)[1]
check(any("Asha, Ravi (extra)" in x for x in lines), "label for 1 set: the form's other names are extra, a repeated name isn't", lines)
check(order_names.piece_names(row(product_name="Front: Dev, Back: 98 | Om")) == ["Front: Dev, Back: 98", "Om"]
      and order_names.piece_names(row(product_name="Front: Dev | Back: 98")) == ["Front: Dev | Back: 98"], "front and back in a list of sets")
txt = [x for _, ln in E.txt_blocks_for_page(wal, "[set: wallet, pen] Combo", 3, "") for x in ln if x]
check(txt == ["Asha", "Ravi", "Asha", "Dev", "Om", "Dev"], ".txt: one name for each set of each item", txt)

print("Item rules from the sheet")
check(cat.items_in("MK Keychain") == ["leather keychain"] and cat.items_in("Alpha keychain") == ["leather keychain"]
      and cat.items_in("Imported keychain") == ["leather keychain"], "MK, Alpha and Imported keychains are leather (take a charm)")
check(cat.items_in("CA keychain") == ["keychain"] and cat.items_in("House keychain") == ["keychain"], "house and CA keychains stay metal")
pen = label_fit.label_pieces([row(product_name="Dev | Ravi")], "[set: pen] Pen", 1)
check(pen[0][2] == "Dev" and not getattr(pen[0][2], "extra", []), "pen: the first name is kept, no extra charged", pen)
kc = label_fit.label_pieces([row(product_name="Dev | Ravi")], "[set: leather keychain] MK keychain", 1)
check(kc[0][2] == "Dev" and not getattr(kc[0][2], "extra", []), "leather keychain: first name only")
w = label_fit.label_pieces([row(product_name="Dev | Ravi")], "[set: wallet] Wallet", 1)
check(w[0][2] == "Dev" and w[0][2].extra == ["Ravi"], "wallet: the second name is extra (Rs 20)")
cap = label_fit.label_pieces([row(product_name="Asha | Ravi | Dev", notes="Caption passport cover")], "[set: passport cover] Caption Passport cover", 1)
check(cap[0][2] == "Asha / Ravi / Dev" and not cap[0][2].extra, "Caption passport cover: 3 names free", cap)
plain = label_fit.label_pieces([row(product_name="Asha | Ravi | Dev")], "[set: passport cover] Passport cover", 1)
check(plain[0][2] == "Asha" and plain[0][2].extra == ["Ravi", "Dev"], "plain passport cover: names 2 and 3 are extra")
check(server.limit_charms("3, 5", "leather keychain", False) == ("3", ""), "leather keychain: the first charm, nothing to pay")
check(server.limit_charms("3, 5", "wallet", False) == ("3", "5"), "wallet: the second charm is extra")
check(server.limit_charms("1, 2, 3", "passport cover", order_names.caption_cover({"notes": "Caption passport cover"})) == ("1, 2, 3", ""),
      "Caption passport cover: 3 charms free")
check(server.limit_charms("1, 2, 3", "passport cover", False) == ("1, 2", "3"), "plain passport cover: the third charm is extra")
check(server.piece_extras("luggage tag", row(), "Dev", "4, 6", 1) == ([], []), "luggage tag: no extras at label time")
check("no extra name or" in server.EXTRA_LIMITS and "Caption" in server.EXTRA_LIMITS, "the bot is told these rules")

print("Bot setting: the BOT Rule is editable")
import bot_rule as B  # noqa: E402
try:
    B.clean({"categories": [{"title": "Pen"}, {"title": "pen"}]})
    check(False, "duplicate categories are refused")
except ValueError as exc:
    check("Two categories" in str(exc), "duplicate categories are refused")
try:
    B.clean({"menu": [{"title": f"Option {i}"} for i in range(11)]})
    check(False, "more than 10 menu options are refused")
except ValueError:
    check(True, "more than 10 menu options are refused (WhatsApp's limit)")
r = B.clean({"categories": [{"title": "Keyring", "items": "MK Keychain", "names": "2", "charms": 9, "extras": "bogus"}],
             "menu": [{"title": "  Share   Order ID ", "reply": "Send it"}], "instructions": "Be brief."})
check(r["categories"][0]["names"] == 2 and r["categories"][0]["charms"] == 3 and r["categories"][0]["extras"] == "none",
      "numbers kept to 0-3; an unknown extras choice falls back to none", r["categories"])
check(r["menu"][0]["title"] == "Share Order ID" and r["menu"][0]["id"] == "opt1", "menu titles are tidied")
check("Owner's extra instructions: Be brief." in B.ai_text(r), "the owner's instructions reach the bot")
server.apply_bot_rule({"categories": [{"title": "Wallet", "items": "MK Wallet", "names": 1, "charms": 2, "extras": "none"}]})
check("wallet" in cat.NO_EXTRA and "pen" not in cat.NO_EXTRA and server.free_charms("wallet", False) == 2,
      "a category changed to 'no extras' with 2 charms: the label and bot follow it")
server.apply_bot_rule({})
check("pen" in cat.NO_EXTRA and "wallet" not in cat.NO_EXTRA and server.free_charms("wallet", False) == 1
      and server.free_charms("passport cover", True) == 3 and server.free_charms("passport cover", False) == 2,
      "back to the sheet: pens no extras, wallet 1 charm, passport 2 (3 with a caption)")
rows = B.menu_rows(server.BOT_RULE, editable=False, returning=False)
check([x["title"] for x in rows] == ["Share Order ID", "Bulk order", "Delivery time", "Other queries"], "new customer's menu", rows)
rows = B.menu_rows(server.BOT_RULE, editable=True, returning=True)
check([x["title"] for x in rows] == ["Previous order", "New order", "Bulk order", "Delivery time", "Other queries"],
      "returning customer: Previous order or New order", rows)
check(F.prefill("1", "Pen: Asha | Diary: Ravi", "31")["b_name"] == "Ravi" and F.prefill("1", "", "")["a_name"] == ""
      and set(F.prefill("1")) == set(F.ALL_KEYS), "typed names and charms fill the form, item by item")
pickers = {s["id"]: [c for c in s["layout"]["children"] if c["type"] == "PhotoPicker"] for s in flow["screens"]}
check(all(len(p) == (1 if screens[i].get("terminal") else 0) for i, p in pickers.items())
      and all(c["min-uploaded-photos"] == 0 for p in pickers.values() for c in p), "one optional photo box, on the last screen only")
chart_flow = F.flow_json(CATS, "QUJD")
img = [c for c in {x["id"]: x for x in chart_flow["screens"]}["ITEM_ONE_OF_ONE"]["layout"]["children"] if c["type"] == "Image"]
check(img and img[0]["src"] == "QUJD" and img[0]["visible"] == "${data.show_charm}", "the charm chart shows with the charm boxes")
check(len(F.flow_text(CATS, server.charm_chart_b64())) < 1_000_000, "with the real chart the form stays small")
check(server.menu_choice("delivery TIME")["id"] == "delivery" and server.menu_choice("my order id is 5") is None,
      "a picked option is recognised; ordinary messages are not")

print("Publishing: Meta's answer decides whether the form is live")
calls = []


class GraphResp:
    def __init__(self, code, body):
        self.status_code, self._body, self.text = code, body, json.dumps(body)

    def json(self):
        return self._body


meta_status = {"value": "PUBLISHED", "publish_ok": True}


async def fake_graph(cfg, method, path, **kw):
    calls.append((method, path))
    if path.endswith("/publish"):
        return GraphResp(200 if meta_status["publish_ok"] else 400, {"success": True} if meta_status["publish_ok"]
                         else {"error": {"message": "Flow can't be published"}})
    if method == "GET":
        return GraphResp(200, {"status": meta_status["value"], "validation_errors": []})
    return GraphResp(200, {"success": True})


real_graph = server.graph_call
server.graph_call = fake_graph
text = F.flow_text(CATS)
ver = server.hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
draft = {"draft_id": "2222", "draft_status": "DRAFT", "draft_version": ver, "errors": [], "live_id": "1111"}
f = asyncio.run(server._sync_one_form({}, dict(draft), text, ver, False))
check(f["live_id"] == "2222" and ("POST", "1111/deprecate") in calls,
      "published in Meta's own pages: the app sees it live and retires the old form", (f, calls))
calls.clear()
meta_status.update(value="DRAFT", publish_ok=True)
f = asyncio.run(server._sync_one_form({}, dict(draft), text, ver, True))
check(f["live_id"] == "2222" and f["draft_status"] == "PUBLISHED" and ("POST", "2222/publish") in calls, "Publish in the app", (f, calls))
meta_status.update(publish_ok=False)
f = asyncio.run(server._sync_one_form({}, dict(draft), text, ver, True))
check(f["live_id"] == "1111" and "can't be published" in f.get("error", ""), "Meta refuses: the reason is kept to show", f)
server.ORDER_FORM_STATE.clear()
server.ORDER_FORM_STATE["numbers"] = {"Shop": f}
st = server.order_form_status()
check(not st["numbers"][0]["live"] or st["numbers"][0]["status"] != "PUBLISHED", "and the page doesn't call it live")
server.ORDER_FORM_STATE.clear()
server.graph_call = real_graph

print("The form is sent once, after the Order ID, only when it is live")
cfg = {"logical_id": "Shop", "provider": "meta"}
check(server.order_form_id(cfg) == "", "no live form: not sent")
server.ORDER_FORMS["Shop"] = {"live_id": "1111", "draft_id": "1111", "draft_status": "PUBLISHED",
                              "draft_version": server.hashlib.sha256(F.flow_text(CATS, server.charm_chart_b64()).encode("utf-8")).hexdigest()[:16]}
check(server.order_form_id(cfg) == "1111", "a published form is used")
server.ORDER_FORM_STATE["off"] = True
check(server.order_form_id(cfg) == "", "'off' stops it")
server.ORDER_FORM_STATE.clear()
sent = []


class Resp:
    status_code = 200

    def json(self):
        return {"messages": [{"id": "x"}]}


async def fake_send_payload(cfg_, to, body, kind, text, source, media=None):
    sent.append(body)
    return Resp()


server.send_payload = fake_send_payload
ok = asyncio.run(server.send_order_form(cfg, "910000000001", "Please share the name and charm.", "123456789012"))
p = sent[0]["interactive"]
check(ok and p["type"] == "flow" and p["action"]["parameters"]["flow_id"] == "1111"
      and p["action"]["parameters"]["flow_action_payload"] == {"screen": "ORDER", "data": F.prefill("123456789012")}
      and p["body"]["text"] == "Please share the name and charm.", "the form message carries the question and the Order ID")


class FakeDB:
    def __init__(self):
        self.saved = []

    async def fetchrow(self, *a):
        return None

    async def fetch(self, *a):
        return []  # no earlier bot questions

    async def fetchval(self, sql, *a):
        return None if "position(" in sql else True  # no form sent for this order yet; the rest: already done

    async def execute(self, sql, *a):
        self.saved.append(a)


fake = FakeDB()
server.db = lambda: fake
texts = []


async def fake_send_wa(cfg_, to, text, source="bot"):
    texts.append(text)
    return Resp()


async def same(q, lang):
    return q


server.send_wa, server.localize_reply = fake_send_wa, same
sent.clear()
fields = {"order_id": "123456789012"}
asyncio.run(server.prompt_for_details(cfg, "910000000001", fields, 1))
check(len(sent) == 1 and fields.get("_form_sent") == "123456789012" and not texts, "after the Order ID: the form, not a typed question")
asyncio.run(server.prompt_for_details(cfg, "910000000001", fields, 1))
check(len(sent) == 1 and texts, "never twice: then the bot asks in words")
sent.clear()
texts.clear()
asyncio.run(server.prompt_for_details(cfg, "910000000001", {}, 0))
check(not sent, "no Order ID yet: no form (the bot asks for the Order ID first)")
print(f"\nALL {passed} CHECKS PASSED")
