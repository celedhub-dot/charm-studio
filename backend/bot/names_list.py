"""Reading the customer's list of names for an order of several pieces: numbered lines ("7 - Asha"), lines with the item
("Diary - Asha") or only the names, one per line. Each name goes to its own piece. A list that can't be told apart for
certain is never guessed: the AI reads it with the whole chat."""
import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

import catalogue as cat
import order_names

OK_RE = re.compile(r"\s*(?:ok+|okay|yes|ha+n?|haa+|ji|done|correct|right|thanks?|thank\s*you|👍)[\s.!🙏👍]*", re.I)
# Said about the order, never a name: "Sab theek hai", "nothing is missing", "photo bhej diya". The bot reads
# such a line like any other message, so a name in it ("Asha likhna hai") is still found.
TALK_RE = re.compile(
    r"\b(?:hai|hain|nahi+n?|nhi|kya|kyu+n?|kab|kabtak|chahiye|chaiye|chahie|likhna|likhwana|likhdo|banana|banani|already|theek|thik|galat|please|plz|pls)\b"
    r"|\bmissing\b(?!\s+(?:you|u|my)\b)"
    r"|\b(?:kar|de|laga|likh|bhej|bana|bata|bhar|daal|dal)\s*(?:dena|do|diya|di|dijiye|dijiyega|de)\b"
    r"|\b(?:sab|sabhi|all|everything|details?)\s+(?:is\s+|are\s+)?(?:ok|okay|sahi|shi|correct|right|fine|done|same)\b"
    r"|\bsahi\s+(?:h|he|hi|hei)\b|\b(?:sent|given|filled|shared)\s+(?:above|before|you|it)\b"
    r"|^\W*(?:no|nope|na|sahi|sab|same|hello|hii*|hey|welcome|sir|madam|mam|bhai|bhaiya|ji|wait)(?:\s+(?:sir|ji|bhai|madam|mam))?\W*$", re.I)
# "Charm No - 3", "Name: Asha": a line that says itself what it is
LABELLED_RE = re.compile(r"\s*(?:charm|logo|name|naam)\s*(?:(?:no|number|num)\b\.?|#)?\s*(?:[:=\-–]|\d)", re.I)
NAME_PART_RE = re.compile(r"^\s*(?:(?:customer|print|printed)\s+)?(?:name|naam)\s*(?:(?:to|for)\s+print\s*)?(?:[:=\-–]+\s*|is\s+)", re.I)
SAMPLE_NAME_RE = re.compile(r"(?:your\s+name|name|charm(?:\s*(?:no|number))?\.?|[\s,?|&-]|and)+", re.I)  # our example, left as it was
# Other details, and lines of our own message sent back: never a name
OTHER_PART_RE = re.compile(r"\s*(?:(?:colou?r|rang|qty|quantity|order\s*(?:id|no|number)|product|platform)\s*[:=\-–.]"
                           r"|hi! we are preparing your order|please send the missing details|you can send (?:letters|one name)"
                           r"|\d+ names? (?:is|are) missing|\(and so on"
                           r"|you sent more than your set|thank you! your (?:order )?details)", re.I)

_NUMBERED_RE = re.compile(r"\s*\(?\s*(?:(?:no|number|name|piece|keychain)\b\.?\s*)?#?(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:name|piece|keychain)?\s*"
                          r"(?:[.):=]+|[-–—]+>?)[\s.:\-–—]*(\S.*)$", re.I)
_COUNTED_RE = re.compile(r"\s*(\d{1,2})\s+(\D.*)$")  # "7 Asha": a number only when every line starts with the next one
_NEXT_NUMBER_RE = re.compile(r"[\s,;|]+(?=\(?\d{1,2}\s*[.):=\-–—]\s*\D)")  # "7. Asha 8. Ravi" on one line
SIDED_RE = re.compile(r"\s*(front|back)\s*(?:side)?\s*(?:name)?\s*[:=\-–—]+\s*(\S.*)$", re.I)
_SET_RE = re.compile(r"\bset\s*(?:no\.?\s*)?(\d{1,2})\b|\b(\d{1,2})(?:st|nd|rd|th)?\s+set\b", re.I)
_PIECES_RE = re.compile(r"\b\d{1,2}\s*(?:pcs?|pieces?|nos|times|x)\b|\bx\s*\d{1,2}\b", re.I)  # "Asha - 2 pieces"
_SIDE_WORDS = {"front": "front", "aage": "front", "back": "back", "backside": "back", "peeche": "back", "piche": "back", "pichhe": "back"}
_HEADING_WORDS = set("and aur now ab the for of on side sides name names naam text print printing pe par me mein ka ki ke wala wale "
                     "wali is are below these this ye yeh all list rest remaining baki missing keychain keychains key chain "
                     "piece pieces please pls sir mam hi hello".split())


def _words(line: str) -> List[str]:
    return re.findall(r"[^\W_]+", line.lower())


def _heading(line: str) -> Optional[str]:
    """"And Back side" above a list says which side the names are for: "back". "These names" says nothing: "". None: not a
    heading, so it holds a name."""
    words = _words(line)
    said = {_SIDE_WORDS[w] for w in words if w in _SIDE_WORDS}
    if not words or len(said) > 1 or not all(w in _SIDE_WORDS or w in _HEADING_WORDS for w in words):
        return None
    return said.pop() if said else ""


def _lines(said: str) -> List[str]:
    """The message's lines; one line holding a numbered list is cut at its numbers."""
    out: List[str] = []
    for line in (said or "").splitlines():
        parts = [p for p in _NEXT_NUMBER_RE.split(line) if p.strip()]
        found = [_NUMBERED_RE.match(p) for p in parts]
        first = int(found[0].group(1)) if found and found[0] else 0
        counted = first and all(m and int(m.group(1)) == first + k for k, m in enumerate(found))
        out += parts if len(parts) > 1 and counted else [line]
    return [ln.strip() for ln in out if ln.strip()]


def _for_item(line: str, entries: List[Dict[str, Any]]) -> Optional[Tuple[str, int, str]]:
    """"Diary (Set 4) - Asha" -> ("diary", 4, "Asha"); "Set 4: Asha" -> ("", 4, "Asha"). None: the line names no item."""
    m = re.match(r"(.{1,40}?)\s*(?:[:=\-–]|\s(?:pe|pr|par|per|on|ke\s+liye)\s)\s*(.+)$", line, re.I)
    if not m:
        return None
    of_set = _SET_RE.search(m.group(1))
    word = _SET_RE.sub("", m.group(1)).strip(" ()-").lower()
    kinds = cat.items_in(word) if word else []
    item = next((e["item"] for e in entries if any(order_names.same_item(i, e["item"]) for i in kinds)
                 or (len(word) >= 3 and word in e["label"].lower())), "")
    if not item and (word or not of_set):
        return None
    return item, int(of_set.group(1) or of_set.group(2)) if of_set else 0, m.group(2)


def _without_label(text: str, entries: List[Dict[str, Any]]) -> str:
    """"House Keychain - Name: Asha ✅" (a line of our own message) -> "Name: Asha"."""
    text = re.sub(r"[\s✅]+$", "", text)
    for label in {e["label"] for e in entries}:
        m = re.match(re.escape(label) + r"(?:\s*\(\d+ pieces\))?\s*[:=\-–]\s*(.+)$", text, re.I)
        if m:
            return m.group(1)
    return text


def sides_of(text: str) -> Dict[str, str]:
    """What the customer wrote for one piece: {"text": "Asha", ...}, or its front and back when they say which side."""
    bare = NAME_PART_RE.sub("", text)
    both, half = order_names.front_back(bare), SIDED_RE.match(bare)
    if both:
        return {"text": "", "front": both[0], "back": both[1]}
    if half:
        return {"text": "", "front": "", "back": "", half.group(1).lower(): half.group(2).strip()}
    return {"text": text.strip(), "front": "", "back": ""}


def _given(said: str, entries: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    """Each name of the message in order: {"n": 7, "item": "", "set": 0, "text": "Asha", "front": "", "back": ""}.
    None when a line can't be placed (a charm without a name, "2 pieces of Asha")."""
    lines = [ln for ln in _lines(said) if not OTHER_PART_RE.match(ln) and not OK_RE.fullmatch(ln)]
    lines = [ln for ln in lines if not TALK_RE.search(ln) or LABELLED_RE.match(ln) or SIDED_RE.match(ln) or _NUMBERED_RE.match(ln) or _for_item(ln, entries)]
    counted = [_COUNTED_RE.match(ln) for ln in lines]
    counted = len(lines) > 1 and all(m and int(m.group(1)) == int(counted[0].group(1)) + k for k, m in enumerate(counted))
    fronts = sum(1 for ln in lines if (m := SIDED_RE.match(ln)) and m.group(1).lower() == "front")
    out: List[Dict[str, Any]] = []
    common = {"front": "", "back": ""}  # "Front side: Happy Home" once, above the list: for every piece
    side, charms = "", 0
    for line in lines:
        head = _heading(line)
        if head is not None:
            side = head or side
            continue
        one = {"n": 0, "item": "", "set": 0, "text": "", "front": "", "back": "", "side": side}
        m = _NUMBERED_RE.match(line) or (_COUNTED_RE.match(line) if counted else None)
        named = None if m or LABELLED_RE.match(line) or SIDED_RE.match(line) else _for_item(line, entries)
        if m:
            one["n"], text = int(m.group(1)), m.group(2)
        elif named:
            one["item"], one["set"], text = named
        elif LABELLED_RE.match(line) and not re.match(r"\s*na{1,2}m", line, re.I):  # "Charm no - 5" under a name
            if not out:
                return None
            out[-1]["text"] += f", {line}"
            charms += 1
            continue
        elif "?" in line and "name" not in line.lower():
            continue  # a question among the names
        else:
            text = line
        text = _without_label(text, entries)
        if all(SAMPLE_NAME_RE.fullmatch(x.rsplit(":", 1)[-1].strip() or "?") for x in text.split(",")):
            continue  # "Name: ?" or "your name" in our own message sent back
        one.update(sides_of(text))
        if not (m or named or one["text"]):
            if one["back"] and not one["front"] and out and not out[-1]["back"]:
                out[-1]["back"] = one["back"]  # the line under its front
                continue
            if one["front"] and not one["back"] and fronts == 1 and not out and len(lines) > 2:
                common["front"] = one["front"]
                continue
        out.append(one)
    if charms == 1 and len(out) > 1 and any("charm" in e["need"] for e in entries):
        return None  # one charm under several names: whose it is, or for all, isn't said
    if any(_PIECES_RE.search(g["text"]) for g in out):
        return None
    return _two_lists(out, common)


def _two_lists(given: List[Dict[str, Any]], common: Dict[str, str]) -> Optional[List[Dict[str, Any]]]:
    """A list for the front and one for the back are the two sides of the same pieces; one front above a list of backs is
    every piece's front."""
    for g in given:
        if g["side"] and g["text"]:
            g[g["side"]], g["text"] = g["text"], ""
    backs = [g for g in given if g["side"] == "back"]
    first = [g for g in given if g["side"] != "back"]
    if backs and first:
        name = lambda g: g["front"] or g["text"]  # noqa: E731
        if len(first) == 1 and not first[0]["n"] and len(backs) > 1:
            common = {**common, "front": name(first[0])}
        elif [g["n"] for g in first] == [g["n"] for g in backs]:
            for a, b in zip(first, backs):
                b["front"] = b["front"] or name(a)
        else:
            return None
        given = backs
    for g in given:
        for which, value in common.items():
            if value and not g[which]:
                g[which] = value
                if g["text"]:
                    other = "back" if which == "front" else "front"
                    g[other], g["text"] = g[other] or g["text"], ""
    return given


def read_list(said: str, entries: List[Dict[str, Any]]) -> Optional[Dict[int, List[Dict[str, Any]]]]:
    """Which names go to which entry of the list we sent (several for an entry that stands for several pieces).
    {}: not certain. None: the order has one piece of each item, which is read item by item (parse_detail_reply)."""
    waiting = [k for k, e in enumerate(entries) if "name" in e["need"]]
    several = {entries[k].get("pieces", 1) for k in waiting}
    twice = any(order_names.same_item(a["item"], b["item"]) for k, a in enumerate(entries) for b in entries[:k])
    if not waiting or (several == {1} and not twice):
        return None
    given = _given(said, entries)
    if not given:
        return {}
    if several != {1}:
        return _for_all_pieces(given, entries, waiting, several)
    numbers = [g["n"] for g in given if g["n"]]
    if numbers:
        got = _by_number(given, numbers, entries, waiting)
    elif any(g["item"] or g["set"] for g in given):
        got = _by_item(given, entries, waiting)
    else:
        given = _cut_line(given, {len(waiting), len(_by_set(entries, waiting)), len(entries)})
        return _in_order(given, entries, waiting, everyone=True)
    left_over = [g for g in given if not (g["n"] or g["item"] or g["set"])]
    return got if not left_over or set(waiting) <= set(got) else {}


def _by_set(entries: List[Dict[str, Any]], waiting: List[int]) -> List[List[int]]:
    """The waiting entries set by set: set 4's pen and diary, set 5's pen and diary."""
    sets: Dict[int, List[int]] = {}
    for k in waiting:
        sets.setdefault(entries[k].get("set", 0), []).append(k)
    return [] if 0 in sets else list(sets.values())


def _in_order(given: List[Dict[str, Any]], entries: List[Dict[str, Any]], waiting: List[int],
              everyone: bool = False) -> Dict[int, List[Dict[str, Any]]]:
    """As many names as pieces are missing (or as sets are missing, or as there are pieces at all): one each, in order."""
    for places in ([[k] for k in waiting], _by_set(entries, waiting), [[k] for k in range(len(entries))] if everyone else []):
        if len(places) == len(given):
            return {k: [g] for ks, g in zip(places, given) for k in ks}
    return {}


def _by_number(given: List[Dict[str, Any]], numbers: List[int], entries: List[Dict[str, Any]],
               waiting: List[int]) -> Dict[int, List[Dict[str, Any]]]:
    """The numbers are those of the list we sent, unless the customer counted the missing ones from 1."""
    given = [g for g in given if g["n"]]
    if len(set(numbers)) < len(numbers) or min(numbers) < 1 or max(numbers) > len(entries):
        return {}  # a number twice, or one that isn't in the list: never on another piece
    mine = {n - 1: [g] for n, g in zip(numbers, given)}
    changed = [k for k, (g,) in mine.items() if k not in waiting and not _same(g, entries[k]["name"])]
    if not changed or len(numbers) == 1 or set(waiting) <= set(mine):
        return mine
    sets = {entries[k].get("set", 0): [] for k in waiting}
    if not set(mine) & set(waiting) and set(numbers) <= set(sets):  # "4 - Asha, 5 - Ravi" when sets 4 and 5 are missing
        return {k: [g] for g in given for k in waiting if entries[k]["set"] == g["n"]}
    if numbers == list(range(1, len(numbers) + 1)):
        return _in_order(given, entries, waiting)
    return mine


def _same(g: Dict[str, Any], saved: str) -> bool:
    """The name we already have, sent back to us (or one side of it)."""
    clean = lambda x: " ".join(_words(re.sub(r"^\s*name\s*[:\-]", "", x or "", flags=re.I)))  # noqa: E731
    said = [clean(x) for x in (g["text"], g["front"], g["back"]) if x]
    have = {clean(x) for x in (saved, *(order_names.front_back(saved) or ()))}
    return all(x in have or x.endswith(clean(saved)) for x in said)


def _by_item(given: List[Dict[str, Any]], entries: List[Dict[str, Any]], waiting: List[int]) -> Dict[int, List[Dict[str, Any]]]:
    """"Diary - Asha, Diary - Ravi": the missing diaries one after another; "Set 4 - Asha": every item of set 4."""
    got: Dict[int, List[Dict[str, Any]]] = {}
    for g in given:
        if not g["item"] and not g["set"]:
            continue
        fits = [k for k, e in enumerate(entries) if (not g["item"] or order_names.same_item(g["item"], e["item"]))
                and (not g["set"] or e.get("set") == g["set"]) and k not in got]
        free = [k for k in fits if k in waiting]
        ks = free if g["set"] and not g["item"] else free[:1] or (fits if len(fits) == 1 else [])
        if not ks:
            return {}
        got.update({k: [g] for k in ks})
    return got


def _cut_line(given: List[Dict[str, Any]], counts: set) -> List[Dict[str, Any]]:
    """"Asha, Ravi, Neha and Tina" on one line, when that is exactly as many names as we wait for."""
    if len(given) != 1 or not given[0]["text"]:
        return given
    parts = [p.strip() for p in re.split(r"[,;|]", given[0]["text"]) if p.strip()]
    last = re.split(r"\s+(?:and|aur|&)\s+", parts[-1], flags=re.I)
    for names in (parts, parts[:-1] + last):
        if len(names) > 1 and len(names) in counts:
            return [{**given[0], "text": x} for x in names]
    return given


def _for_all_pieces(given: List[Dict[str, Any]], entries: List[Dict[str, Any]], waiting: List[int],
                    several: set) -> Dict[int, List[Dict[str, Any]]]:
    """No name yet for any of an item's pieces: one name is for all of them, else a name for each."""
    many = several.pop() if len(several) == 1 else 0
    numbers = [g["n"] for g in given]
    if any(g["item"] or g["set"] for g in given):
        return _by_item(given, entries, waiting) if len(given) <= len(waiting) else {}
    given = _cut_line(given, {many})
    if many and len(given) == many and (not any(numbers) or numbers == list(range(1, many + 1))):
        return {k: given for k in waiting}
    if any(numbers):
        mine = {g["n"] - 1: [g] for g in given}
        return mine if all(numbers) and len(mine) == len(given) and set(mine) <= set(waiting) else {}
    return {waiting[0]: given} if len(given) == len(waiting) == 1 else {}


def shared_side(entries: List[Dict[str, Any]], item: str) -> Tuple[str, str]:
    """The side that is the same on all pieces: ("Happy Home", "") when only their back names differ."""
    both = [b for b in (order_names.front_back(e["name"]) for e in entries if order_names.same_item(e["item"], item)) if b]
    fronts, backs = {b[0].casefold() for b in both}, {b[1].casefold() for b in both}
    return (both[0][0] if len(fronts) == 1 < len(backs) else "", both[0][1] if len(backs) == 1 < len(fronts) else "")


def with_sides(g: Dict[str, Any], saved: str, shared: Tuple[str, str]) -> Optional[str]:
    """The piece's whole name after the answer: the side the customer didn't write stays. None: which side isn't clear."""
    front, back, text = g["front"], g["back"], g["text"]
    have = order_names.front_back(saved) or (shared if not saved else (saved, "") if back else ("", ""))
    if text and not any(have):
        return text
    if text:
        if any(_words(text) == _words(x) for x in have if x):
            return saved
        alike = [SequenceMatcher(None, text.casefold(), x.casefold()).ratio() if x else 0 for x in have]
        if shared[0] or (not shared[1] and alike[1] > max(0.6, alike[0])):
            back = text
        elif shared[1] or alike[0] > max(0.6, alike[1]):
            front = text
        else:
            return None
    front, back = front or have[0], back or have[1]
    return f"Front: {front}, Back: {back}" if front and back else front or None
