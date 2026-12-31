"""Products and what each one needs from the customer (name, charm, logo).

Only product names, IDs, SKU and type are kept from the marketplace export files: prices, stock, tax and
shipping are never read into the app. The AI is told only which details to ask for.
"""
from __future__ import annotations

import io
import re
from typing import Dict, Iterable, List, Optional, Tuple

ITEM_ORDER = ["wallet", "purse", "clutch", "passport cover", "leather keychain", "luggage tag", "sunglasses cover",
              "metal keychain", "keychain", "metal pen", "glitter pen", "pen", "diary",
              "bottle", "bracelet", "kada", "rakhi", "chain", "card holder", "belt", "rose", "card", "heart box",
              "plain item"]

# what each item type needs (wallet/purse/clutch/passport/leather keychain take a charm number;
# a metal keychain takes a name and/or a logo image; pens, bracelets, rakhis and chains only a name;
# a card holder takes one name on its plate, no charm (owner, 26 Dec 2026); belts aren't personalised)
NEEDS: Dict[str, Tuple[bool, bool]] = {  # item -> (name, charm)
    "wallet": (True, True), "purse": (True, True), "clutch": (True, True), "passport cover": (True, True),
    "leather keychain": (True, True), "metal keychain": (True, False), "keychain": (True, False),
    "luggage tag": (True, True), "sunglasses cover": (True, True), "bottle": (True, False),
    "pen": (True, False), "metal pen": (True, False), "glitter pen": (True, False), "diary": (True, True),
    "bracelet": (True, False), "kada": (True, False), "rakhi": (True, False), "chain": (True, False),
    "card holder": (True, False), "belt": (False, False),
    "rose": (False, False), "card": (False, False), "heart box": (False, False),  # gifts packed with a set: no name
    "plain item": (False, False),  # sold plain ("Plain Ladies Wallet", "Plain 3 Fold Clutch"): no name, charm or engraving
}

# The shop's product names (as staff call them), each with the item type that decides how it is engraved and
# how many charms it takes. Staff can add more in the dashboard (stored in product_names).
PRODUCT_NAMES: List[Tuple[str, str]] = [
    ("MK Wallet", "wallet"), ("Imported Wallet", "wallet"), ("Texture Wallet", "wallet"), ("Changer Wallet", "wallet"),
    ("Hornbull Wallet", "wallet"), ("Ladies Wallet", "purse"),
    ("3 Fold Clutch", "clutch"), ("4 Fold Clutch", "clutch"), ("Single Fold Clutch", "clutch"), ("Minimal Clutch", "clutch"),
    ("MK Passport Cover", "passport cover"), ("Imported Passport Cover", "passport cover"), ("Glitter Passport Cover", "passport cover"),
    ("Caption Passport Cover", "passport cover"), ("Texture Passport Cover", "passport cover"), ("Croco Passport Cover", "passport cover"),
    ("Diary", "diary"), ("ST Pen", "pen"), ("Glitter Pen", "glitter pen"), ("Metal Pen", "metal pen"),
    ("Leather Keychain", "leather keychain"), ("MK Keychain", "leather keychain"), ("Metal Keychain", "metal keychain"),
    ("House Keychain", "keychain"), ("CA Keychain", "metal keychain"),
    ("Necklace Chain", "chain"), ("Chain Pendant", "chain"), ("Sunglasses Cover", "sunglasses cover"),
    ("Luggage Tag", "luggage tag"), ("Imported Luggage Tag", "luggage tag"), ("Kada", "kada"), ("Rakhi", "rakhi"),
    ("Bracelet", "bracelet"), ("Bottle", "bottle"), ("Belt", "belt"), ("Card Holder", "card holder"),
    ("Rose", "rose"), ("Card", "card"), ("Heart Box", "heart box"),
]
# other spellings staff use: word fixes first, then whole names. Names joined by "/" in the shop's product sheet are one
# product: "Imported Wallet/Premium Wallet/Grain wallet", "Leather Keychain/L keychain/Lkey/Imported keychain", ...
PRODUCT_WORD_FIXES = [(r"gliter|gilter|fliter", "glitter"), (r"ladies single fold", "single fold"), (r"textured", "texture"),
                      (r"lehar", "leher"), (r"spects?|specs", "sunglasses"), (r"keychian|key chain", "keychain"),
                      (r"teddy heart box", "heart box"), (r"greeting card", "card")]
PRODUCT_ALIASES = {
    "wallet": "mk wallet", "mk": "mk wallet", "mkw": "mk wallet",
    "premium wallet": "imported wallet", "grain wallet": "imported wallet", "iw": "imported wallet", "imw": "imported wallet",
    "tw": "texture wallet", "leher wallet": "changer wallet", "leher": "changer wallet", "changer": "changer wallet",
    "hb": "hornbull wallet", "hornbull": "hornbull wallet", "lw": "ladies wallet", "plw": "ladies wallet",
    "clutch": "3 fold clutch", "3 fold": "3 fold clutch", "3fc": "3 fold clutch", "mclutch": "minimal clutch",
    "passport cover": "mk passport cover", "passport": "mk passport cover", "mk passport": "mk passport cover", "pc": "mk passport cover",
    "imported pc": "imported passport cover", "ip": "imported passport cover",
    "pen": "st pen", "stp": "st pen", "st pen": "st pen", "gp": "glitter pen",
    "l keychain": "leather keychain", "lkey": "leather keychain", "imported keychain": "leather keychain", "ik": "leather keychain",
    "imk": "leather keychain", "alpha keychain": "leather keychain", "alpha": "leather keychain",
    "mkey": "metal keychain", "mkeychain": "metal keychain", "keychain": "metal keychain",
    "home keychain": "house keychain", "doctor keychain": "ca keychain", "advoc keychain": "ca keychain",
    "advocate keychain": "ca keychain", "name chain": "necklace chain", "chain": "chain pendant", "cp": "chain pendant",
    "sunglass cover": "sunglasses cover", "sc": "sunglasses cover", "lt": "luggage tag", "ltag": "luggage tag",
    "ilt": "imported luggage tag", "greeting": "card", "card/greeting": "card", "gc": "card", "rf": "rose", "k": "kada",
}


def product_table(extra: Iterable[Tuple[str, str]] = ()) -> Dict[str, Tuple[str, str]]:
    """lower-case product name -> (name as written, item type)."""
    table = {n.lower(): (n, i) for n, i in PRODUCT_NAMES}
    table.update({n.strip().lower(): (n.strip(), i) for n, i in extra if n.strip() and i in NEEDS})
    return table


def parse_products(text: str, table: Dict[str, Tuple[str, str]]) -> Tuple[List[Tuple[str, int]], List[str]]:
    """'2 MK passport cover', 'Leher Wallet, Metal Keychain & Gliter Pen' -> ([(name, count)], [parts not understood])."""
    found: List[Tuple[str, int]] = []
    unknown: List[str] = []
    for raw in re.split(r"\s*(?:,|&|\+|/|\band\b)\s*", text or ""):
        part = raw.strip(" .-").lower()
        if not part:
            continue
        m = re.match(r"^(\d{1,2})\s*(?:x|nos?\.?|pcs?\.?|pieces?)?\s*(.+)$", part)
        n, part = (int(m.group(1)), m.group(2).strip()) if m and part not in table and not re.match(r"[34]\s*fold|3fc", part) else (1, part)
        part = re.sub(r"\s+", " ", part).strip()
        if part not in table:
            for a, b in PRODUCT_WORD_FIXES:
                part = re.sub(rf"\b{a}\b", b, part)
            part = PRODUCT_ALIASES.get(part, part) if part not in table else part
        if part.endswith("s") and part[:-1] in table:
            part = part[:-1]
        if part in table:
            name = table[part][0]
            for k, (have, c) in enumerate(found):
                if have == name:
                    found[k] = (have, c + n)
                    break
            else:
                found.append((name, n))
        else:
            unknown.append(raw.strip())
    return found, unknown


def products_text(products: List[Tuple[str, int]]) -> str:
    return ", ".join(f"{n} {name}" if n > 1 else name for name, n in products)


def items_from_products(products: List[Tuple[str, int]], table: Dict[str, Tuple[str, str]]) -> str:
    """The item types (with counts) a list of product names holds: the listing's items_fixed."""
    counts: Dict[str, int] = {}
    for name, n in products:
        item = table.get(name.lower(), ("", ""))[1]
        if item:
            counts[item] = counts.get(item, 0) + n
    return ", ".join(f"{counts[i]} {i}" if counts[i] > 1 else i for i in ITEM_ORDER if i in counts)
LOGO_OK = {"metal keychain", "keychain", "leather keychain"}
# Rule (BOT Rule sheet): items with no extra name or charm option. A customer who gives more gets the first one used.
NO_EXTRA = {"pen", "glitter pen", "metal pen", "leather keychain", "bracelet", "kada", "rakhi", "chain", "luggage tag", "card holder"}
COLOUR_CHANGE_OK = {"wallet", "purse", "clutch", "passport cover"}

_RX = [
    ("passport cover", r"pas+\s*por+t"),  # listings also spell it "Passporrt", "Pasport"
    ("clutch", r"clutch"),
    ("purse", r"\bpurse\b|(?:ladies|women'?s?|womens)\b[^|]{0,30}\bwallet|wallet for (?:ladies|women)"),
    ("wallet", r"wallet"),
    ("leather keychain", r"lea?ther\s+key\s*-?\s*(?:chain|ring)|\b(?:mk|alpha|imported)\s+key\s*-?\s*(?:chain|ring)"),
    ("luggage tag", r"luggage|laggauge|bag\s*tag|baggage"),
    ("sunglasses cover", r"(?:sun\s*glass(?:es)?|(?:eye\s*)?glasses|eye\s*glass|goggles?|spectacles?|specs|eye\s*wear)\s*(?:cover|case|pouch|holder)"),
    ("metal keychain", r"(?:metal|steel|metallic|engraved|laser)\b[^|]{0,40}key\s*-?\s*(?:chain|ring)|key\s*-?\s*(?:chain|ring)[^|]{0,40}\b(?:metal|steel|metallic)"),
    ("keychain", r"key\s*-?\s*(?:chain|ring)|keytchain|keyring"),
    ("glitter pen", r"\bglit{1,2}er(?:ed|y)?[\s-]+pens?\b"),
    ("metal pen", r"\bmetal[\s-]+pens?\b"),
    ("pen", r"\bpens?\b"),
    ("diary", r"\b(?:diary|diaries|note\s*books?|journal)\b"),
    ("bottle", r"\bbottles?\b|sipper|flask|tumbler"),
    ("rakhi", r"\brakhis?\b"),  # not "rakhiyega" (please keep)
    ("kada", r"\b(?:kad(?:a|aa|e)|kara|kangan|kangna)\b"),
    ("bracelet", r"bracelet|braclet|bracellet|\bbangles?\b"),
    ("chain", r"neck\s*chain|\bchain\b(?!\s*&)|pendant|locket|necklace"),
    ("card holder", r"card\s*holder"),
    ("belt", r"\bbelt\b"),
]


_SET = re.compile(r"^\s*\[set:\s*([^\]]*)\]", re.I)


def has_set(title: str) -> bool:
    """True when the title is led by the contents the shop checked: '[set: diary] ...'."""
    return bool(_SET.match(title or ""))


_COUNT = re.compile(r"^\s*(\d{1,2})\s*(?:x\s*)?(.+?)\s*$|^\s*(.+?)\s*x\s*(\d{1,2})\s*$", re.I)


def set_entry(text: str) -> Tuple[str, int]:
    """One entry of a checked set: 'passport cover' -> (passport cover, 1); '2 passport cover' / 'passport cover x2' -> 2."""
    m = _COUNT.match(text or "")
    if m:
        item, n = (m.group(2), m.group(1)) if m.group(1) else (m.group(3), m.group(4))
        return item.strip().lower(), max(1, int(n))
    return (text or "").strip().lower(), 1


def product_text(p: Dict[str, str]) -> str:
    """A listing's title, led by the contents the shop checked for it: '[set: wallet, metal keychain, pen] celedhub
    Men ... Wallet (Pack of 3)'. Flipkart combo titles often name only the wallet; the set says what's in the box.
    More than one of an item is written with its count: '[set: 2 passport cover]'."""
    fixed = []
    for raw in (p.get("items_fixed") or "").split(","):
        item, n = set_entry(raw)
        if item in NEEDS:
            fixed.append(f"{n} {item}" if n > 1 else item)
    title = p.get("title") or ""
    return f"[set: {', '.join(fixed)}] {title}" if fixed else title


def set_counts(title: str) -> Dict[str, int]:
    """How many of each item one set holds, from the shop's checked contents ({} when the title has none)."""
    fixed = _SET.match(title or "")
    counts: Dict[str, int] = {}
    for raw in (fixed.group(1).split(",") if fixed else []):
        item, n = set_entry(raw)
        if item in NEEDS:
            counts[item] = counts.get(item, 0) + n
    return counts


KNOWN_NAMES: Dict[str, str] = {}  # names no pattern above reads: items and main categories the team added -> item type
BUILT_IN = frozenset(NEEDS)  # the item types above; the others are the team's own


def items_in(title: str) -> List[str]:
    """Item types a product title names, e.g. 'Wallet, Keychain & Pen Combo' -> [wallet, metal keychain, pen]."""
    fixed = _SET.match(title or "")
    if fixed:  # the shop's checked contents win over the title's words
        return [i for i in ITEM_ORDER if i in set_counts(title)]
    t = (title or "").lower()
    found: List[str] = []
    for item, rx in _RX:
        m = re.search(rx, t)
        if not m:
            continue
        if item in ("keychain", "metal keychain") and any(k in found for k in ("leather keychain", "metal keychain")):
            continue
        if item in ("chain", "card holder") and any(k in found for k in ("clutch", "purse")):
            continue  # a clutch's chain strap / card slots, not a separate item
        if item == "purse" and ("clutch" in found or re.search(
            r"\bwallet\s*/\s*purse\b|\bpurse\s+wallet\s+for\s+men\b|\bmen'?s?\s+purse\s+wallet\b", t
        )):
            continue  # "ladies clutch purse" is one item
        if item in ("pen", "metal pen") and ("glitter pen" in found or "metal pen" in found):
            continue
        if item == "pen" and re.search(r"\bpencils?\b", t) and not re.search(r"\bpens?\b(?!\s*(?:\.\.|…))", t):
            continue  # "10 pencil Personalised Name Pen...": the word Pencils, cut off
        if item == "bracelet" and ("kada" in found or "rakhi" in found):
            continue
        if item == "wallet" and ("purse" in found or "clutch" in found) and not re.search(
                r"wallet\s*(?:&|and|,|\+)\s*(?:ladies\s*|women'?s?\s*|\d-fold\s*)*(?:clutch|purse)"
                r"|(?:clutch|purse)\s*(?:&|and|,|\+)\s*(?:men'?s?\s*)?wallet|\bcombo\b", t):
            continue  # a women's clutch/purse wallet is one item; "wallet & ladies clutch combo" is two
        if item == "chain" and re.search(r"key\s*-?\s*chain", t[max(0, m.start() - 6): m.end() + 1]):
            continue  # the "chain" in "key chain"
        if item == "card holder" and ("wallet" in found or "passport cover" in found):
            continue  # the card slots of a wallet or passport cover, not a separate item
        found.append(item)
    if not found and t.strip() in KNOWN_NAMES:
        return [KNOWN_NAMES[t.strip()]]
    if not found:  # "Customized Name Pencils 10 pcs": an item of the team's own, named in a longer title
        for name in sorted(KNOWN_NAMES, key=len, reverse=True):
            if KNOWN_NAMES[name] not in BUILT_IN and re.search(rf"\b{re.escape(name)}(?:e?s)?\b", t):
                return [KNOWN_NAMES[name]]
    if "keychain" in found and ("wallet" in found or "purse" in found):
        found[found.index("keychain")] = "metal keychain"  # combo keychains are metal unless the title says leather
    return found


# "Rakhi" is also a person's name, and "kara" also means "get it done" ("print kara do"): in a customer's own words they are the
# product only next to words that say so
_RAKHI_ITEM = re.compile(
    r"\brakhis?\s+(?:bracelets?|bands?|set|combo|pack|order|product|item|gift|chahiye|chaiye|chahie|mangwa\w*|(?:pe|par|pr|on)\b(?!\s*\d))"
    r"|\b(?:bracelets?|rudraksh\w*|customi[sz]ed|personali[sz]ed|ordered|product|item|on|on\s+the|the|my|a|ek|silver|golden?)\s+rakhis?\b(?!\s*[-:=])", re.I)
_KARA_DONE = re.compile(
    r"\bkara(?=\s+(?:do|dena|de|den|diya|dia|dijiye|dijiyega|dijie|lo|lena|liya|lijiye|sakt\w+|ke|kar|na|hai|hain|he|h|tha|hua|rah\w+|raha|dunga|dungi|denge)\b)"
    r"|(?<=print )kara\b|(?<=change )kara\b|(?<=order )kara\b|(?<=add )kara\b|(?<=cancel )kara\b|(?<=update )kara\b|(?<=payment )kara\b", re.I)
_FORM_LINE = re.compile(r"^(?:Set \d{1,2}: )?(?!Order ID|Quantity|Photos|Combo of)(.+?) - .+$")


def own_words(text: str) -> str:
    """A customer's message as far as it can name a product: of a filled form only its items, never the names in it ("Diary -
    Name: Rakhi"), and no "Rakhi" that is a person or "kara" that is a verb."""
    out, form = [], False
    for line in (text or "").splitlines():
        form = form or line.strip() == "Order form"
        m = _FORM_LINE.match(line) if form else None
        if m:
            out.append(m.group(1))
            continue
        line = _KARA_DONE.sub(" ", line)
        out.append(line if _RAKHI_ITEM.search(line) else re.sub(r"\brakhis?\b", " ", line, flags=re.I))
    return "\n".join(out)


def needs_for(title: str) -> Dict[str, object]:
    """What the bot must collect for this product. Unknown products keep the old behaviour (name + charm)."""
    items = items_in(title)
    if not items:
        return {"items": [], "name": True, "charm": True, "logo": False, "colour_change": True, "known": False}
    personal = [i for i in items if NEEDS[i][0]]
    return {
        "items": personal if len(personal) > 1 else [],
        "name": bool(personal),
        "charm": any(takes_charm(i) for i in items),
        "logo": any(i in LOGO_OK for i in items),
        "colour_change": any(i in COLOUR_CHANGE_OK for i in items),
        "known": True,
    }


def takes_charm(item: str) -> bool:
    return NEEDS.get(item, (True, True))[1]


# ---------------------------------------------------------------------------
# Marketplace export files -> catalogue rows (names/IDs only)
# ---------------------------------------------------------------------------
def _norm(s: object) -> str:
    return " ".join(str(s or "").split())


def _rows_xlsx(data: bytes) -> List[List[str]]:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    return [[_norm(c) for c in row] for row in ws.iter_rows(values_only=True)]


def _rows_xls(data: bytes) -> List[List[str]]:
    import xlrd
    sh = xlrd.open_workbook(file_contents=data).sheet_by_index(0)
    return [[_norm(v) for v in sh.row_values(r)] for r in range(sh.nrows)]


def _rows_csv(data: bytes) -> List[List[str]]:
    import csv
    text = data.decode("utf-8-sig", errors="ignore")
    return [[_norm(c) for c in row] for row in csv.reader(io.StringIO(text))]


def parse_export(filename: str, data: bytes) -> Tuple[str, List[Dict[str, str]]]:
    """Read a Meesho inventory file or a Flipkart listing file. Returns (marketplace, rows)."""
    name = (filename or "").lower()
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or name.endswith(".xls"):
        rows = _rows_xls(data)
    elif data[:2] == b"PK" or name.endswith(".xlsx"):
        rows = _rows_xlsx(data)
    else:
        rows = _rows_csv(data)
    for h, header in enumerate(rows[:10]):
        cols = {c.strip().upper(): i for i, c in enumerate(header) if c}
        if "PRODUCT NAME" in cols and "PRODUCT ID" in cols:  # Meesho inventory update file
            out = []
            for r in rows[h + 1:]:
                get = lambda k: r[cols[k]] if k in cols and cols[k] < len(r) else ""  # noqa: E731
                pid, title = get("PRODUCT ID"), get("PRODUCT NAME")
                if not pid or not re.fullmatch(r"\d{5,}", pid.split(".")[0]) or not title:
                    continue  # the description row under the header, blanks
                out.append({"product_id": pid.split(".")[0], "sku": get("STYLE ID"), "title": title[:300],
                            "group": get("CATALOG NAME")[:200], "active": True})
            return "meesho", out
        if "PRODUCT TITLE" in cols and "SELLER SKU ID" in cols:  # Flipkart listing file
            out = []
            for r in rows[h + 1:]:
                get = lambda k: r[cols[k]] if k in cols and cols[k] < len(r) else ""  # noqa: E731
                title, sku = get("PRODUCT TITLE"), get("SELLER SKU ID")
                status = get("LISTING STATUS").upper()
                if not title or title.lower().startswith("title of your product"):
                    continue
                out.append({"product_id": get("LISTING ID") or get("FLIPKART SERIAL NUMBER") or sku, "sku": sku,
                            "title": title[:300], "group": get("SUB-CATEGORY")[:200],
                            "active": status in ("", "ACTIVE")})
            return "flipkart", out
    raise ValueError("This doesn't look like a Meesho inventory file or a Flipkart listing file.")


_STOP = {"for", "with", "and", "the", "of", "men", "women", "&", "|", "-", "customised", "customized", "personalised",
         "personalized", "custom", "name", "new", "latest", "trendy", "stylish", "premium", "gift"}


def _tokens(s: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if w not in _STOP and len(w) > 1}


def sku_match(sku: str, products: Iterable[Dict[str, str]], marketplace: str) -> Optional[Dict[str, str]]:
    key = _norm(sku).casefold()
    hits = [p for p in products if key and _norm(p.get("sku")).casefold() == key
            and p.get("marketplace", marketplace) == marketplace]
    signatures = {tuple(items_in(product_text(p))) for p in hits}
    return hits[0] if len(signatures) == 1 else None


def _title_key(title: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", (title or "").casefold()))


def best_match(title: str, products: Iterable[Dict[str, str]]) -> Optional[Dict[str, str]]:
    """The catalogue product a (possibly cut-off) screenshot title refers to, if one fits well."""
    best, score = _ranked(title, products)
    signatures = {tuple(items_in(product_text(p))) for p in best}
    return best[0] if score >= 0.6 and len(signatures) == 1 else None


def set_choices(title: str, products: Iterable[Dict[str, str]]) -> List[List[str]]:
    """A cut-off screenshot title that starts like several listings holding different sets ("celedhub Men Casual,
    Trendy..." is a wallet + pen and a wallet + pen + keychain): the sets to ask the customer about, else []."""
    best, score = _ranked(title, products, penalise=False)  # a single wallet is one of the choices too
    sets: List[List[str]] = []
    for p in best:
        items = items_in(product_text(p))
        if items and items not in sets:
            sets.append(items)
    return sets if score >= 1.6 and 2 <= len(sets) <= 4 else []  # 1.6: the listings begin with the screenshot's words


def _ranked(title: str, products: Iterable[Dict[str, str]], penalise: bool = True) -> Tuple[List[Dict[str, str]], float]:
    products = list(products)
    title_key = _title_key(title)
    if not title_key:
        return [], 0.0
    exact = [p for p in products if _title_key(p["title"]) == title_key]
    if exact:  # Flipkart reuses one title for different sets: all of them, so the bot asks which one
        return exact, 9.0
    want = _tokens(title)
    if len(want) < 2:
        return [], 0.0
    # A screenshot shows the start of the real title, cut off ("Customised Glitered Pen with Na..."): a listing that
    # begins with the same words wins over one that only shares words ("...wallet & Glitered Pen..." is a combo).
    words = re.findall(r"[a-z0-9]+", (title or "").lower().replace("...", " ").replace("…", " "))
    if len(words) > 2 and not (title or "").rstrip().endswith((".", "…")):
        start = " ".join(words)
    else:
        start = " ".join(words[:-1])  # the last word may be cut ("Na")
    want_items = set(items_in(title))
    best, score = [], 0.0
    for p in products:
        have = _tokens(p["title"])
        if not have:
            continue
        s = len(want & have) / len(want)
        if s < 0.6:
            continue
        flat = " ".join(re.findall(r"[a-z0-9]+", p["title"].lower()))
        if len(start) >= 8 and flat.startswith(start):
            s += 1.0
        have_items = set(items_in(product_text(p)))
        if "diary" in want_items and "diary" not in have_items:
            continue
        if penalise and want_items and have_items - want_items:
            s -= 0.25  # the listing adds items the screenshot doesn't show
        if s > score:
            best, score = [p], s
        elif s == score:
            best.append(p)
    return best, score


def answer_facts(text: str, products: Iterable[Dict[str, str]]) -> Dict[str, object]:
    """Find facts relevant to a question without treating a broad type as an exact product."""
    key = _title_key(text)
    items = set(items_in(text))
    if not key:
        return {}
    candidates = []
    listed_items = set()
    for row in products:
        title = row["title"]
        sku = _title_key(row.get("sku", ""))
        title_key = _title_key(title)
        types = set(items_in(title))
        listed_items.update(items & types)
        # Multiple variants with the same exact title describe the same product.
        if (len(title_key) >= 20 and f" {title_key} " in f" {key} ") or (
            len(sku) >= 5 and not sku.isdecimal() and f" {sku} " in f" {key} "
        ):
            candidates.append(title)
    distinct = list(dict.fromkeys(candidates))
    facts: Dict[str, object] = {}
    if listed_items:
        facts["catalogue_item_types"] = sorted(listed_items)
    if len(distinct) == 1:
        facts["exact_listing_title"] = distinct[0][:250]
        facts["exact_listing_items"] = items_in(distinct[0])
    return facts


# The shop's name for an item when the listing has no product names saved ("pen" -> "ST Pen")
DEFAULT_PRODUCT = {"wallet": "Wallet", "purse": "Ladies Wallet", "clutch": "Clutch", "passport cover": "Passport Cover",
                   "diary": "Diary", "pen": "ST Pen", "glitter pen": "Glitter Pen", "metal pen": "Metal Pen",
                   "leather keychain": "Leather Keychain", "metal keychain": "Metal Keychain", "keychain": "House Keychain",
                   "chain": "Chain Pendant", "sunglasses cover": "Sunglasses Cover", "luggage tag": "Luggage Tag",
                   "kada": "Kada", "rakhi": "Rakhi", "bracelet": "Bracelet", "bottle": "Bottle", "belt": "Belt",
                   "card holder": "Card Holder", "rose": "Rose", "card": "Card", "heart box": "Heart Box"}
# a word in the listing title that says which product of the item it is
_TITLE_PRODUCT = [(r"\bimported\b|\bpremium\b|\bgrain\b", "Imported"), (r"\btextur", "Texture"), (r"\bcroco", "Croco"),
                  (r"\bgli?tt?er\b|\bgliter\b", "Glitter"), (r"\bcaption\b", "Caption"), (r"\bhorn\s*bull\b", "Hornbull"),
                  (r"\bleh[ae]r\b|\bchanger\b", "Changer"), (r"\b3\s*fold\b", "3 Fold"), (r"\b4\s*fold\b", "4 Fold"),
                  (r"\bminimal\b", "Minimal"), (r"\bdoctor\b|\bca\b|\badvocate\b", "CA")]


def default_product_name(item: str, title: str, table: Dict[str, Tuple[str, str]], sku: str = "") -> str:
    """The product a listing most likely is: a product name written in the title ("Premium Mk Wallet" -> MK Wallet),
    else a word naming the type in the title or SKU ("imported" -> Imported Passport Cover), else the item's usual name.
    SKU codes (HB, LW, MK...) are not used: the shop's own corrections show they mean different things."""
    low = re.sub(r"[\s_\-]+", " ", (title or "").lower())
    mine = sorted((name for name, it in table.values() if it == item), key=len, reverse=True)
    for name in mine:
        if " " in name and re.search(rf"\b{re.escape(name.lower())}\b", low):
            return name
    words = low + " " + " ".join(re.findall(r"[a-z]+", (sku or "").lower()))
    for rx, word in _TITLE_PRODUCT:
        if re.search(rx, words):
            hit = next((name for name in mine if name.lower().startswith(word.lower() + " ")), "")
            if hit:
                return hit
    return DEFAULT_PRODUCT.get(item, item.title() if item else "Product")
