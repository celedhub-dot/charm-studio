"""Which name goes on which piece of a label: as many pieces as its SKU and quantity need, the names beyond are extra."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

import box_names
import catalogue as cat
from order_names import PieceName, _WHOSE_RX, _key, _same_name, caption_cover, front_back, item_names, items_of, piece_names, same_item


TWO_SIDED = ("metal keychain", "keychain")


def takes_extra(item: str) -> bool:
    """Rule (BOT Rule sheet): an extra name (Rs 20) only on an item that takes a name and has the extra option. A belt,
    rose, card, heart box or an item sold plain has nothing to fill, so a name saved for it is never charged."""
    return item not in cat.NO_EXTRA and cat.NEEDS.get(item, (True, True))[0]


def extra_piece(item: str, order: Dict[str, Any], first: str, rest: List[str]) -> "PieceName":
    """Rule (BOT Rule sheet): names beyond the one a piece takes. Items with no extra option keep only the first name;
    a Caption passport cover takes 3 names free; otherwise the rest are extra (Rs 20 each)."""
    if not takes_extra(item):
        return PieceName(first)
    if item == "passport cover" and caption_cover(order):
        return PieceName(" / ".join([first] + list(rest[:2])), rest[2:])
    return PieceName(first, rest)


# two pieces under one label: couple wallets, "2-in-1 ... for Men & Women", a pack of 2
_PAIR_RX = re.compile(r"couple|\bpair\b|\b(?:2|two)\s*-?\s*(?:in\s*-?\s*(?:1|one)|pcs?|pieces?|pack)\b|\b(?:set|pack|combo)\s*of\s*(?:2|two)\b|"
                      r"\b(?:men|him|gents)\s*(?:&|and)\s*(?:women|her|ladies)\b|\b(?:pack|set|combo)\s*of\s*\d|\b\d+\s*(?:pcs?|pieces)\b", re.I)


_PACK_N = re.compile(r"\b(?:pack|set|combo)\s*(?:of\s*)?(\d{1,2}|two)\b|\b(\d{1,2}|two)\s*(?:pcs?|pieces?)\b|\b(2|two)\s*-?\s*in\s*-?\s*(?:1|one)\b", re.I)
_PAIR_WORD = re.compile(r"\b(?:couples?|pair|duo|combo|twin|set)\b", re.I)


def label_takes(title: str, qty: int) -> int:
    """How many names one label takes for a product of one kind: its quantity x the pieces in one pack ("Pack of 2",
    "Passport Cover Duo"). "for Men & Women" is not a pack. A combo of different items takes one name per set."""
    qty = max(1, qty)
    items = cat.items_in(title) if title else []
    if len(items) > 1:
        return qty
    if items and box_names.pieces_in(items[0]):  # "Name Pencils 10 pcs": the pencils are in one box with one name
        return qty * max(1, sum(cat.set_counts(title).values()))
    plain = re.sub(r"^\s*\[set:[^\]]*\]\s*", "", title or "", flags=re.I)
    m = _PACK_N.search(plain)
    size = next((x for x in m.groups() if x), "1") if m else "2" if _PAIR_WORD.search(plain) else "1"
    return qty * max(1, 2 if size.lower() == "two" else int(size), sum(cat.set_counts(title).values()))


_PACK_RX = re.compile(r"\b(?:pack|set|combo)\s*of\s*\d|\b\d+\s*(?:pcs|pieces|in\s*1)\b", re.I)


def sku_rows(orders: List[Dict[str, Any]], title: str) -> List[Dict[str, Any]]:
    """Rule (Master Prompt): the SKU decides a label's items. Details saved for an item the SKU doesn't have (a pen on a
    diary order) are left out. Only when the SKU's contents are known ("[set: ...]", checked by the shop).
    When every saved detail is for other items (a diary saved as wallet + keychain): one name is used for the SKU's
    items; different names are not guessed: printed blank with a "Check" note, and the bot asks the customer.
    A Flipkart order can hold several SKUs under one ID, so there the name may belong to another label: never moved."""
    if not orders or not cat.has_set(title):
        return orders
    sku = cat.items_in(title)
    if not sku:
        return orders
    fits = lambda item: any(same_item(item, i) for i in sku)  # noqa: E731
    kept: List[Dict[str, Any]] = []
    strays: List[Tuple[str, str, str]] = []  # (item, name, charm) saved for an item that isn't in this SKU
    for o in orders:
        own, names = items_of(o), piece_names(o)
        labelled = item_names(names)
        if names and len(labelled) == len(names):  # "Diary: Asha | Wallet: Asha": each name says its item
            # for a one-item SKU the item's own word isn't part of the name ("Diary: Asha" -> Asha)
            mine = [clean if len(sku) == 1 else x for x, (kinds, clean) in zip(names, labelled) if any(fits(i) for i in kinds)]
            if len(mine) < len(names) or mine != names:
                strays += [(kinds[0], x, o.get("charm") or "") for kinds, x in labelled if not any(fits(i) for i in kinds)]
                if not mine:
                    continue
                o = {**o, "product_name": " | ".join(mine)}
            if own and not any(fits(i) for i in own):
                o, own = {**o, "notes": _without_tags(o)}, []  # the names say it better than the row's own item
        if own and not any(fits(i) for i in own):
            strays.append((own[0], (o.get("product_name") or "").strip(), o.get("charm") or ""))
        elif any(not fits(i) for i in own):
            tags = "; ".join(f"Item: {i.capitalize()}" for i in own if fits(i))
            kept.append({**o, "notes": "; ".join(x for x in (tags, _without_tags(o)) if x)})
        else:
            kept.append(o)
    if kept or not strays:
        return kept or orders
    first, names = orders[0], list({n.casefold(): n for _, n, _ in strays if n}.values())
    notes, tags = _without_tags(first), "; ".join(f"Item: {i.capitalize()}" for i in sku)
    if len(names) == 1 and not str(first.get("order_id") or "").upper().startswith("OD"):
        given = [re.sub(r"^[A-Za-z ]{2,20}:\s*", "", c).strip() for _, _, x in strays for c in x.split("|")]
        found = list(dict.fromkeys(c for c in given if re.match(r"\d{1,2}\s*(?:\(|$)", c))) or list(dict.fromkeys(c for c in given if c))
        if len(found) > 1:
            notes = "; ".join(x for x in (notes, "Check charm: " + " / ".join(found)) if x)
        return [{**first, "product_name": names[0], "charm": found[0] if len(found) == 1 else "",
                 "notes": "; ".join(x for x in (tags, notes) if x)}]
    seen = ", ".join(dict.fromkeys(f"{i} - {n}" for i, n, _ in strays if n))
    return [{**first, "product_name": "", "charm": "", "_stray": True,
             "notes": "; ".join(x for x in (tags, notes, f"Check: saved for {seen}" if seen else "") if x)}]


def _without_tags(order: Dict[str, Any]) -> str:
    return re.sub(r"(?:^|;\s*)Item:[^;]*", "", order.get("notes") or "").strip("; ")


def share_names(names: List[str], n: int) -> List[Tuple[str, int]]:
    """Rule (Master Prompt): the label's quantity is the number of sets and each takes one name, in the order given:
    names beyond are extra (kept on the last one), too few leave the rest blank (the bot asks); 2 names for 4 sets: 2 each."""
    names = [_WHOSE_RX.sub("", x) or x for x in names]
    if len(names) > n:
        return [(x, 1) for x in names[:n - 1]] + [(PieceName(names[n - 1], names[n:]), 1)]
    if n % len(names) == 0:
        return [(x, n // len(names)) for x in names]
    return [(x, 1) for x in names] + [("", 1)] * (n - len(names))


_CAPTION_NOTE = re.compile(r"\s*[^;.]*\bcaption\s+passport[^;.]*[;.]?", re.I)


def _own_part(value: str, names: List[str], k: int, item: str) -> str:
    """The charm / colour of a row's k-th name: "1 | 2", "Asha: 1 | Ravi: 2" or "Wallet: 1 | Diary: 2"."""
    parts = [x.strip() for x in (value or "").split("|")]
    tags = [re.match(r"\s*([^:]{1,40}):\s*(.*)$", x) for x in parts]
    kinds = [cat.items_in(m.group(1)) if m else [] for m in tags]
    if all(kinds):
        mine = [m.group(2).strip() for m, ks in zip(tags, kinds) if any(same_item(i, item) for i in ks)]
        return mine[k] if k < len(mine) else mine[0] if len(mine) == 1 else ""
    if len(parts) == len(names):
        return tags[k].group(2).strip() if tags[k] else parts[k]
    named = next((m.group(2).strip() for m in tags if m and _same_name(m.group(1), names[k])), None)
    return named if named is not None else parts[0] if len(parts) == 1 and not tags[0] else ""


def _row_pieces(o: Dict[str, Any], item: str, cap: int, single: bool) -> List[Dict[str, Any]]:
    """The pieces an order row holds for one item: [{name, charm, colour, back, row, at}]."""
    names = piece_names(o)
    given = item_names(names)
    if names and len(given) == len(names):
        names = [x for kinds, x in given if any(same_item(i, item) for i in kinds)]
    elif items_of(o) and not any(same_item(i, item) for i in items_of(o)):
        return []
    split = [x.strip() for x in re.split(r"\s+/\s+", names[0]) if x.strip()] if len(names) == 1 and not front_back(names[0]) else []
    if len(split) == cap > 1:
        names = split
    back = ""
    if item in TWO_SIDED and cap == 1 and len(names) == 2 and not any(front_back(x) for x in names):
        names, back = names[:1], names[1]  # Rule: a metal keychain's back side is free
    return [{"name": _WHOSE_RX.sub("", x) or x, "charm": _own_part(o.get("charm") or "", names, k, item), "back": back,
             "colour": _own_part(o.get("colour") or "", names, k, item), "row": o, "at": k}
            for k, x in enumerate(names) if _key(x) not in ("", "-")]


def fit_rows(orders: List[Dict[str, Any]], title: str, qty: int) -> List[Dict[str, Any]]:
    """Owner (24 Dec 2026): the label holds only what its SKU and quantity need. The rows to print from:
    - sku_rows: only the SKU's items;
    - several rows (or a bigger quantity) saved for one item, more than the label takes: a form sent again or two of the
      same item in a combo. Each different name is used once with its latest charm and colour, the names beyond are extra;
    - Caption passport cover only when the SKU is one: else 1 name and 2 charms per cover, the rest (also caption
      lines) is extra, and the label says so (_not_caption)."""
    orders = sku_rows(orders, title)
    if not orders or not cat.has_set(title) or any("_caption" in o for o in orders):
        return orders
    sku, counts = cat.items_in(title), cat.set_counts(title)
    caption, combo = bool(re.search(r"caption", title, re.I)), len(sku) > 1
    rows = []
    for o in orders:
        asked = caption_cover(o)
        o = {**o, "_caption": caption}
        if "passport cover" in sku and asked and not caption:
            lines = " ".join((o.get("caption") or "").split())
            o.update(_not_caption=True, _caption_text=lines, caption="",
                     notes="; ".join(x for x in (t.strip(" ;.") for t in _CAPTION_NOTE.sub(";", o.get("notes") or "").split(";")) if x))
            names = piece_names(o)
            if len(names) == 1 and not front_back(names[0]) and (not combo or items_of(o) == ["passport cover"]):
                split = [x.strip() for x in re.split(r"\s+/\s+", names[0]) if x.strip()]
                takes = label_takes(title, qty) if not combo else qty * counts.get("passport cover", 1)
                if len(split) > max(1, takes):  # the form's 2nd and 3rd name boxes are for a Caption cover
                    o["product_name"] = " | ".join(split)
        rows.append(o)
    if any(o.get("_stray") or o.get("_shared") for o in rows):
        return rows  # several labels under one order: which name is whose isn't known here
    pieces = _pieces(rows, title, qty)
    age = {id(o): (str(o.get("created_at") or ""), k) for k, o in enumerate(rows)}
    fixed: List[Dict[str, Any]] = []
    done: List[str] = []
    for item in sku:
        cap = qty * next((c for i, c in counts.items() if same_item(i, item)), 1) if combo else label_takes(title, qty)
        own = [o for o in rows if _row_pieces(o, item, cap, not combo)]
        if combo and any(not items_of(o) and len(item_names(piece_names(o))) < len(piece_names(o)) for o in own):
            continue  # one name for the whole set
        # a row of another item that also names this one: every item's details were saved together, later
        moved = [o for o in own if items_of(o) and not any(same_item(i, item) for i in items_of(o))]
        total = sum(n for i, _, _, n in pieces if same_item(i, item))
        if not own or not (total > cap or (moved and len(own) > 1)):
            continue
        done.append(item)
        by_age = sorted(own, key=lambda o: age[id(o)], reverse=True)  # the latest first
        found = [_row_pieces(o, item, cap, not combo) for o in by_age]
        latest = found[0]
        if any(by_age[0] is o for o in moved) and len(latest) >= cap:
            found = [latest]  # every item was given again, later: that is what counts
        if len(latest) >= cap and all(any(_same_name(x["name"], y["name"]) for y in latest) for f in found[1:] for x in f):
            picks = latest
        else:
            picks = []
            if all(len(f) == 1 for f in found):
                found = found[::-1]  # a name per row: in the order they were given
            # a row's first name goes with its own charm and colour; a copy of another row's name doesn't
            flat = [x for f in found for x in f]
            for x in sorted(flat, key=lambda x: x["at"] > 0 and any(y["at"] == 0 and _same_name(x["name"], y["name"]) for y in flat)):
                old = next((y for y in picks if _same_name(x["name"], y["name"])), None)
                if old is None:
                    picks.append(x)
                elif len(found) > 1 and x["at"] == old["at"] and age[id(x["row"])] > age[id(old["row"])]:
                    picks[picks.index(old)] = x
            if len(picks) <= cap:
                picks.sort(key=lambda x: (age[id(x["row"])], x["at"]))
        keep, rest = picks[:cap], picks[cap:]
        rest = [x for k, x in enumerate(rest) if not any(_key(x["name"]) == _key(y["name"]) for y in keep + rest[:k])]
        if len(keep) < cap and cap % len(keep) == 0:
            keep = keep * (cap // len(keep))
        last = len(keep) - 1
        for k, x in enumerate(keep):
            over = [y["name"] for y in rest] if k == last and takes_extra(item) else []
            o = x["row"]
            fixed.append({**o, "product_name": x["name"], "charm": x["charm"], "quantity": str(qty),
                          # colours that can't be told apart go to the label as given: it prints Check Colour
                          "colour": x["colour"] or ("" if "|" not in (o.get("colour") or "") or ":" in o["colour"] else o["colour"]),
                          "notes": "; ".join(t for t in (
                              f"Item: {item.capitalize()}", _without_tags(o),
                              f"Check charm: {o['charm']}" if o.get("charm") and not x["charm"] and cat.NEEDS[item][1] else "") if t),
                          "_item": item, "_piece": PieceName(x["name"], over, x["back"]),
                          "_caption_text": o.get("_caption_text", "") if not any(y["row"] is o for y in keep[:k]) else ""})
    if not fixed:
        return rows
    is_done = lambda i: any(same_item(i, d) for d in done)  # noqa: E731
    left = []
    for o in rows:
        names = item_names(piece_names(o))
        kinds = items_of(o) or [i for ks, _ in names for i in ks] or list(sku)
        if not all(is_done(i) for i in kinds):
            left.append(o)
    return left + fixed


def label_pieces(orders: List[Dict[str, Any]], title: str, qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
    """Everything to engrave for one label, as its SKU and quantity need: (item, its order row, name, how many)."""
    out: List[Tuple[str, Dict[str, Any], str, int]] = []
    told: set = set()
    rows = fit_rows(orders, title, qty)
    for item, o, name, n in _pieces(rows, title, qty):
        if str(name).strip() == "-":
            name = ""  # "Asha | - | Ravi": the second piece's name isn't given yet
        extra = list(getattr(name, "extra", []))
        if extra:  # a name written again isn't one more name
            kept = {_key(str(x)) for i, r, x, _ in out if r is o and i == item} | {_key(str(name))}
            extra = [x for k, x in enumerate(extra) if _key(x) not in kept | {_key(y) for y in extra[:k]}]
        if o.get("_caption_text") and same_item(item, "passport cover") and id(o) not in told:
            told.add(id(o))
            extra.append(o["_caption_text"])  # a caption on a cover whose SKU has none
        if extra != list(getattr(name, "extra", [])):
            name = PieceName(str(name), extra, getattr(name, "back", ""))
        out.append((item, o, name, n))
    return _in_boxes(_every_piece(out, rows, title, qty), title, qty)


def _in_boxes(pieces: List[Tuple[str, Dict[str, Any], str, int]], title: str, qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
    """Rule (owner, 31 Dec 2026): a box of pencils is one piece with one name; the other names in it are extra, each on its
    own number of pencils (box_names)."""
    counts = cat.set_counts(title)
    for item in dict.fromkeys(p[0] for p in pieces):
        mine = [p for p in pieces if p[0] == item]
        given = [(x, o) for _, o, name, _ in mine for x in [str(name), *getattr(name, "extra", [])] if x.strip()]
        names = [x for x, _ in given]
        size = box_names.pieces_in(item) if item else box_names.size_for(names)
        if not size:
            continue
        given = [(box_names.tidy(x), o) for x, o in given]  # typed by the team: "Ravi 4 pencils"
        names = [x for x, _ in given]
        n = max(1, qty) * next((c for i, c in counts.items() if same_item(i, item)), 1)
        out: List[Tuple[str, Dict[str, Any], str, int]] = []
        for box in box_names.boxes(names, n, size):
            o = next((o for x, o in given if box and _same_name(box_names.split(x)[0], box_names.split(box[0])[0])), mine[-1][1])
            split, fits = box_names.shares(box, size) if box else ([], True)
            name = PieceName(split[0][0] if box else "", box[1:], box=split, size=size, fits=fits)
            last = out[-1] if out else None
            if last and last[1] is o and last[2] == name and last[2].extra == name.extra and last[2].box == name.box:
                out[-1] = (*last[:3], last[3] + 1)
            else:
                out.append((item, o, name, 1))
        at = pieces.index(mine[0])
        pieces = pieces[:at] + out + [p for p in pieces[at:] if p[0] != item]
    return pieces


def _every_piece(pieces: List[Tuple[str, Dict[str, Any], str, int]], rows: List[Dict[str, Any]], title: str,
                 qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
    """Rule (Master Prompt): the SKU and the label's quantity decide how many pieces there are, whatever quantity the
    customer wrote. Too few names: shared out evenly (1 name for 3 pieces: all 3; 2 names for 4: 2 each), else the rest
    have no name yet (6 names for 10 pieces: 4 are blank on the label and asked for)."""
    if not cat.has_set(title) or any(o.get("_shared") for o in rows):
        return pieces  # what the SKU holds isn't checked, or the order is on several labels
    counts = cat.set_counts(title)
    for item in cat.items_in(title):
        mine = [k for k, p in enumerate(pieces) if same_item(p[0], item)]
        have = sum(pieces[k][3] for k in mine)
        short = max(1, qty) * next((c for i, c in counts.items() if same_item(i, item)), 1) - have
        if not mine or short <= 0:
            continue
        if short % have == 0 and have == len(mine) and all(pieces[k][2] for k in mine):
            for k in mine:
                pieces[k] = (*pieces[k][:3], 1 + short // have)
            continue
        kind, o, name, n = pieces[mine[-1]]
        if name:
            pieces.insert(mine[-1] + 1, (kind, o, "", short))
        else:
            pieces[mine[-1]] = (kind, o, "", n + short)
    return pieces


def _pieces(orders: List[Dict[str, Any]], title: str, qty: int) -> List[Tuple[str, Dict[str, Any], str, int]]:
    """Everything to engrave for one label: (item, its order row, name, how many). Rules:
    - a combo has each of its items once per set: "4 items" for a 4-in-1 counts the items, it isn't 4 sets;
    - an item the listing names but the order's item rows don't is printed without a name (the bot asks for it);
    - a couple set's or bulk order's names are separate pieces;
    - a set holding 2 of an item ('[set: 2 passport cover]', from the shop's checked contents) has 2 pieces of it per set."""
    in_title = cat.items_in(title) if title else []
    counts = cat.set_counts(title)
    tagged = [items_of(o) for o in orders]
    known = [i for t in tagged for i in t]
    distinct: List[str] = []
    for i in known:
        if not any(same_item(i, d) for d in distinct):
            distinct.append(i)
    combo = len(in_title) > 1 or len(distinct) > 1
    checked = len(in_title) > 1 and cat.has_set(title)
    out: List[Tuple[str, Dict[str, Any], str, int]] = []
    for o, own in zip(orders, tagged):
        if "_piece" in o:
            out.append((own[0], o, o["_piece"], 1))  # fitted to the SKU already (fit_rows)
            continue
        names = piece_names(o)
        try:
            n = max(1, min(int(str(o.get("quantity") or "").strip() or qty), 50))
        except ValueError:
            n = qty
        if combo and n == max(len(in_title), len(distinct)):
            n = qty
        if checked:
            n = qty  # Rule (Master Prompt): the label's quantity is the number of sets, whatever number the customer wrote
        base = n
        for item in own or in_title or [""]:
            per_set = next((c for i, c in counts.items() if same_item(i, item)), 1)
            n = base * per_set if base == qty else base  # an order quantity already counting the pieces stays as it is
            if title and not combo and len(names) == 1 and per_set == 1 and base > qty and not _PACK_RX.search(title):
                n = qty  # Rule: one name saved with "Qty 2" on a label for 1: the label is what ships (the box says to check)
            if checked and names:  # each set's name in its own row: "Asha" and "Ravi" for 2 sets are one each, not two each
                rows = sum(any(same_item(i, item) for i in t) and bool(piece_names(x)) for x, t in zip(orders, tagged))
                n = n // rows if rows > 1 and n % rows == 0 else n
            if len(names) == 1 and not front_back(names[0]):
                split = [x.strip() for x in re.split(r"\s+/\s+", names[0]) if x.strip()]
                if len(split) > 1 and n == len(split):  # "Mehtab / Ayesha" on 2 passport covers: one name each
                    names = split
            pair, asked = bool(_PAIR_RX.search(title or "")), n
            if not combo and len(names) > 1 and len(in_title) == 1:
                # Rule (Master Prompt): the SKU and the label's quantity decide how many names are used, not the number
                # the customer gave: 10 names on a label for 1 diary is 1 name and 9 extra
                takes = label_takes(title, qty)
                pair = len(names) <= takes
                n = n if pair else takes
            if not names:
                out.append((item, o, "", n))
            elif combo:  # "Wallet: Asha | Keychain: Ravi": this item's own name
                given_for = item_names(names)
                mine = [x for kinds, x in given_for if any(same_item(i, item) for i in kinds)]
                # every name is labelled for other items ("Wallet: Asha" on a keychain): this item's name is missing
                whole = "" if given_for and len(given_for) == len(names) else (o.get("product_name") or "").strip()
                pool = mine or ([] if given_for else piece_names(o))  # "Dr. Asha / Asha Rao": a choice, kept whole
                if n > 1 and len(pool) > 1:  # Rule: the customer's names are shared out set by set
                    out += [(item, o, x, k) for x, k in share_names(pool, n)]
                elif len(mine) > 1 and n % len(mine) == 0 and not (item in TWO_SIDED and len(mine) == 2 and n == 1):
                    out += [(item, o, x, n // len(mine)) for x in mine]  # "Wallet: Asha | Wallet: Ravi" for a set with 2 wallets
                elif len(mine) == 2 and item in TWO_SIDED and n == 1:
                    out.append((item, o, PieceName(mine[0], back=mine[1]), n))  # Rule: a metal keychain's back side is free
                elif n == 1 and not given_for and len(own) == 1 and len(pool) > 1:
                    # this item's own row with a name for each of several sets, on a label for one: the rest are extra
                    out.append((item, o, extra_piece(item, o, pool[0], pool[1:]), n))
                elif len(mine) > 1:
                    out.append((item, o, extra_piece(item, o, mine[0], mine[1:]), n))  # Rule: more names than the item takes are extra
                else:
                    out.append((item, o, mine[0] if mine else whole, n))
            elif len(names) > 1 and (pair or n >= len(names) or all(front_back(x) for x in names)):
                each = n // len(names) if n % len(names) == 0 and n > len(names) else 1
                out += [(item, o, _WHOSE_RX.sub("", x) or x, each) for x in names]
                if per_set > 1 and n > each * len(names):  # a pack of 3 with 2 names: the third is still to be asked
                    out.append((item, o, "", n - each * len(names)))
            elif len(names) > 1:
                clean = [_WHOSE_RX.sub("", x) or x for x in names]
                if item in TWO_SIDED and len(clean) == 2 and n == 1 and asked == 1:  # Rule: a metal keychain's back side is free
                    out.append((item, o, PieceName(clean[0], back=clean[1]), n))
                else:  # Rule (Master Prompt): one name per piece; the names beyond are extra (Rs 20 each)
                    out += [(item, o, x, 1) for x in clean[:n - 1]]
                    out.append((item, o, extra_piece(item, o, clean[n - 1], clean[n:]), 1))
            else:
                out.append((item, o, (o.get("product_name") or "").strip(), n))
    if combo and known:
        given = {name for _, _, name, _ in out if name}
        for item in in_title:
            if not any(same_item(item, k) for k in known):
                per_set = next((c for i, c in counts.items() if same_item(i, item)), 1)
                # Rule: the rows say which items they are for, so an item with no row has no details yet (printed blank;
                # the bot asks the customer for them)
                out.append((item, orders[0], "", qty * per_set))
    if combo:  # in the order the listing names them
        place = lambda item: next((k for k, i in enumerate(in_title) if same_item(i, item)), len(in_title))  # noqa: E731
        out.sort(key=lambda x: place(x[0]))
    return out
