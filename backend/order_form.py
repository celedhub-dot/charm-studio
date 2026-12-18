"""The WhatsApp order form (BOT Rule sheet, part of the Master Prompt).

After the customer shares the Order ID the bot sends this form: Single item or Combo, then the item category from a
list, then the name and charm boxes that item takes. Its answer comes back as one message the bot reads like typed
details. Static Flow JSON (no endpoint): every screen passes all answers on to the next one.
"""
import json
from typing import Any, Dict, List, Tuple

FLOW_NAME = "Order details"
FLOW_VERSION = "6.3"
SLOTS = ["a", "b", "c", "d"]  # up to 4 items in a combo
SLOT_SCREEN = {"a": "ONE", "b": "TWO", "c": "THREE", "d": "FOUR"}
FIELDS = ["item", "name", "name_two", "name_three", "back", "charm", "charm_two", "charm_three", "xname", "xcharm", "caption"]


def _sig(c: Dict[str, Any]) -> Tuple[int, int, str]:
    """Categories that take the same boxes share one screen: (names, charms, extras)."""
    return (int(c.get("names") or 0), int(c.get("charms") or 0), c.get("extras") or "none")


def _sig_id(sig: Tuple[int, int, str]) -> str:
    words = ["ZERO", "ONE", "TWO", "THREE"]
    return f"N{words[sig[0]]}_C{words[sig[1]]}_{sig[2].upper()}"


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


def _shape_fields(slot: str, sig: Tuple[int, int, str]) -> List[Dict[str, Any]]:
    k = lambda f: _key(slot, f)  # noqa: E731
    names, charms, extras = sig
    if extras == "caption":
        names, charms = max(names, 3), max(charms, 3)
    chart = "Number from the charm chart"
    out: List[Dict[str, Any]] = []
    name_keys, charm_keys = ["name", "name_two", "name_three"], ["charm", "charm_two", "charm_three"]
    included_n, included_c = sig[0], sig[1]
    for i in range(names):
        label = ("Front side name" if extras == "sides" else "Name") if i == 0 else ("2nd name" if i == 1 else "3rd name")
        helper = "" if i < included_n else "Optional"
        out.append(_text_input(k(name_keys[i]), label, i == 0, helper))
    if extras == "sides" and names:
        out.append(_text_input(k("back"), "Back side name", False, "Optional, free"))
    for i in range(charms):
        label = "Charm number" if i == 0 else ("2nd charm" if i == 1 else "3rd charm")
        helper = chart if i == 0 else ("Optional, free" if i < included_c else "Optional")
        out.append(_text_input(k(charm_keys[i]), label, False, helper))
    if extras == "paid":
        if names:
            out.append(_text_input(k("xname"), "Extra name", False, "Optional, Rs 20"))
        if charms:
            out.append(_text_input(k("xcharm"), "Extra charm", False, "Optional, Rs 20"))
    if extras == "caption":
        out += [{"type": "TextBody", "text": "Gave 3 names or charms? They are free on a Caption passport cover, "
                                             "otherwise Rs 20 each for the extra name and charm."},
                {"type": "RadioButtonsGroup", "name": k("caption"), "label": "Caption passport cover?",
                 "required": False, "data-source": [{"id": "yes", "title": "Yes"}, {"id": "no", "title": "No"}]}]
    if extras == "none" and (names or charms):
        what = " and ".join(x for x in (f"{names} name" if names else "", f"{charms} charm" if charms else "") if x)
        out.append({"type": "TextBody", "text": f"This item takes {what}."})
    if not names and not charms:
        out.append({"type": "TextBody", "text": "No name or charm is needed for this item."})
    return out


def _shape_screen(slot: str, sig: Tuple[int, int, str], solo: bool) -> Dict[str, Any]:
    fields = _shape_fields(slot, sig)
    own = {f["name"]: "${form." + f["name"] + "}" for f in fields if "name" in f}
    last = solo or slot == "d"
    if last:
        action = {"name": "complete", "payload": _payload(own)}
        label = "Send details"
    else:
        nxt = SLOTS[SLOTS.index(slot) + 1]
        action = {"name": "navigate", "next": {"type": "screen", "name": f"PICK_{SLOT_SCREEN[nxt]}"}, "payload": _payload(own)}
        label = "Next item"
    screen = {
        "id": f"{_sig_id(sig)}_{'SOLO' if solo else SLOT_SCREEN[slot]}",
        "title": "Name and charm",
        "data": _data_decl(ALL_KEYS),
        "layout": {"type": "SingleColumnLayout", "children": [
            {"type": "TextSubheading", "text": "${data." + _key(slot, "item") + "}"},
            *fields,
            {"type": "Footer", "label": label, "on-click-action": action},
        ]},
    }
    if last:
        screen["terminal"] = True
    return screen


def _pick_screen(slot: str, solo: bool, categories: List[Dict[str, Any]]) -> Dict[str, Any]:
    items = []
    for n, c in enumerate(categories):
        title, desc = c["title"], c.get("description") or ""
        target = f"{_sig_id(_sig(c))}_{'SOLO' if solo else SLOT_SCREEN[slot]}"
        main: Dict[str, Any] = {"title": title}
        if desc:
            main["description"] = desc
        items.append({"id": f"cat{n + 1}", "main-content": main, "on-click-action": {
            "name": "navigate", "next": {"type": "screen", "name": target}, "payload": _payload({_key(slot, "item"): title})}})
    if not solo and slot in ("c", "d"):
        items.append({"id": "done", "main-content": {"title": "No more items", "description": "Send my details"},
                      "on-click-action": {"name": "navigate", "next": {"type": "screen", "name": "DONE"}, "payload": _payload({})}})
    n = SLOTS.index(slot) + 1
    return {
        "id": "PICK_SOLO" if solo else f"PICK_{SLOT_SCREEN[slot]}",
        "title": "Choose your item" if solo else f"Item {n} of your set",
        "data": _data_decl(ALL_KEYS),
        "layout": {"type": "SingleColumnLayout", "children": [
            {"type": "NavigationList", "name": f"pick_{'solo' if solo else slot}", "list-items": items}]},
    }


def flow_json(categories: List[Dict[str, Any]]) -> Dict[str, Any]:
    sigs: List[Tuple[int, int, str]] = []
    for c in categories:
        if _sig(c) not in sigs:
            sigs.append(_sig(c))
    blank = {k: "" for k in ALL_KEYS}
    screens: List[Dict[str, Any]] = [
        {"id": "ORDER", "title": "Order details",
         "data": _data_decl(["order_id"]),
         "layout": {"type": "SingleColumnLayout", "children": [
             {"type": "TextBody", "text": "Check your Order ID from Meesho, Flipkart or Amazon."},
             {"type": "TextInput", "name": "order_id", "label": "Order ID", "input-type": "text", "required": True,
              "init-value": "${data.order_id}"},
             {"type": "Footer", "label": "Continue", "on-click-action": {
                 "name": "navigate", "next": {"type": "screen", "name": "MODE"},
                 "payload": {**blank, "order_id": "${form.order_id}"}}}]}},
        {"id": "MODE", "title": "What did you order?",
         "data": _data_decl(ALL_KEYS),
         "layout": {"type": "SingleColumnLayout", "children": [
             {"type": "NavigationList", "name": "mode_pick", "list-items": [
                 {"id": "single", "main-content": {"title": "Single item", "description": "One product"},
                  "on-click-action": {"name": "navigate", "next": {"type": "screen", "name": "PICK_SOLO"},
                                      "payload": _payload({"mode": "single"})}},
                 {"id": "combo", "main-content": {"title": "Combo or set", "description": "2 to 4 items"},
                  "on-click-action": {"name": "navigate", "next": {"type": "screen", "name": "PICK_ONE"},
                                      "payload": _payload({"mode": "combo"})}}]}]}},
        _pick_screen("a", True, categories),
        *[_shape_screen("a", g, True) for g in sigs],
    ]
    for slot in SLOTS:
        screens.append(_pick_screen(slot, False, categories))
        screens += [_shape_screen(slot, g, False) for g in sigs]
    screens.append({
        "id": "DONE", "title": "Send details", "terminal": True,
        "data": _data_decl(ALL_KEYS),
        "layout": {"type": "SingleColumnLayout", "children": [
            {"type": "TextBody", "text": "Tap Send details to share them with us."},
            {"type": "Footer", "label": "Send details", "on-click-action": {"name": "complete", "payload": _payload({})}}]}})
    return {"version": FLOW_VERSION, "screens": screens}


def flow_text(categories: List[Dict[str, Any]]) -> str:
    return json.dumps(flow_json(categories), ensure_ascii=False, separators=(",", ":"))


def _clean(v: Any) -> str:
    v = str(v or "").strip()
    return "" if v.startswith("${") else " ".join(v.split())[:80]


def reply_text(response_json: str, categories: List[Dict[str, Any]]) -> str:
    """The form's answer as the message the bot reads (and staff see in Chats):
         Order form
         Order ID: 123456789012
         Wallet - Name: Rahul, Charm: 12, Extra name: Priya
         Metal keychain - Front side: Rahul, Back side: Asha"""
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
        if not title:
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
        lines.append(f"{title} - {', '.join(parts)}")
    if get("mode") == "combo" and items > 1:
        lines.insert(1, f"Combo of {items} items")
    return "\n".join(lines) if len(lines) > 1 else ""
