"""The names a customer sends next to the ones we already have. Rule (owner, 29 Dec 2026): a short or partial answer never
takes the place of a longer list: a corrected name is changed on its own piece, a new one goes to a piece without a name,
and every other name stays."""
import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

import box_names
import catalogue as cat
import order_names
from pieces import item_label, name_parts, piece_charms, split_charms
from bot.language import localize_reply
from bot.names_list import shared_side, sides_of, with_sides

MOST_PIECES = 50  # the order form's biggest order
_NUMBER_RE = re.compile(r"\s*(\d{1,2})\s*[:.)]\s*(\S.*)$", re.S)
CHANGING_RE = re.compile(r"\b(?:chang\w*|correct\w*|instead|wrong|mistake|galat|badal\w*|badlo|replace\w*|update\w*|jagah|not|nahi|nahin|sorry|edit\w*)\b"
                         r"|बदल|गलत|जगह|नहीं", re.I)
REMOVING_RE = re.compile(r"\b(?:remov\w*|delet\w*|cancel\w*|drop|hata\w*|nikal\w*|only|sirf|kewal|bas)\b|हटा|सिर्फ|केवल", re.I)
# "that's all", "all ok", "sab theek hai" say nothing about the names
_FINE = r"(?!\s+(?:ok|okay|good|right|fine|set|done|correct|clear|theek|thik|sahi)\b)"
FOR_ALL_RE = re.compile(rf"\b(?:(?<!at )(?<!that's )(?<!that’s )(?<!thats )(?<!that is )all{_FINE}|same(?!\s+as\b)|every|each|both|sab{_FINE}|sabhi|sabme|sabpe"
                        r"|har|dono|teeno)\b|सब(?!\s+(?:ठीक|सही))|दोनों", re.I)


WHICH_ONE = "Which one is this for? Please send its number first, like this:"


def _parts(value: str) -> List[str]:
    return order_names.piece_names({"product_name": value or ""})


def _plain(name: str) -> str:
    return " ".join((name or "").casefold().split())


def _entries(parts: List[str]) -> List[Dict[str, Any]]:
    return [{"item": "", "name": p} for p in parts]


def numbered(names_value: str, pieces: int = 0) -> str:
    """The pieces with their numbers for the AI: "1: Asha | 2: Ravi | 3: -" ('-': no name yet). '' for a single piece."""
    names = _parts(names_value)
    names += ["-"] * (min(pieces, MOST_PIECES) - len(names))
    return " | ".join(f"{k}: {n}" for k, n in enumerate(names, 1)) if len(names) > 1 else ""


def for_ai(names_value: str, pieces: int = 0) -> str:
    """What the AI is told about an order of several pieces: their numbers, and how to say which one a name is for."""
    if _labelled(_parts(names_value)):
        return (f" The items have these names: {names_value}. For a changed or new name or charm return only the items the message "
                "is about, each with its item ('Pen: Dev').")
    if box_names.size_for(_parts(names_value)):
        return (f" It is one box of pencils with these names, each on its own number of pencils: {' | '.join(_parts(names_value))}. For "
                "a changed or new name or number return only the names the message is about, each with its number of pencils.")
    pieces_now = numbered(names_value, pieces)
    if not pieces_now:
        return ""
    return (f" The order has several pieces, each with a number and its name ('-': no name yet): {pieces_now}. For a changed or new "
            "name return only the pieces the message is about, each with its number ('3: Meena | 7: Neha'; one side of a piece: "
            "'3: Back: Meena'), and a changed charm the same way ('3: 44'). If it isn't clear which piece is meant, leave the number out.")


def _by_number(old: List[str], got: List[str], pieces: int) -> Optional[List[str]]:
    """"3: Meena Rao | 7: Neha" on the saved list; None when a side or a number isn't clear."""
    found = [_NUMBER_RE.match(x) for x in got]
    places = [int(m.group(1)) for m in found]
    if len(set(places)) < len(places) or min(places) < 1 or max(places) > max(len(old), pieces, MOST_PIECES if not pieces else 0):
        return None
    out = old + ["-"] * (max(places) - len(old))
    for at, m in zip(places, found):
        name = m.group(2).strip()
        if name == "-":
            continue
        saved = "" if out[at - 1] == "-" else out[at - 1]
        full = with_sides(sides_of(name), saved, shared_side(_entries(old), ""))
        if full is None:
            return None
        out[at - 1] = box_names.keep_number(out[at - 1], full)
    return out


def _labelled(parts: List[str]) -> bool:
    return bool(parts) and all((m := re.match(r"\s*([^:]{2,30}):", x)) and cat.items_in(m.group(1)) for x in parts)


def _by_item(old: List[str], got: List[str], said: str) -> Optional[List[str]]:
    """"Pen: Dev" on "Wallet: Asha | Pen: Ravi": only the pen's name changes."""
    split = lambda x: [p.strip() for p in x.split(":", 1)]  # noqa: E731
    kind = lambda x: cat.items_in(split(x)[0])[0]  # noqa: E731
    out, seen = list(old), []
    for x in got:
        if any(order_names.same_item(kind(x), s) for s in seen):
            continue
        seen.append(kind(x))
        mine = [k for k, o in enumerate(old) if order_names.same_item(kind(o), kind(x))]
        new = [split(g)[1] for g in got if order_names.same_item(kind(g), kind(x))]
        if not mine:
            out += [f"{split(x)[0]}: {n}" for n in new]
            continue
        full = join_names(" | ".join(split(old[k])[1] for k in mine), " | ".join(new), said)
        if full is None:
            return None
        names = _parts(full)
        for k, name in zip(mine, names):
            out[k] = f"{split(old[k])[0]}: {name}"
        out += [f"{split(x)[0]}: {n}" for n in names[len(mine):]]
        out = [o for k, o in enumerate(out) if k not in mine[len(names):]]
    return out


def _with_items(value: str, items: List[str]) -> str:
    """One name (or charm) for the whole combo, written for each item: "Asha" -> "Wallet: Asha | Pen: Asha"."""
    items = [i for i in items if i]
    return " | ".join(f"{item_label(i)}: {value}" for i in items) if len(items) > 1 and value and len(_parts(value)) == 1 else value


def _on_items(old: List[str], got: List[str], said: str, items: List[str] = ()) -> Optional[str]:
    """A name without its item, for a combo whose items have a name each: which item it is for (None: not clear)."""
    values = [x.split(":", 1)[1].strip() for x in old]
    open_ = [i for i in items if not any(order_names.same_item(i, k) for x in old for k in cat.items_in(x.split(":", 1)[0]))]
    if open_ and len(got) == 1 and not FOR_ALL_RE.search(said) and not CHANGING_RE.search(said):
        said_items = [i for i in open_ if any(order_names.same_item(i, k) for k in cat.items_in(said))]
        at = said_items if len(said_items) == 1 else open_ if not cat.items_in(cat.own_words(said)) else []
        return " | ".join(old + [f"{item_label(at[0])}: {got[0]}"]) if len(at) == 1 else None  # the item that had none yet
    if 1 < len(got) < len(old):  # "Asha, Ravi" for a combo of three: names we have take nothing away
        return " | ".join(old) if {_plain(x) for x in got} <= {_plain(v) for v in values} else None
    if len(got) > 1 or len({_plain(v) for v in values}) == 1 or FOR_ALL_RE.search(said):
        return " | ".join(got)  # one name on every item, as saved before; or a list, as the customer wrote it
    kinds = [cat.items_in(x.split(":", 1)[0])[0] for x in old]
    named = [k for k, i in enumerate(kinds) if any(order_names.same_item(i, s) for s in cat.items_in(said))]
    at = named[0] if len(named) == 1 else _spot(got[0], values, [], said, [_plain(got[0])])
    if at is None:
        return None
    return " | ".join(f"{x.split(':', 1)[0]}: {got[0]}" if k == at else x for k, x in enumerate(old))


def front_or_back(name: str) -> bool:
    side = sides_of(name)
    return bool(side["front"] or side["back"])


def _spot(name: str, names: List[str], used: List[int], said: str, given: List[str]) -> Optional[int]:
    """The piece a corrected or added name is for."""
    names, name = [box_names.split(x)[0] for x in names], box_names.split(name)[0]  # without their number of pencils
    here = [k for k in range(len(names)) if k not in used and names[k] != "-"]
    told = [k for k in here if _plain(names[k]) not in given and len(names[k]) > 2
            and re.search(rf"(?<!\w){re.escape(_plain(names[k]))}(?!\w)", _plain(said))]
    if len(told) == 1:
        return told[0]  # "Ravi ki jagah Kabir"
    scores = []
    for k in here:
        both = order_names.front_back(names[k])
        forms = [_plain(x) for x in (both or (names[k],)) if x]
        whole = any(set(f.split()) <= set(_plain(name).split()) or set(_plain(name).split()) <= set(f.split()) for f in forms)
        scores.append((1.0 if whole else max(SequenceMatcher(None, f, _plain(name)).ratio() for f in forms), k))
    scores.sort(reverse=True)
    best = scores[0] if scores and (len(scores) < 2 or scores[0][0] - scores[1][0] >= 0.1) else None
    blank = next((k for k in range(len(names)) if names[k] == "-" and k not in used), None)
    if best and best[0] >= (0.75 if CHANGING_RE.search(said) or blank is None else 0.85):
        return best[1]
    return None if CHANGING_RE.search(said) else blank


def join_names(saved: str, new: str, said: str = "", pieces: int = 0, more: bool = False, items: List[str] = ()) -> Optional[str]:
    """The whole list after the customer's new names. said: their own words; pieces: how many the order has (0: not known);
    more: a name that fits no saved one is one more piece; items: a combo's items. None: it isn't clear which piece a name
    is for, so nothing may be written over."""
    saved, new = (saved or "").strip(), (new or "").strip()
    if saved and _labelled(_parts(new)) and not _labelled(_parts(saved)):
        saved = _with_items(saved, list(items))
    old, got = _parts(saved), _parts(new)
    if got and all(_NUMBER_RE.match(x) for x in got) and (len(old) > 1 or len(got) > 1 or pieces > 1):
        out = _by_number(old, got, pieces)
        return None if out is None else " | ".join(out)
    if not saved or not new or saved == new:
        return new or saved
    if box_names.size_for(old + got) and not _labelled(old) and not _labelled(got) and not FOR_ALL_RE.search(said):
        names_there = [box_names.split(x)[0] for x in old if box_names.split(x)[0].casefold() in said.casefold()]
        if not CHANGING_RE.search(said) or all(any(box_names.same(x, y) for y in got) for x in names_there):
            return " | ".join(box_names.together(old, got))  # "4 pencils with Ravi" next to "Asha"; not "Ravi ki jagah Kabir"
    if _labelled(old) and _labelled(got):
        out = _by_item(old, got, said)
        return None if out is None else " | ".join(out)
    if _labelled(old):
        return _on_items(old, got, said, items)
    if _labelled(got):
        return new
    if more and pieces > 1 and len(old) == len(got) == 1 and new != "-" and not CHANGING_RE.search(said) \
            and not FOR_ALL_RE.search(said) and not front_or_back(new) and _spot(new, old, [], said, [_plain(new)]) is None:
        return f"{saved} | {new}"  # the names of a bigger order, sent one after another
    if len(old) == len(got) == 1:
        side = sides_of(new)
        one_side = bool(side["front"]) != bool(side["back"])  # "Back: Ravi": the other side stays
        return (with_sides(side, saved, ("", "")) if one_side else "") or new
    shared = shared_side(_entries(old), "")
    got = [with_sides(sides_of(x), "", shared) or x if any(shared) and x != "-" else x for x in got]
    have, given = [_plain(x) for x in old], [_plain(x) for x in got]
    rest = [x for x in got if _plain(x) not in have and x != "-"]
    if len(got) == 1 and FOR_ALL_RE.search(said):
        return got[0]  # "the same name on all"
    if len(got) < len(old) and not rest:
        return " | ".join(got) if REMOVING_RE.search(said) else saved  # names we have: fewer only when they say so
    if len(got) >= len(old):
        # other names than the saved ones: the next pieces' when the order has room for them, or its pieces aren't known yet
        added = len(rest) == len(got) and not CHANGING_RE.search(said) and (pieces >= len(old) + len(got) or more and not pieces)
        return " | ".join(old + got if added else got)
    out, used = old + ["-"] * (min(pieces, MOST_PIECES) - len(old)), []
    for x in rest:
        at = _spot(x, out, used, said, given)
        if at is None:
            if not more or CHANGING_RE.search(said):
                return None
            out.append("-")
            at = len(out) - 1
        full = with_sides(sides_of(x), "" if out[at] == "-" else out[at], shared)
        if full is None:
            return None
        out[at] = box_names.keep_number(out[at], full)
        used.append(at)
    while len(out) > len(old) and out[-1] == "-":
        out.pop()
    return " | ".join(out)


def longer_list(saved: str, read: str) -> str:
    """The names after the chat was read again: a list that holds every saved name in its order, and more, takes its place
    (names that came later), and a piece without a name gets its own. Anything else leaves the saved names as they are."""
    old, got = _parts(saved), _parts(read)
    if not old or len(got) < len(old) or (len(old) == 1 and len(got) == 1):
        return saved or read
    if _labelled(old) != _labelled(got):
        return saved
    have, given = [_plain(x) for x in old], [_plain(x) for x in got]
    if len(got) > len(old) and "-" not in have:
        at = -1
        for x in have:
            at = next((k for k in range(at + 1, len(given)) if given[k] == x), None)
            if at is None:
                return saved
        return " | ".join(got)
    if any(o != "-" and o != g for o, g in zip(have, given)):
        return saved
    return " | ".join(got) if any(g != "-" for o, g in zip(have, given) if o == "-") or len(got) > len(old) else saved


def grown_list(order: Any, read: str, quantity: str = "") -> str:
    """longer_list for a saved order. One saved name grows only when more pieces were ordered: a second name on one piece is
    an extra (Rs 20), kept in its own place, and an extra name or pen is never counted as another piece."""
    saved = order.get("product_name") or ""
    new = _parts(box_names.tidy_all(read))
    if box_names.size_for(new) and saved and not _labelled(new) and not _labelled(_parts(saved)):  # names in a box of pencils
        return " | ".join(box_names.together(_parts(saved), new))
    full, had = longer_list(saved, read), _parts(saved)
    if had and len(_parts(full)) > len(had) and not _labelled(_parts(full)):
        extras = [_plain(x) for c in ("extra_names", "extra_pens") for x in _parts(order.get(c) or "")]
        more = len(had) > 1 or any(str(q or "").strip().isdigit() and int(q) > 1 for q in (order.get("quantity"), quantity))
        if not more or any(_plain(x) in extras for x in _parts(full) if x not in had):
            return saved
    return full


def moved_charms(before_names: str, before_charms: str, names_value: str) -> str:
    """The saved charms after the list of names grew: each stays with its own name, a new piece has "-" ("5 | 44 | -").
    One charm for all pieces stays as it is."""
    old, new = _parts(before_names), _parts(names_value)
    each = [c.strip() for c in (before_charms or "").split("|")]
    if len(each) < 2 or len(each) != len(old) or len(new) < 2 or len(new) == len(old):
        return before_charms
    left: List[Tuple[str, str]] = [(_plain(n), c) for n, c in zip(old, each)]
    out = []
    for name in new:
        hit = next((k for k, (n, _) in enumerate(left) if n == _plain(name)), None)
        out.append(left.pop(hit)[1] if hit is not None else "-")
    return before_charms if left and len(new) > len(old) else " | ".join(out)


def join_charms(names_value: str, saved: str, new: str, said: str = "", items: List[str] = (), charm: bool = True) -> Optional[str]:
    """The charms of all pieces after the customer's new ones, in the order of the names ("3: 44", "Ravi: 44" or one for
    all). None: it isn't clear which piece a charm is for, so nothing may be written over. charm=False: colours."""
    saved, new = (saved or "").strip(), (new or "").strip()
    takes = [i for i in items if not charm or cat.takes_charm(i)]
    if saved and _labelled(_parts(new)) and not _labelled(_parts(saved)):
        saved = _with_items(saved, takes)
    old, got = [x.strip() for x in saved.split("|") if x.strip()], [x.strip() for x in new.split("|") if x.strip()]
    if _labelled(old):
        joined = _by_item(old, got, said) if _labelled(got) else [y] if (y := _on_items(old, got, said, takes)) is not None else None
        return None if joined is None else " | ".join(joined)
    names = name_parts(names_value)
    if len(names) < 2 or not new:
        return new or saved
    place = (lambda v, before="": piece_charms(names_value, v, before)) if charm else (lambda v, before="": v)
    have = place(saved).split(" | ") if saved else []
    if not charm and have and all(":" in x for x in have):  # "Asha: Black": the colour of one of the names
        whose = {_plain(x.split(":", 1)[0]): x.split(":", 1)[1].strip() for x in have}
        have = [whose.get(_plain(n), "-") for n in names] if set(whose) <= {_plain(n) for n in names} else have
    if len(have) != len(names):
        one = len(have) == 1 and (not charm or len(split_charms(saved)) == 1)
        have = [saved if one else "-"] * len(names) if one or not saved else []
    spots = [_NUMBER_RE.match(x) for x in got]
    if all(spots):
        at = [int(m.group(1)) for m in spots]
        if len(set(at)) < len(at) or min(at) < 1 or max(at) > len(names) or not have:
            return None
        for k, m in zip(at, spots):
            have[k - 1] = m.group(2).strip()
        return place(" | ".join(have))
    named = [x.partition(":") for x in got]
    if not charm and have and all(sep and [_plain(n) for n in names].count(_plain(who)) == 1 for who, sep, _ in named):
        for who, _, colour in named:  # "Ravi: Black" (piece_charms does this for charms)
            have[[_plain(n) for n in names].index(_plain(who))] = colour.strip()
        return " | ".join(have)
    out = place(new, " | ".join(have))
    if len(out.split("|")) == len(names) or not saved or len(set(have)) == 1 and not any(":" in x for x in got):
        return out
    if FOR_ALL_RE.search(said) and len(got) == 1:
        return new
    blank = [k for k, x in enumerate(have) if x == "-"]
    if have and len(got) == len(blank) and not any(":" in x for x in got):  # exactly the ones that were missing
        for k, x in zip(blank, got):
            have[k] = x
        return place(" | ".join(have))
    return None


def named_charms(names_value: str, charm: str) -> str:
    """"Asha | Ravi" with "5 | 44" -> "Asha: 5 | Ravi: 44": each charm with its name, to put it on a list in another order."""
    names, each = name_parts(names_value), [x.strip() for x in (charm or "").split("|")]
    if len(names) < 2 or len(each) != len(names) or any(":" in x for x in names + each):
        return charm
    return " | ".join(f"{n}: {c}" for n, c in zip(names, each) if c not in ("", "-") and n != "-")


def fill_charms(names_value: str, saved: str, new_names: str, new: str) -> str:
    """The saved charms, with the pieces that have none ("5 | -") filled from the chat read again. A saved charm stays."""
    names, have = name_parts(names_value), [x.strip() for x in (saved or "").split("|")]
    if not new or saved and (len(have) != len(names) or "-" not in have):
        return saved or new
    got = piece_charms(names_value, named_charms(new_names, new), saved if len(have) == len(names) else "")
    if not saved:
        return got
    each = got.split(" | ")
    return " | ".join(g if h == "-" else h for h, g in zip(have, each)) if len(each) == len(have) else saved


def row_items(rows: List[Any]) -> List[str]:
    """The item of each row of a combo saved one row per item; [] when the rows aren't one item each."""
    kinds = [order_names.items_of(dict(r)) for r in rows]
    if len(rows) < 2 or any(len(k) != 1 for k in kinds):
        return []
    out = [k[0] for k in kinds]
    return [] if any(order_names.same_item(a, b) for i, a in enumerate(out) for b in out[:i]) else out


def on_rows(kinds: List[str], values: List[str], new: str, said: str = "") -> Optional[Tuple[List[str], str]]:
    """A combo saved one row per item: each row's value after the customer's new one ("Pen: Dev", or "Dev" for the item
    it fits), and what is for none of the rows. None: it isn't clear which item it is for."""
    saved = [f"{item_label(k)}: {x}" for k, v in zip(kinds, values) for x in _parts(v) or ["-"]]
    full = join_names(" | ".join(saved), new, said)
    if full is None:
        return None
    parts = _parts(full)
    if not _labelled(parts):
        return [full] * len(kinds), ""
    out, left = [[] for _ in kinds], []
    for x in parts:
        label, value = (y.strip() for y in x.split(":", 1))
        at = next((k for k, i in enumerate(kinds) if any(order_names.same_item(i, j) for j in cat.items_in(label))), None)
        left.append(x) if at is None else out[at].append(value)
    return ["" if set(v) <= {"-"} else " | ".join(v) for v in out], "; ".join(left)


def pieces_of(order: Any, ask: Any = None) -> int:
    """How many pieces an order has: as asked for after its label, else the quantity the customer gave (0: not known)."""
    if isinstance(ask, dict) and ask.get("order_id") == order["order_id"]:
        places = [int(e.get("of") or 0) for e in ask.get("entries") or [] if e.get("row") == order["id"]]
        if any(places):
            return max(places)
    qty = str(order["quantity"] or "").strip()
    return min(int(qty), MOST_PIECES) if qty.isdigit() and not order_names.items_of(dict(order)) else 0


async def which_one(names_value: str, unclear: Dict[str, str], language: str) -> str:
    """The question which piece a new name, charm or colour is for, with the saved list ("" when all is clear). The names
    themselves are never translated."""
    if not unclear:
        return ""
    names = _parts(names_value)
    plain = {k: ", ".join(_NUMBER_RE.sub(r"\2", x) for x in _parts(v)) for k, v in unclear.items()}
    new = ", ".join(f"charm {v}" if k == "charm" and "charm" not in v.lower() else v for k, v in plain.items())
    told = f"{names[-1].split(':', 1)[0]}: {new}" if _labelled(names) else f"{len(names)} - {new}"
    return "\n".join([await localize_reply(WHICH_ONE, language), told, "",
                      *(names if _labelled(names) else [f"{k}. {'?' if n == '-' else n}" for k, n in enumerate(names, 1)])])
