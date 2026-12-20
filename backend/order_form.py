"""The WhatsApp order form (BOT Rule sheet, part of the Master Prompt).

After the customer shares the Order ID the bot sends this form: Single item or a Combo of 2-4, then per item the category
from a dropdown, which shows the name and charm boxes that item takes. Its answer comes back as one message the bot reads like typed
details. Static Flow JSON (no endpoint): every screen passes all answers on to the next one.
"""
import json
import re
from typing import Any, Dict, List, Tuple

FLOW_NAME = "Order details"
FLOW_VERSION = "6.3"
SLOTS = ["a", "b", "c", "d"]  # up to 4 items in a combo
MAX_PHOTOS = 3
SLOT_SCREEN = {"a": "ONE", "b": "TWO", "c": "THREE", "d": "FOUR"}
FIELDS = ["item", "colour", "name", "name_two", "name_three", "back", "charm", "charm_two", "charm_three", "xname", "xcharm", "caption"]


def _sig(c: Dict[str, Any]) -> Tuple[int, int, str]:
    """Categories that take the same boxes share one screen: (names, charms, extras)."""
    return (int(c.get("names") or 0), int(c.get("charms") or 0), c.get("extras") or "none")


def _key(slot: str, field: str) -> str:
    return f"{slot}_{field}"


ALL_KEYS = ["order_id", "mode"] + [_key(s, f) for s in SLOTS for f in FIELDS]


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
SHOW = [f"show_{b}" for b in BOXES] + ["show_note", "show_colour"]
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
    show["xname"] = extras == "paid" and names > 0
    show["xcharm"] = extras == "paid" and charms > 0
    show["caption"] = extras == "caption"
    what = " and ".join(x for x in (f"{names} name" if names else "", f"{charms} charm" if charms else "") if x)
    if not names and not charms:
        note = "No name or charm is needed for this item."
    elif extras == "caption":
        note = (f"This item takes {what}. Gave 3 names or charms? They are free on a Caption passport cover, "
                "otherwise Rs 20 each for the extra name and charm.")
    elif extras == "paid":
        note = f"This item takes {what}. An extra name or charm is Rs 20 each."
    elif extras == "sides":
        note = "Front side name, and a back side name if you like (free)."
    else:
        note = f"This item takes {what}."
    return {**{f"show_{b}": v for b, v in show.items()}, "show_note": True,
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
        return out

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
        {"type": "Dropdown", "name": k("colour"), "label": "Colour", "required": False, "visible": vis("colour"),
         "data-source": "${data.colour_options}"},
        box("name", "${data.name_label}"),
        box("name_two", "2nd name", "Optional"),
        box("name_three", "3rd name", "Optional"),
        box("back", "Back side name", "Optional, free"),
        *([{"type": "Image", "src": chart, "width": 455, "height": 512, "scale-type": "contain",
            "alt-text": "Charm chart", "visible": vis("charm")}] if chart else []),
        box("charm", "Charm number", "Number from the charm chart"),
        box("charm_two", "2nd charm", "Optional"),
        box("charm_three", "3rd charm", "Optional"),
        box("xname", "Extra name", "Optional, Rs 20"),
        box("xcharm", "Extra charm", "Optional, Rs 20"),
        {"type": "RadioButtonsGroup", "name": k("caption"), "label": "Caption passport cover?", "required": False,
         "visible": vis("caption"), "data-source": [{"id": "yes", "title": "Yes"}, {"id": "no", "title": "No"}]},
    ]


WORDS = ["ONE", "TWO", "THREE", "FOUR"]
HIDDEN = {**{k: False for k in SHOW}, "name_label": "Name", "note": "", "colour_options": NO_COLOURS}  # nothing shown until a category is picked


def item_screen_id(n: int, of: int) -> str:
    return f"ITEM_{WORDS[n - 1]}_OF_{WORDS[of - 1]}"


def _item_screen(n: int, of: int, categories: List[Dict[str, Any]], chart: str = "") -> Dict[str, Any]:
    slot = SLOTS[n - 1]
    fields = _item_fields(slot, categories, optional=(n == 4), chart=chart)
    own = {f["name"]: "${form." + f["name"] + "}" for f in fields if "name" in f}
    if n == of:
        # Owner (20 Dec 2026): an optional photo with the details. Meta: one photo box a screen, and photos can't be
        # carried to another screen, so it sits on the last one.
        fields = [*fields, {"type": "PhotoPicker", "name": "photos", "label": "Photo (optional)",
                            "description": "Logo, design or anything to show us", "photo-source": "camera_gallery",
                            "min-uploaded-photos": 0, "max-uploaded-photos": MAX_PHOTOS}]
        action = {"name": "complete", "payload": {**_payload(own), "photos": "${form.photos}"}}
        label = "Send details"
    else:
        action = {"name": "navigate", "next": {"type": "screen", "name": item_screen_id(n + 1, of)},
                  "payload": {**_payload(own), **HIDDEN}}
        label = "Next item"
    screen = {
        "id": item_screen_id(n, of),
        "title": "Your item" if of == 1 else f"Item {n} of {of}",
        "data": {**_data_decl(ALL_KEYS + TEXTS), **_bool_decl(SHOW), **_list_decl(LISTS)},
        "layout": {"type": "SingleColumnLayout", "children": [*fields, {"type": "Footer", "label": label, "on-click-action": action}]},
    }
    if n == of:
        screen["terminal"] = True
    return screen


def flow_json(categories: List[Dict[str, Any]], chart: str = "") -> Dict[str, Any]:
    """chart: the charm chart picture (base64 JPEG), shown above the charm boxes."""
    # few routes out of this screen (Meta's limit): a set of 3 uses the 4-item screens with "No 4th item"
    choices = [("single", "Single item", "One product", 1), ("combo2", "Combo of 2", "2 items in a set", 2),
               ("combo4", "Combo of 3 or 4", "3 or 4 items", 4)]  # descriptions: 20 characters at most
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
             {"type": "NavigationList", "name": "mode_pick", "list-items": [
                 {"id": cid, "main-content": {"title": title, "description": desc},
                  "on-click-action": {"name": "navigate", "next": {"type": "screen", "name": item_screen_id(1, of)},
                                      "payload": {**_payload({"mode": "single" if of == 1 else "combo"}), **HIDDEN}}}
                 for cid, title, desc, of in choices]}]}},
    ]
    for of in (1, 2, 4):
        screens += [_item_screen(n, of, categories, chart) for n in range(1, of + 1)]
    return {"version": FLOW_VERSION, "screens": screens}


def flow_text(categories: List[Dict[str, Any]], chart: str = "") -> str:
    return json.dumps(flow_json(categories, chart), ensure_ascii=False, separators=(",", ":"))


def prefill(order_id: str, product_name: str = "", charm: str = "") -> Dict[str, str]:
    """The form's starting data from what the chat already has: 'Pen: Asha | Diary: Asha' and '31' (or '31, 12')
    fill item 1, 2, ... in order. Every key is sent (Meta wants all the data the first screen declares)."""
    data = {k: "" for k in ALL_KEYS}
    data["order_id"] = (order_id or "")[:60]
    names = [p.split(":", 1)[-1].strip() for p in (product_name or "").split(" | ") if p.split(":", 1)[-1].strip()]
    charms = [c.strip() for c in re.split(r"\s*[,|]\s*", charm or "") if c.strip()]
    for i, slot in enumerate(SLOTS):
        if i < len(names):
            data[_key(slot, "name")] = names[i][:80]
        if i < len(charms):
            data[_key(slot, "charm")] = charms[i][:20]
    return data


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


def reply_text(response_json: str, categories: List[Dict[str, Any]]) -> str:
    """The form's answer as the message the bot reads (and staff see in Chats):
         Order form
         Order ID: 123456789012
         Wallet - Name: Rahul, Charm: 12, Extra name: Priya
         Metal keychain - Front side: Rahul, Back side: Asha
         Photos: 1"""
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
            if sig[0] or names:
                parts.append(f"Name: {' / '.join(names) or '-'}")
            if charms:
                parts.append(f"Charm: {', '.join(charms)}")
            if g("xname"):
                parts.append(f"Extra name: {g('xname')}")
            if g("xcharm"):
                parts.append(f"Extra charm: {g('xcharm')}")
        if g("colour") and g("colour") != NOT_REQUIRED:
            parts.append(f"Colour: {g('colour')}")
        lines.append(f"{title} - {', '.join(parts)}")
    if get("mode") == "combo" and items > 1:
        lines.insert(1, f"Combo of {items} items")
    if len(lines) > 1 and photos(response_json):
        lines.append(f"Photos: {len(photos(response_json))}")
    return "\n".join(lines) if len(lines) > 1 else ""
