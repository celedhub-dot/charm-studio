"""A form sent without a charm, and the charm the customer wrote in the chat ("9", "9 and 12", "9 Asha, 12 Ravi"): it goes into
the form's empty charm boxes, so the order is saved as if it had been filled in there (every item, set, limit and extra works
the same). A charm that could be for more than one item is never guessed: it is handed back for the team."""
import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Tuple

import catalogue as cat
import order_form
import order_names
from pieces import free_charms, split_charms

Given = Tuple[str, str, List[str]]  # (names, charm, the items they are for: [] when not said)


def _boxes(text: str) -> List[Dict[str, Any]]:
    """Every line of the form that names an item: {"line", "title", "kind", "name", "charm", "new"}."""
    lines, out, seen = (text or "").splitlines(), [], {}
    if "Order form" not in lines:
        return []
    for at in range(lines.index("Order form"), len(lines)):
        more, item = order_form._SET_LINE.match(lines[at]), order_form._ITEM_LINE.match(lines[at])
        if more:
            title, name, charm = more.group(2), (more.group(3) or "").strip(), (more.group(4) or "").strip()
            nth = seen[title, more.group(1)] = seen.get((title, more.group(1)), 0) + 1
            first = [b for b in out if b["title"] == title and b["set"] == 1]
            name = first[nth - 1]["name"] if name == order_form.SAME and len(first) >= nth else name
        elif item:
            title, rest = item.groups()
            field = lambda k: order_form._field(rest, k)  # noqa: E731
            name = " ".join(x for x in (field("Front side"), field("Back side"), field("Name")) if x)
            charm = field("Charm") or field("Extra charm")
        else:
            continue
        out.append({"line": at, "title": title, "kind": (cat.items_in(title) or [""])[0], "set": int(more.group(1)) if more else 1,
                    "name": name.strip(" -"), "charm": "" if charm == order_form.SAME else charm, "new": ""})
    return out


def open_boxes(text: str) -> bool:
    """A form for several items or sets, with every charm box left empty."""
    boxes = _boxes(text)
    return len(boxes) > 1 and not any(b["charm"] for b in boxes)


def _plain(text: str) -> str:
    return "".join(ch for ch in text.casefold() if ch.isalnum() or ord(ch) > 0x900)  # Hindi vowel signs too


def _whose(label: str, boxes: List[Dict[str, Any]]) -> int:
    """The box a name means ("Vrushalo" -> Vrushali); the same name twice: the next one without a charm. -1: not clear."""
    free = [k for k, b in enumerate(boxes) if not b["new"] and b["name"]]
    same = [k for k in free if _plain(boxes[k]["name"]) == _plain(label)] or \
        [k for k in free if order_names._same_name(boxes[k]["name"], label)]
    if same:
        return same[0] if len({_plain(boxes[k]["name"]) for k in same}) == 1 else -1
    near = sorted(((SequenceMatcher(None, _plain(boxes[k]["name"]), _plain(label)).ratio(), -k) for k in free), reverse=True)
    clear = near and near[0][0] >= 0.75 and (len(near) == 1 or near[0][0] - near[1][0] >= 0.1)
    return -near[0][1] if clear else -1


def _place(boxes: List[Dict[str, Any]], names: str, charm: str, items: List[str]) -> List[str]:
    """Put one row's charms on its boxes; returns those that aren't clear."""
    logo = "logo" in charm.lower()  # a keychain takes a logo, never a charm number
    fits = lambda b, of: any(order_names.same_item(b["kind"], i) for i in of)  # noqa: E731
    boxes = [b for b in boxes if (b["kind"] in cat.LOGO_OK if logo else not b["kind"] or cat.takes_charm(b["kind"]))
             and (not items or fits(b, items))]
    parts = [p.strip() for p in re.split(r"[|\n]", charm) if p.strip()]
    if not boxes or not any(p != "-" for p in parts):
        return []
    said: Dict[str, List[str]] = {}  # "Wallet: 5 | Passport cover: 46"
    rest: List[Tuple[str, str]] = []
    for p in parts:
        m = re.match(r"([^:=]{1,60}?)\s*[:=]\s*(.+)$", p)
        kind = next((b["kind"] for b in boxes if m and fits(b, cat.items_in(m.group(1)))), "")
        if kind:
            said.setdefault(kind, []).append(m.group(2))
        else:
            rest.append((m.group(1), m.group(2)) if m and m.group(1).strip().lower() != "logo" else ("", p))
    unclear: List[str] = []
    for kind, values in said.items():
        mine = [b for b in boxes if fits(b, [kind])]
        if len(values) not in (1, len(mine)):
            unclear += values
            continue
        for k, b in enumerate(mine):
            b["new"] = values[k if len(values) > 1 else 0]
    values = [v for _, v in rest]
    if len(values) == 1 and not rest[0][0] and not logo:
        values = split_charms(values[0])
    who = [label for label, _ in rest]
    people = [clean for x in order_names.piece_names({"product_name": names})
              for clean in ([y for _, y in order_names.item_names([x])] or [x])]
    if not any(who) and len(people) == len(values) > 1:
        who = people
    if values and len(who) == len(values) and all(who):
        lost, found = [], False
        for label, value in zip(who, values):
            k = _whose(label, boxes)
            if k >= 0:
                boxes[k]["new"], found = value, True
            elif value != "-":
                lost.append(value)
        if found:
            left = [b for b in boxes if b["name"] and not b["new"]]
            if len(lost) == len(left) == 1:  # one name and one item are left: they belong together
                left[0]["new"] = lost.pop()
            return unclear + lost
    boxes = [b for b in boxes if not b["new"]]
    if not values or not boxes:
        return unclear + [v for v in values if v != "-"]
    named = [b for b in boxes if b["name"]] or boxes
    if len(values) == 1:
        named = boxes  # one charm for every item that takes one
    elif len(values) == len(named):
        for b, value in zip(named, values):
            b["new"] = value
        return unclear
    elif len(boxes) > 1 and any(len(values) > free_charms(b["kind"], False) for b in named):
        return unclear + values
    for b in named:
        b["new"] = ", ".join(values)
    return unclear


def fill(text: str, given: List[Given]) -> Tuple[str, str]:
    """(the form with these charms in its empty boxes, the charms that aren't clear). A form with a charm of its own, or for one
    item only, stays as it is."""
    boxes = _boxes(text)
    if len(boxes) < 2 or any(b["charm"] for b in boxes):
        return text, ""
    unclear = [x for names, charm, items in given if (charm or "").strip(" -|") for x in _place(boxes, names, charm, items)]
    filled = [b for b in boxes if b["new"].strip(" -")]
    lines = text.splitlines()
    for b in filled:
        b["new"] = re.sub(r"(?<!\d)(\d{1,2}) \([^)]*\)", r"\1", b["new"])
        line = lines[b["line"]]
        lines[b["line"]] = (line[:line.rindex("Charm: ")] if b["set"] > 1 and "Charm: " in line else f"{line}, ") + f"Charm: {b['new']}"
    # "Asha 9" and "Ravi 12" in the name boxes, then "9 and 12": the numbers are the charms, not a part of the names
    ends = [re.fullmatch(rf"(.*\D)[\s,.-]+{re.escape(b['new'])}", b["name"]) for b in filled]
    if len(filled) > 1 and all(ends):
        for b, m in zip(filled, ends):
            lines[b["line"]] = lines[b["line"]].replace(f": {b['name']},", f": {m.group(1).strip(' ,.-')},", 1)
    return "\n".join(lines), ", ".join(unclear)
