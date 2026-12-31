"""The WhatsApp order form (BOT Rule sheet, part of the Master Prompt).

After the customer shares the Order ID the bot sends this form: Single item or a Combo of 2-4, then per item the category
from a dropdown, which shows the name and charm boxes that item takes. Its answer comes back as one message the bot reads like typed
details. Static Flow JSON (no endpoint): every screen passes all answers on to the next one.
"""
import json
import re
from typing import Any, Dict, List, Tuple

import box_names

FLOW_NAME = "Order details"
FLOW_VERSION = "6.3"
SLOTS = ["a", "b", "c", "d"]  # up to 4 items in a combo
MAX_PHOTOS = 3
FIELDS = ["item", "colour", "name", "name_two", "name_three", "back", "charm", "charm_two", "charm_three", "xname", "xcharm", "caption"]
# Owner (31 Dec 2026): one box of pencils takes one name; more names in it are extra (Rs 20), each with its number of pencils
WORDS_TH = {2: ("two", "2nd"), 3: ("three", "3rd"), 4: ("four", "4th"), 5: ("five", "5th")}
MANY = "many"  # how many different names are in the box
IN_BOX = {n: (f"box_{word}", f"box_{word}_n") for n, (word, _) in WORDS_TH.items()}  # the 2nd name's box and its pencils
FIELDS += [MANY, *(x for pair in IN_BOX.values() for x in pair)]
NAME_CHARS = 16  # Owner (20 Dec 2026): a name in the form is at most 16 letters
MAX_SETS = 10  # Owner (20 Dec 2026): up to this quantity each set has its own name and charm boxes
MAX_QTY = 50  # Owner (23 Dec 2026): the quantity goes up to 50; above MAX_SETS the further sets are one line each in a box
MORE = "more"  # that box (Meta: at most 50 parts a screen, too few for a box pair per set up to 50)
SET_FIELDS = [f"s{n}_{f}" for n in range(2, MAX_SETS + 1) for f in ("name", "charm")]
SAME = "same as Set 1"  # a set's box left blank


def _sig(c: Dict[str, Any]) -> Tuple[int, int, str]:
    """Categories that take the same boxes share one screen: (names, charms, extras)."""
    return (int(c.get("names") or 0), int(c.get("charms") or 0), c.get("extras") or "none")


def _key(slot: str, field: str) -> str:
    return f"{slot}_{field}"


ALL_KEYS = ["order_id", "mode", "qty"] + [_key(s, f) for s in SLOTS for f in FIELDS + SET_FIELDS + [MORE]]


def _data_decl(keys: List[str]) -> Dict[str, Any]:
    return {k: {"type": "string", "__example__": ""} for k in keys}


def _payload(own: Dict[str, str]) -> Dict[str, str]:
    """Every answer so far: this screen's own values, the rest carried from the screen's data."""
    return {k: own.get(k, "${data." + k + "}") for k in ALL_KEYS}


def _text_input(name: str, label: str, required: bool, helper: str = "") -> Dict[str, Any]:
    box: Dict[str, Any] = {"type": "TextInput", "name": name, "label": label, "input-type": "text", "required": required}
    if helper:
        box["helper-text"] = helper
    return box


# Meta allows only a few routes out of a screen, so each item step has ONE details screen: the category picked in the
# list passes which boxes to show (visible: true/false) and the labels and note to use.
BOXES = ["name", "name_two", "name_three", "back", "charm", "charm_two", "charm_three", "xname", "xcharm", "caption"]
SHOW = [f"show_{b}" for b in BOXES] + ["show_note", "show_colour", "show_many"]
NOT_REQUIRED = "not_required"  # the Colour box's "Not required" choice
LISTS = ["colour_options"]  # the Colour box's choices, set by the category picked
TEXTS = ["name_label", "note"]


def _bool_decl(keys: List[str]) -> Dict[str, Any]:
    return {k: {"type": "boolean", "__example__": True} for k in keys}


def _list_decl(keys: List[str]) -> Dict[str, Any]:
    return {k: {"type": "array", "items": {"type": "object", "properties": {"id": {"type": "string"}, "title": {"type": "string"}}},
                "__example__": [{"id": "Black", "title": "Black"}]} for k in keys}


def colour_options(c: Dict[str, Any]) -> List[Dict[str, str]]:
    """The Colour box's choices for a category (BOT Rule sheet: every item's colours) and "Not required"."""
    import bot_rule  # the sheet's colour lists
    opts = [{"id": col[:80], "title": col.replace("/", " / ")[:30]} for col in bot_rule.form_colours(c)]
    return opts + NO_COLOURS


def item_view(c: Dict[str, Any]) -> Dict[str, Any]:
    """What the details screen shows for a category: which boxes, the first box's label, a note and the colours."""
    names, charms, extras = _sig(c)
    shown_n, shown_c = (max(names, 3), max(charms, 3)) if extras == "caption" else (names, charms)
    show = {b: False for b in BOXES}
    for i, b in enumerate(["name", "name_two", "name_three"][:shown_n]):
        show[b] = True
    for i, b in enumerate(["charm", "charm_two", "charm_three"][:shown_c]):
        show[b] = True
    show["back"] = extras == "sides" and names > 0
    show["xname"] = extras in ("paid", "name") and names > 0
    show["xcharm"] = extras == "paid" and charms > 0
    show["caption"] = extras == "caption"
    pencils = int(c.get("pieces") or 0)
    many = pencils > 1 and extras == "name"
    show["xname"] = show["xname"] and not many
    what = " and ".join(x for x in (f"{names} name" + "s" * (names > 1) if names else "",
                                    f"{charms} charm" + "s" * (charms > 1) if charms else "") if x)
    if pencils:
        note = f"1 box has {pencils} pencils and takes 1 name." + " Each extra name is Rs 20." * many
    elif not names and not charms:
        note = "No name or charm is needed for this item."
    elif extras == "caption":
        note = (f"This item takes {what}. Gave 3 names or charms? They are free on a Caption passport cover, "
                "otherwise Rs 20 each for the extra name and charm.")
    elif extras == "paid":
        note = f"This item takes {what}. An extra name or charm is Rs 20 each."
    elif extras == "name":
        note = f"This item takes {what}. An extra name is Rs 20."
    elif extras == "sides":
        note = "Front side name, and a back side name if you like (free)."
    else:
        note = f"This item takes {what}."
    return {**{f"show_{b}": v for b, v in show.items()}, "show_note": True, "show_many": many,
            "name_label": "Front side name" if extras == "sides" else "Name", "note": note,
            "show_colour": bool(c.get("colour")), "colour_options": colour_options(c) if c.get("colour") else NO_COLOURS}


NO_COLOURS = [{"id": NOT_REQUIRED, "title": "Not required"}]
NO_ITEM = "no_item"  # the 4th item's "No 4th item" choice (a combo of 3)


def _item_fields(slot: str, categories: List[Dict[str, Any]], optional: bool = False, chart: str = "") -> List[Dict[str, Any]]:
    """The category dropdown, then every box; picking a category shows only the boxes it takes (update_data)."""
    k = lambda f: _key(slot, f)  # noqa: E731
    vis = lambda b: "${data.show_" + b + "}"  # noqa: E731

    def box(b: str, label: str, helper: str = "") -> Dict[str, Any]:
        out = _text_input(k(b), label, False, helper)
        out["visible"] = vis(b)
        out["init-value"] = "${data." + k(b) + "}"  # what the customer already typed in the chat, to check or change
        if "name" in b or b == "back":
            out["max-chars"] = NAME_CHARS  # Meta wants a number here
        return out

    def only_one(b: str, label: str, helper: str) -> Dict[str, Any]:
        """The paid extras: only for one set (with 2 or more, every set has its own boxes)."""
        return {**box(b, label, helper), "visible": "`${data.show_" + b + "} && (${data.qty} == '1')`"}

    def set_box(n: int, b: str, label: str) -> Dict[str, Any]:
        out = box(f"s{n}_{b}", f"Set {n}: {label}", f"Blank: {SAME}")
        wanted = " || ".join("(${data.qty} == '" + str(q) + "')" for q in range(n, MAX_SETS + 1))
        out["visible"] = "`${data.show_" + b + "} && (" + wanted + ")`"
        return out

    size = max([int(c.get("pieces") or 0) for c in categories], default=0)

    def in_box(n: int) -> List[Dict[str, Any]]:
        """The n-th name in one box of pencils and how many pencils it is on: shown once the customer says there are n names."""
        name, pencils = IN_BOX[n]
        wanted = " || ".join("(${form." + k(MANY) + "} == '" + str(q) + "')" for q in range(n, box_names.MOST_NAMES + 1))
        shown = "`${data.show_many} && (${data.qty} == '1') && (" + wanted + ")`"
        return [{**box(name, f"{WORDS_TH[n][1]} name (Rs 20)", "The 1st name goes on all the pencils left" if n == 2 else ""),
                 "max-chars": NAME_CHARS, "visible": shown},
                {"type": "Dropdown", "name": k(pencils), "label": f"Pencils: {WORDS_TH[n][1]} name", "required": False,
                 "visible": shown, "init-value": "${data." + k(pencils) + "}",
                 "data-source": [{"id": "0", "title": "Share equally"}] + [{"id": str(q), "title": str(q)} for q in range(1, size)]}]

    how_many = [{"type": "Dropdown", "name": k(MANY), "label": "Names in this box", "required": False,
                 "visible": "`${data.show_many} && (${data.qty} == '1')`", "init-value": "${data." + k(MANY) + "}",
                 "data-source": [{"id": str(q), "title": "1 name (free)" if q == 1 else f"{q} names (+ Rs {20 * (q - 1)})"}
                                 for q in range(1, box_names.MOST_NAMES + 1)]},
                *(x for n in IN_BOX for x in in_box(n))] if size > 1 else []
    options = []
    for c in categories:
        opt: Dict[str, Any] = {"id": c["title"], "title": c["title"],
                               "on-select-action": {"name": "update_data", "payload": item_view(c)}}
        if c.get("description"):
            opt["description"] = c["description"]
        options.append(opt)
    if optional:
        options.append({"id": NO_ITEM, "title": "No 4th item", "description": "My set has 3 items",
                        "on-select-action": {"name": "update_data", "payload": {**HIDDEN, "show_note": False}}})
    return [
        {"type": "Dropdown", "name": k("item"), "label": "Item", "required": True, "data-source": options},
        {"type": "TextBody", "text": "${data.note}", "visible": "${data.show_note}"},
        # Owner (23 Dec 2026): the charm chart and its box near the top, to see both without scrolling much
        box("name", "${data.name_label}"),
        *how_many,
        box("back", "Back side name", "Optional, free"),
        *([{"type": "Image", "src": chart, "width": 455, "height": 360, "scale-type": "contain",
            "alt-text": "Charm chart", "visible": vis("charm")}] if chart else []),
        box("charm", "Charm number", "Number from the charm chart"),
        box("name_two", "2nd name", "Optional"),
        box("charm_two", "2nd charm", "Optional"),
        box("name_three", "3rd name", "Optional"),
        box("charm_three", "3rd charm", "Optional"),
        only_one("xname", "Extra name (Rs 20)", "Optional. Pay by QR after you send"),
        only_one("xcharm", "Extra charm (Rs 20)", "Optional. Pay by QR after you send"),
        {"type": "Dropdown", "name": k("colour"), "label": "Colour", "required": False, "visible": vis("colour"),
         "data-source": "${data.colour_options}"},
        *[set_box(n, b, label) for n in range(2, MAX_SETS + 1) for b, label in (("name", "Name"), ("charm", "Charm number"))],
        {"type": "TextArea", "name": k(MORE), "label": "Sets 2 onwards", "required": False, "max-length": 1500,
         "helper-text": "One line a set: name, charm number. Blank: same as Set 1",
         "visible": "`(${data.show_name} || ${data.show_charm}) && ("
                    + " || ".join("(${data.qty} == '" + str(q) + "')" for q in range(MAX_SETS + 1, MAX_QTY + 1)) + ")`"},
        {"type": "RadioButtonsGroup", "name": k("caption"), "label": "Caption passport cover?", "required": False,
         "visible": vis("caption"), "data-source": [{"id": "yes", "title": "Yes"}, {"id": "no", "title": "No"}]},
    ]


WORDS = ["ONE", "TWO", "THREE", "FOUR"]
HIDDEN = {**{k: False for k in SHOW}, "name_label": "Name", "note": "", "colour_options": NO_COLOURS}  # nothing shown until a category is picked


def item_screen_id(n: int, of: int) -> str:
    return f"ITEM_{WORDS[n - 1]}_OF_{WORDS[of - 1]}"


def _if(condition: str, then: Dict[str, Any], other: Dict[str, Any]) -> Dict[str, Any]:
    """Meta: a Footer may sit in an If, but never in an If inside another one."""
    return {"type": "If", "condition": condition, "then": [then], "else": [other]}


# Owner (23 Dec 2026): Combo of 3 and Combo of 4 are separate choices. Shared screens pick the next one by the choice:
# (n, of) -> (the choice that goes to the first screen, that screen, else)
BRANCH = {(1, 2): ("combo2", (2, 2), (2, 4)), (2, 4): ("combo3", (3, 3), (3, 4))}
ITEM_SCREENS = [(1, 1), (1, 2), (2, 2), (2, 4), (3, 3), (3, 4), (4, 4)]


def _item_screen(n: int, of: int, categories: List[Dict[str, Any]], chart: str = "") -> Dict[str, Any]:
    slot = SLOTS[n - 1]
    fields = _item_fields(slot, categories, chart=chart)
    own = {f["name"]: "${form." + f["name"] + "}" for f in fields if "name" in f}
    last = n == of
    if last:
        # Owner (20 Dec 2026): an optional photo with the details. Meta: one photo box a screen, and photos can't be
        # carried to another screen, so it sits on the last one.
        fields = [*fields, {"type": "PhotoPicker", "name": "photos", "label": "Photo",
                            "description": "Logo, design or anything to show us", "photo-source": "camera_gallery",
                            "min-uploaded-photos": 0, "max-uploaded-photos": MAX_PHOTOS}]
        action = {"name": "complete", "payload": {**_payload(own), "photos": "${form.photos}"}}
        footer = {"type": "Footer", "label": "Send details", "on-click-action": action}
    else:
        def to(nxt: Tuple[int, int]) -> Dict[str, Any]:
            return {"type": "Footer", "label": "Next item", "on-click-action": {
                "name": "navigate", "next": {"type": "screen", "name": item_screen_id(*nxt)},
                "payload": {**_payload(own), **HIDDEN}}}
        if (n, of) in BRANCH:
            choice, yes, no = BRANCH[(n, of)]
            footer = _if("${data.mode} == '" + choice + "'", to(yes), to(no))
        else:
            footer = to((n + 1, of))
    screen = {
        "id": item_screen_id(n, of),
        "title": "Your item" if of == 1 else f"Item {n}",
        "data": {**_data_decl(ALL_KEYS + TEXTS), **_bool_decl(SHOW), **_list_decl(LISTS)},
        "layout": {"type": "SingleColumnLayout", "children": [*fields, footer]},
    }
    if last:
        screen["terminal"] = True
    return screen


def _next_screens(node: Any) -> List[str]:
    """Every screen a layout leads to. Meta works the routes out by itself, but misses a Footer inside an If."""
    if isinstance(node, list):
        return list(dict.fromkeys(x for v in node for x in _next_screens(v)))
    if not isinstance(node, dict):
        return []
    if node.get("name") == "navigate":
        return [node["next"]["name"]]
    return _next_screens(list(node.values()))


def flow_json(categories: List[Dict[str, Any]], chart: str = "") -> Dict[str, Any]:
    """chart: the charm chart picture (base64 JPEG), shown above the charm boxes."""
    choices = [("single", "Single item", "One product", 1), ("combo2", "Combo of 2", "2 items in a set", 2),
               ("combo3", "Combo of 3", "3 items in a set", 3), ("combo4", "Combo of 4", "4 items in a set", 4)]

    def go(of: int) -> Dict[str, Any]:
        return {"type": "Footer", "label": "Continue", "on-click-action": {
            "name": "navigate", "next": {"type": "screen", "name": item_screen_id(1, of)},
            "payload": {**_payload({"mode": "${form.mode_pick}", "qty": "${form.qty}"}), **HIDDEN}}}

    screens: List[Dict[str, Any]] = [
        {"id": "ORDER", "title": "Order details",
         "data": _data_decl(ALL_KEYS),  # the Order ID and anything already typed in the chat (prefill)
         "layout": {"type": "SingleColumnLayout", "children": [
             {"type": "TextBody", "text": "Check your Order ID from Meesho, Flipkart or Amazon."},
             {"type": "TextInput", "name": "order_id", "label": "Order ID", "input-type": "text", "required": True,
              "init-value": "${data.order_id}"},
             {"type": "Footer", "label": "Continue", "on-click-action": {
                 "name": "navigate", "next": {"type": "screen", "name": "MODE"},
                 "payload": _payload({"order_id": "${form.order_id}"})}}]}},
        {"id": "MODE", "title": "What did you order?",
         "data": _data_decl(ALL_KEYS),
         "layout": {"type": "SingleColumnLayout", "children": [
             {"type": "RadioButtonsGroup", "name": "mode_pick", "label": "Your order", "required": True,
              "data-source": [{"id": cid, "title": title, "description": desc} for cid, title, desc, _ in choices]},
             # Owner (20 Dec 2026): the quantity with the choice. Meta can't put a box beside an option, so it is right under
             {"type": "Dropdown", "name": "qty", "label": "Quantity", "required": True, "init-value": "${data.qty}",
              "data-source": [{"id": str(n), "title": str(n)} for n in range(1, MAX_QTY + 1)]},
             {"type": "TextCaption", "text": f"How many pieces or sets you ordered. More than {MAX_QTY}? Please write to us in the chat."},
             _if("${form.mode_pick} == 'single'", go(1), go(2))]}},
    ]
    screens += [_item_screen(n, of, categories, chart) for n, of in ITEM_SCREENS]
    return {"version": FLOW_VERSION, "routing_model": {s["id"]: _next_screens(s["layout"]) for s in screens}, "screens": screens}


def flow_text(categories: List[Dict[str, Any]], chart: str = "") -> str:
    return json.dumps(flow_json(categories, chart), ensure_ascii=False, separators=(",", ":"))


def _short(charm: str) -> str:
    """A charm for its box of 20 letters: "46 (Red heart), 52 (Om)" -> "46, 52". Never a part of one: too long is left
    out, and what is saved stays."""
    short = charm if len(charm) <= 20 else re.sub(r"\s*\([^)]*\)", "", charm)
    return short if len(short) <= 20 else ""


def prefill(order_id: str, product_name: str = "", charm: str = "") -> Dict[str, str]:
    """The form's starting data from what the chat already has: 'Pen: Asha | Diary: Asha' and '31' (or '31, 12')
    fill item 1, 2, ... in order. Every key is sent (Meta wants all the data the first screen declares)."""
    data = {k: "" for k in ALL_KEYS}
    data["order_id"] = (order_id or "")[:60]
    data.update({_key(s, MANY): "1" for s in SLOTS} | {_key(s, pencils): "0" for s in SLOTS for _, pencils in IN_BOX.values()})
    parts, in_box = _boxes([p.strip() for p in (product_name or "").split(" | ") if p.split(":", 1)[-1].strip()])
    tagged = [re.match(r"(?!front|back)([A-Za-z &]{2,30}?)\s*:\s*(.+)$", p, re.I) for p in parts]
    charms = [c.split(":", 1)[-1].strip() for c in re.split(r"\s*\|\s*", charm or "")]
    own = [c.split(":", 1)[0].strip().lower() if ":" in c else "" for c in re.split(r"\s*\|\s*", charm or "")]
    names_own = [m.group(1).lower() if m else "" for m in tagged]
    if all(own) and all(names_own) and own != names_own and set(own) <= set(names_own):
        waiting = list(zip(own, charms))  # "Wallet: 5 | Passport cover: 46": each charm goes in its own item's box
        charms = []
        for x in names_own:
            at = next((k for k, (o, _) in enumerate(waiting) if o == x), None)
            charms.append(waiting.pop(at)[1] if at is not None else "")
    elif len(charms) != len(parts):  # "31, 12": one after the other
        charms = [c.split(":", 1)[-1].strip() for c in re.split(r"\s*[,|]\s*", charm or "") if c.strip()]
    labels = [m.group(1).lower() if m else "" for m in tagged]
    kinds = list(dict.fromkeys(labels))
    places: List[Tuple[str, int]] = []  # (item box, set) of each name
    if parts and not any(labels):  # "Asha | Ravi": one product, a name for each set
        places = [("a", n) for n in range(1, len(parts) + 1)]
    elif 1 < len(kinds) < len(parts) and all(labels) and len(set(map(labels.count, kinds))) == 1:  # every item once a set
        places = [(SLOTS[kinds.index(x)] if kinds.index(x) < len(SLOTS) else "", labels[:i + 1].count(x)) for i, x in enumerate(labels)]
    else:
        places = [(SLOTS[i] if i < len(SLOTS) else "", 1) for i in range(len(parts))]
    sets = max([n for _, n in places], default=1)
    data["qty"] = str(sets if sets <= MAX_QTY else 1)
    more: Dict[str, Dict[int, List[str]]] = {}  # above MAX_SETS: the further sets go in the slot's lines box
    put = lambda slot, n, f: _key(slot, f if n == 1 else f"s{n}_{f}")  # noqa: E731
    for (slot, n), part, m in zip(places, parts, tagged):
        name = (m.group(2) if m else part).strip()
        name = "" if name == "-" else name  # its name isn't given yet: an empty box
        two = re.match(r"Front: (.*?), Back: (.*)$", name)
        if slot and n == 1 and two and max(map(len, two.groups())) <= NAME_CHARS:
            data[put(slot, n, "name")], data[put(slot, n, "back")] = two.groups()
        elif slot and sets > MAX_SETS and n > 1:
            more.setdefault(slot, {}).setdefault(n, ["", ""])[0] = name
        elif slot and n <= MAX_SETS and len(name) <= NAME_CHARS:  # a longer saved name is kept unless a new one is typed
            data[put(slot, n, "name")] = name
    for i, others in in_box.items() if sets == 1 else ():  # a box of pencils with several names
        slot = places[i][0]
        for n, x in enumerate(others[:box_names.MOST_NAMES - 1] if slot else (), 2):
            name, pencils = box_names.split(x)
            data[_key(slot, MANY)] = str(n)
            data[_key(slot, IN_BOX[n][0])] = name if len(name) <= NAME_CHARS else ""
            data[_key(slot, IN_BOX[n][1])] = str(pencils)
    for i, c in enumerate(charms):
        slot, n = places[i] if i < len(places) and len(charms) == len(parts) else (
            SLOTS[i] if i < len(SLOTS) and (sets == 1 or len(charms) == 1) else "", 1)  # one charm for all: Set 1's box
        if slot and sets > MAX_SETS and n > 1 and c not in ("", "-"):
            more.setdefault(slot, {}).setdefault(n, ["", ""])[1] = _short(c)
        elif slot and n <= MAX_SETS and c not in ("", "-"):
            data[put(slot, n, "charm")] = _short(c)
    for slot, got in more.items():
        data[_key(slot, MORE)] = "\n".join(", ".join(filter(None, got.get(n, ["", ""]))) for n in range(2, sets + 1))
    return data


def _boxes(parts: List[str]) -> Tuple[List[str], Dict[int, List[str]]]:
    """Names saved with their number of pencils, one place for each box: ["Asha (3 pencils)", "Ravi (7 pencils)"] ->
    (["Asha"], {0: ["Ravi (7 pencils)"]}). A combo's come as "Pencil: Asha (3 pencils) + Ravi (7 pencils)"."""
    out, others = [], {}
    size = box_names.size_for([x for p in parts for x in p.split(box_names.NAMES_EACH)])
    if not size:
        return parts, {}
    if not any(box_names.NAMES_EACH in p or re.match(r"[A-Za-z &]{2,30}?\s*:", p) for p in parts):
        parts = [box_names.NAMES_EACH.join(b) for b in box_names.grouped(parts, box_names.boxes_for(parts, size), size)]
    for p in parts:
        first, *rest = p.split(box_names.NAMES_EACH) if box_names.size_for(p.split(box_names.NAMES_EACH)) else [p]
        others.update({len(out): rest} if rest else {})
        out.append(box_names.split(first)[0])
    return out, others


def _more_lines(raw: Any, sets: int, sig: Tuple[int, int, str]) -> Dict[int, Tuple[str, str]]:
    """The lines box: one line a set from Set 2, "name, charm" -> {2: (name, charm), ...}."""
    out: Dict[int, Tuple[str, str]] = {}
    lines = [x.strip() for x in re.split(r"[\n;]", str(raw or "")) if not str(raw or "").startswith("${")]
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) == 1 and sig[0]:  # "Ravi, Meena, Dev": all names on one line
        names = [x.strip() for x in lines[0].split(",") if x.strip()]
        if len(names) == sets - 1 and not any(re.fullmatch(r"\d+", x) for x in names):
            lines = names
    told = [re.match(r"(?:set\s*)?(\d{1,2})\s*[.):\-]\s*(?=\D|\d+$)", x, re.I) for x in lines]  # "3. Meena", "Set 3: Meena"
    numbers = [int(m.group(1)) for m in told if m]
    if not numbers or len(numbers) != sum(map(bool, lines)) or len(set(numbers)) != len(numbers) or max(numbers) > sets:
        places = range(2, sets + 1)  # not a numbered list: one line after the other
        numbered = False
    else:  # their own numbers; a list 1 to 11 for sets 2 to 12 starts at Set 2
        shift = 1 if sorted(numbers) == list(range(1, sets)) else 0
        places, numbered = [int(m.group(1)) + shift if m else 0 for m in told], True
    for n, line, m in zip(places, lines, told):
        line = line[m.end():] if m and numbered else line
        name, charm = line.strip(" ,-"), ""
        if sig[1]:
            # after a comma, a dash or the word charm; "Virat 18" is a name with a number in it
            c = re.search(r"(?:(?:^|[,\s\-]+)charms?\s*(?:no\.?|number)?\s*[:#\-]?\s*|^|\s*,\s*|\s+-\s*)(\d{1,2}(?:\s*[,&]\s*\d{1,2})*)\s*(?:\([^)]*\))?$", name, re.I)
            if not sig[0]:
                name, charm = "", c.group(1) if c else name
            elif c:
                name, charm = name[:c.start()].strip(" ,-"), c.group(1)
        if n > 1 and (name or charm or not numbered):
            out[n] = (" ".join(name.split())[:100], charm[:20])
    return out


def _clean(v: Any) -> str:
    v = str(v or "").strip()
    return "" if v.startswith("${") else " ".join(v.split())[:80]


def photos(response_json: str) -> List[Dict[str, str]]:
    """The photos sent with the form: [{"id", "mime", "name"}]."""
    try:
        data = json.loads(response_json or "{}")
    except ValueError:
        return []
    sent = data.get("photos") if isinstance(data, dict) else None
    return [{"id": str(p["id"]), "mime": str(p.get("mime_type") or "image/jpeg"), "name": str(p.get("file_name") or "photo.jpg")[:120]}
            for p in (sent if isinstance(sent, list) else []) if isinstance(p, dict) and p.get("id")][:MAX_PHOTOS]


NOTHING = re.compile(r"[\s.,!*_/-]*(?:no+|none|nil|na|n/a|nahi|nahin|nhi|not\s+(?:needed|required)|no\s+(?:extra|name|charm)s?|same)?[\s.,!*_/-]*", re.I)


def _plain(text: str) -> str:
    """A name without spaces, dots and capitals, to see that it is the same one; an emoji alone stays."""
    return re.sub(r"[\W_]+", "", text).casefold() or text.strip()


def own_and_extra(own: str, extra: str) -> Tuple[str, str]:
    """A name (or charm) box and its "Extra (Rs 20)" box as the customer meant them. Only the extra box filled: it is the
    item's own, free. "No", or the same again (a name written again is not one more name, owner 24 Dec 2026): no extra."""
    extra = "" if NOTHING.fullmatch(extra or "") else extra.strip()
    if extra and not own.strip(" -"):
        return extra, ""
    return own, "" if _plain(extra) == _plain(own) else extra


def _in_one_box(g: Any, size: int) -> List[str]:
    """Several names in one box of pencils: ["Name: Asha (3 pencils)", "Extra name: Ravi (4 pencils), Dev (3 pencils)"]. The
    first name goes on the pencils that are left; when the others need all of them, it comes without a number and the bot
    asks. A name box left blank stays as "-"."""
    names = [g("name")] + [box_names.write(g(IN_BOX[n][0]) or "-", int(g(IN_BOX[n][1])) if g(IN_BOX[n][1]).isdigit() else 0)
                           for n in IN_BOX if g(MANY).isdigit() and n <= int(g(MANY))]
    names = [x for k, x in enumerate(names) if x and (k == 0 or x != "-")]
    names = box_names.without_twins(names)
    if len(names) < 2 or all(x.startswith("- (") or x == "-" for x in names[1:]) and not names[0].strip(" -"):
        return [f"Name: {box_names.split(names[0])[0] if names else '-'}"]
    split, fits = box_names.shares(names, size)
    first = box_names.write(*split[0]) if fits else split[0][0]
    return [f"Name: {first}", f"Extra name: {', '.join(box_names.write(*x) for x in split[1:])}"]


def reply_text(response_json: str, categories: List[Dict[str, Any]]) -> str:
    """The form's answer as the message the bot reads (and staff see in Chats):
         Order form
         Order ID: 123456789012
         Wallet - Name: Rahul, Charm: 12, Extra name: Priya
         Metal keychain - Front side: Rahul, Back side: Asha
         Photos: 1
    With a quantity of 2 or more, "Quantity: 2" and a line per item for each more set:
         Set 2: Wallet - Name: Priya, Charm: same as Set 1"""
    try:
        data = json.loads(response_json or "{}")
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    get = lambda k: _clean(data.get(k))  # noqa: E731
    lines = ["Order form"]
    if get("order_id"):
        lines.append(f"Order ID: {get('order_id')}")
    sets = int(get("qty")) if get("qty").isdigit() and 1 <= int(get("qty")) <= MAX_QTY else 1
    more: Dict[int, List[str]] = {n: [] for n in range(2, sets + 1)}  # the lines of Set 2, Set 3, ...
    items = 0
    for s in SLOTS:
        title = get(_key(s, "item"))
        if not title or title == NO_ITEM:
            continue
        items += 1
        found = next((c for c in categories if c["title"] == title), None)
        sig = _sig(found) if found else (1, 1, "paid")
        g = lambda f: get(_key(s, f))  # noqa: E731
        parts: List[str] = []
        names = [x for x in (g("name"), g("name_two"), g("name_three")) if x]
        charms = [x for x in (g("charm"), g("charm_two"), g("charm_three")) if x]
        if not names and not charms and sig[0] == 0 and sig[1] == 0:
            parts.append("no name or charm needed")
        elif found and item_view(found)["show_many"] and sets == 1 and g(MANY) not in ("", "1"):
            parts += _in_one_box(g, int(found["pieces"]))
        elif sig[2] == "sides":
            parts.append(f"Front side: {g('name') or '-'}")
            if g("back"):
                parts.append(f"Back side: {g('back')}")
        elif sig[2] == "caption":
            parts.append(f"Name: {' / '.join(names) or '-'}")
            if charms:
                parts.append(f"Charm: {', '.join(charms)}")
            if g("caption") == "yes":
                parts.append("Caption passport cover: yes")
            elif g("caption") == "no" and (len(names) > 1 or len(charms) > 2):
                parts.append("Caption passport cover: no")
        else:
            name, xname = own_and_extra(" / ".join(names), g("xname"))
            charm, xcharm = own_and_extra(", ".join(charms), g("xcharm"))
            if sig[0] or name:
                parts.append(f"Name: {name or '-'}")
            if charm:
                parts.append(f"Charm: {charm}")
            if xname:
                parts.append(f"Extra name: {xname}")
            if xcharm:
                parts.append(f"Extra charm: {xcharm}")
        if g("colour") and g("colour") != NOT_REQUIRED:
            parts.append(f"Colour: {g('colour')}")
        lines.append(f"{title} - {', '.join(parts)}")
        typed = _more_lines(data.get(_key(s, MORE)), sets, sig) if sets > MAX_SETS else {}
        for n in more:
            name, charm = typed.get(n, ("", "")) if sets > MAX_SETS else (g(f"s{n}_name"), g(f"s{n}_charm"))
            bits = ([f"Name: {name or SAME}"] if sig[0] else []) + ([f"Charm: {charm or SAME}"] if sig[1] else [])
            if bits:
                more[n].append(f"Set {n}: {title} - {', '.join(bits)}")
    if get("mode").startswith("combo") and items > 1:
        lines.insert(1, f"Combo of {items} items")
    lines += [x for n in more for x in more[n]]
    if len(lines) > 1 and get("qty"):
        lines.insert(1, f"Quantity: {sets}")
    if len(lines) > 1 and photos(response_json):
        lines.append(f"Photos: {len(photos(response_json))}")
    return "\n".join(lines) if len(lines) > 1 else ""


_SET_LINE = re.compile(r"^Set (\d{1,2}): (.+?) - (?:Name: (.*?))?(?:(?:^|, |(?<= - ))Charm: (.*))?$")
_ITEM_LINE = re.compile(r"^(?!Set \d|Order ID|Quantity|Photos|Combo of)(.+?) - (.+)$")


def _field(rest: str, label: str) -> str:
    return next(iter(re.findall(
        rf"(?:^|, ){label}: (.*?)(?=, (?:Name|Front side|Back side|Charm|Colour|Caption passport cover|Extra name|Extra charm): |$)", rest)), "")


def quantity(text: str) -> int:
    """The quantity written in a filled form's message (0: none)."""
    m = re.search(r"^Quantity: (\d{1,2})$", text or "", re.M)
    return int(m.group(1)) if m and re.search(r"^Order form$", text or "", re.M) else 0


def first_set(text: str) -> str:
    """The message without its further sets: what the bot's AI reads (the sets are saved by parse_sets)."""
    if not quantity(text):
        return text
    return "\n".join(x for x in text.splitlines() if not re.match(r"Set \d{1,2}: ", x) and x != "Quantity: 1")


def parse_items(text: str) -> List[Dict[str, str]]:
    """Every item line of a form for one set: [{"title", "name", "charm", "colour", "xname", "xcharm", "caption"}]; [] for more sets."""
    if quantity(text) > 1 or not re.search(r"^Order form$", text or "", re.M):
        return []
    out: List[Dict[str, str]] = []
    for line in text[text.index("Order form"):].splitlines():
        m = _ITEM_LINE.match(line)
        if not m:
            continue
        got = {k: _field(m.group(2), label) for k, label in (
            ("name", "Name"), ("charm", "Charm"), ("colour", "Colour"), ("xname", "Extra name"), ("xcharm", "Extra charm"),
            ("caption", "Caption passport cover"))}
        front, back = _field(m.group(2), "Front side"), _field(m.group(2), "Back side")
        name = f"Front: {front}, Back: {back}" if front and back else front or back or got["name"]
        if got["caption"] != "yes" and re.search(r"passport", m.group(1), re.I) and " / " in name:
            # the 2nd and 3rd name boxes are free on a Caption passport cover only: else extra names (Rs 20 each)
            name, *more = [x.strip() for x in name.split(" / ") if x.strip()] or [""]
            more = [x for x in more if _plain(x) != _plain(name)]
            got["xname"] = " | ".join(more + ([got["xname"]] if got["xname"] else []))
        if box_names.counted(re.split(r"(?<=\)), ", got["xname"])):  # names in a box of pencils
            got["xname"] = re.sub(r"(?<=pencil\)), |(?<=pencils\)), ", " | ", got["xname"])
        out.append({"title": m.group(1), **got, "name": "" if name == "-" else name,
                    "side": "" if bool(front) == bool(back) else "Front" if front else "Back"})
    return out


def parse_sets(text: str) -> List[Dict[str, Any]]:
    """Every item of a form for 2 or more sets: [{"title", "names": [set 1, set 2, ...], "charms": [...], "colour"}];
    [] for one set. SAME stays in names / charms where the customer left a set's box blank."""
    sets = quantity(text)
    if sets < 2:
        return []
    items: List[Dict[str, Any]] = []
    for line in text[text.index("Order form"):].splitlines():
        m = _ITEM_LINE.match(line)
        if m:
            rest = m.group(2)
            field = lambda k: _field(rest, k)  # noqa: E731
            front, back = field("Front side"), field("Back side")
            name = f"Front: {front}, Back: {back}" if front and back else front or back or field("Name")
            items.append({"title": m.group(1), "names": ["" if name == "-" else name] + [SAME] * (sets - 1),
                          "charms": [field("Charm")] + [SAME] * (sets - 1), "colour": field("Colour")})
    seen: Dict[int, int] = {}  # the n-th line of a set is its n-th item with boxes
    boxed = [i for i in items if i["names"][0] or i["charms"][0] or any(f"Set 2: {i['title']} - " in x for x in text.splitlines())]
    for line in text.splitlines():
        m = _SET_LINE.match(line)
        if not m or not 2 <= int(m.group(1)) <= sets:
            continue
        n = int(m.group(1))
        at = seen.get(n, 0)
        seen[n] = at + 1
        if at < len(boxed) and boxed[at]["title"] == m.group(2):
            boxed[at]["names"][n - 1] = (m.group(3) or "").strip() or SAME
            boxed[at]["charms"][n - 1] = (m.group(4) or "").strip() or SAME
    return boxed
