"""The BOT Rule (owner's sheet, part of the Master Prompt), editable in Settings > Bot setting.

Holds the rule text, the start menu, the order form's categories (names, charms, extras) and free instructions.
The app uses it for: the start menu, the WhatsApp order form, which items take no extra name/charm, how many charms
are included, and extra instructions given to the bot's AI.
"""
import copy
import re
from typing import Any, Dict, List, Tuple

EXTRAS = {
    "paid": "Extra name and charm, Rs 20 each",
    "name": "Extra name, Rs 20 (no extra charm)",
    "none": "No extra name or charm",
    "sides": "Front and back name (back free)",
    "caption": "3 names and charms free on a Caption cover, else Rs 20 each",
}

DEFAULT: Dict[str, Any] = {
    "rule_text": [
        "For customer chat, the bot asks: \"Place Order & share Order ID, Name and Charm (if applicable)\". It also gives "
        "options for the Order ID and other questions: item related, bulk order related and delivery time (tracking is on "
        "the Meesho portal for Meesho customers and the Flipkart portal for Flipkart customers).",
        "If the customer gives the Order ID, the bot records it and shares the product list to choose from by category. "
        "If the customer has not given the Order ID, it asks for it. The list is a drop-down with scroll. Before the list "
        "there are 2 options: 1. Single item, 2. Combo or multiple item set. For a single item the customer picks one "
        "category; for a combo, 2 to 4. After a category is chosen, its name and charm boxes are shown as below.",
        "After all details are filled, the bot tells the customer their customisation details are saved; they will be "
        "checked with the order and the name printed on the product.",
        "If the customer wants to edit, the bot gives the form to edit within the bot reply time, before the label is "
        "filled and downloaded.",
        "If a customer writes again after an order (in an old or new chat, or for a new order), the bot starts with the "
        "Previous order option (the form with their last Order ID) or the New order option.",
        "Every new chat starts with this start message and its options. The bot asks for the Order ID only, never for a "
        "screenshot (a screenshot the customer sends is still read). After every Order ID it sends the form; names and "
        "charms the customer already typed are filled in the form and can be changed there. The charm chart is in the form.",
        "Other queries: the customer fills the Query form (8 topics); the bot settles it or it goes to the team.",
    ],
    "menu_on": True,
    "menu_text": "Hi! 😊 Please place your order on {platform} and share your Order ID, the name to print and the charm "
                 "number (if applicable). You can also choose an option below.",
    "returning_text": "Welcome back! 😊 Is this about your previous order or a new order? Please choose an option below.",
    "menu_button": "Choose an option",
    "menu": [
        {"id": "order", "title": "Share Order ID", "reply": "Please tap Fill details and enter your Order ID. You'll find it in the {platform} app under My Orders."},
        {"id": "previous", "title": "Previous order", "reply": "Here is your previous order. Tap Fill details to check or change the name and charm."},
        {"id": "new", "title": "New order", "reply": "Please tap Fill details and enter your new Order ID. You'll find it in the {platform} app under My Orders."},
        {"id": "bulk", "title": "Bulk order", "reply": "Please share the item, the quantity and the names you need. Our team will reply soon."},
        {"id": "delivery", "title": "Delivery time", "reply": "You can track your parcel in the {platform} app: open My Orders and tap your order."},
        {"id": "other", "title": "Other queries", "reply": "Please choose what your query is about."},
    ],
    "ask_order_id": "Please share your Order ID. You'll find it in the {platform} app under My Orders.",
    "queries": [
        {"id": "item", "title": "Item question"},
        {"id": "missing", "title": "Missing item"},
        {"id": "damaged", "title": "Damaged or wrong item"},
        {"id": "return", "title": "Return or refund"},
        {"id": "price", "title": "Price or offer"},
        {"id": "design", "title": "Design help"},
        {"id": "other", "title": "Something else"},
    ],
    "query_button": "Choose a query",
    "query_ask": "Please type your query. Our team will reply here soon.",
    "query_done": "Thank you! We've shared your query with our team. Someone will reply here soon.",
    "form_on": True,
    # Owner (18 Dec 2026): once an order's details are saved, buttons to follow the shop's Instagram and Facebook pages
    "follow_on": True,
    "follow_text": "Follow us for new designs and offers 😊",
    "instagram_url": "https://www.instagram.com/celedhub/",
    "facebook_url": "https://www.facebook.com/celedhub",
    # which page each marketplace's numbers show (owner, 25 Dec 2026: every customer gets both)
    "follow_meesho": "both",
    "follow_flipkart": "both",
    "form_text": "Thank you! Please tap Fill details to choose a single item or a combo and fill the name and charm.",
    "form_saved_text": "Your details are saved. Tap Fill details to check them or make a change.",
    "saved_text": "Your customisation details are saved. They will be checked with your order and the name will be printed on your product.",
    "categories": [
        {"title": "Wallet", "description": "Purse, mens wallet", "items": "MK Wallet, Imported Wallet, Premium Wallet, Grain Wallet, Texture Wallet, Changer Wallet, Leher Wallet, Hornbull Wallet", "names": 1, "charms": 1, "extras": "paid", "colour": True, "colours": "MK Wallet: Black, Blue, Brown, Tan, Green, Red, Grey\nImported Wallet / Premium Wallet / Grain Wallet: Black, Blue, Brown, Tan, Grey, Red\nTexture Wallet: Black, Brown, Tan, Blue\nChanger Wallet: Black, Blue, Tan, Brown, Red, Green\nLeher Wallet: Black, Blue, Tan, Brown, Red, Green\nHornbull Wallet: Black, Blue, White, Green", "remarks": "Give add name and charm option: extra name Rs 20, extra charm Rs 20."},
        {"title": "Passport cover", "description": "Passport holder", "items": "Imported Passport Cover, MK Passport Cover, Glitter Passport Cover, Caption Passport Cover, Texture Passport Cover, Croco Passport Cover", "names": 1, "charms": 2, "extras": "caption", "colour": True, "colours": "Imported Passport Cover: Greenish, Red, Tan, Brown, Grey, Peach, Pink, Black, Sky Blue, Dark Green, Dark Brown, Lavender/Light Purple, Maroon, Navy Blue\nMK Passport Cover: Black, Blue, Brown, Tan, Green, Red, Grey\nGlitter Passport Cover: Peach, Black, Silver\nCaption Passport Cover: Greenish, Red, Tan, Brown, Grey, Peach, Pink, Black, Sky Blue, Dark Green, Dark Brown, Lavender/Light Purple, Maroon, Navy Blue\nTexture Passport Cover: Black, Brown, Tan, Blue\nCroco Passport Cover: Black, Brown, Tan, Blue", "remarks": "3 names and charms: ask if it is a Caption passport cover. Yes: all 3 free. No: Rs 20 each for the extra name and charm."},
        {"title": "Pen", "description": "ST, glitter, designer", "items": "ST Pen, Pen, Glitter Pen, Designer Pen, Top Silver Pen", "names": 1, "charms": 0, "extras": "none", "colour": False, "colours": "", "remarks": "No extra name option."},
        {"title": "Diary", "description": "", "items": "Diary", "names": 1, "charms": 1, "extras": "paid", "colour": True, "colours": "Diary: White, Black, Blue, Red", "remarks": "Give add name and charm option: extra name Rs 20, extra charm Rs 20."},
        {"title": "Ladies wallet", "description": "Clutch", "items": "Plain 3 Fold Clutch, Plain Ladies Wallet, 2 Fold Clutch, 3 Fold Clutch, Ladies Wallet, Minimal Clutch, Plain Minimal Clutch", "names": 1, "charms": 1, "extras": "paid", "colour": True, "colours": "2 Fold Clutch / 3 Fold Clutch / Ladies Wallet / Minimal Clutch: Black, Brown, Tan, Blue\nPlain 3 Fold Clutch / Plain Ladies Wallet / Plain Minimal Clutch: Not required", "remarks": "Give add name and charm option: extra name Rs 20, extra charm Rs 20."},
        {"title": "Metal keychain", "description": "House, CA, doctor", "items": "Metal Keychain, House Keychain, Home Keychain, CA Keychain, Doctor Keychain, Advocate Keychain", "names": 1, "charms": 0, "extras": "sides", "colour": False, "colours": "", "remarks": "Front and back name if they want, otherwise one name."},
        {"title": "Leather keychain", "description": "MK, imported, alpha", "items": "MK Keychain, Imported Keychain, Alpha Keychain", "names": 1, "charms": 1, "extras": "none", "colour": True, "colours": "MK Keychain: Black, Blue, Brown, Tan, Green, Red, Grey\nImported Keychain: Greenish, Red, Tan, Brown, Grey, Peach, Pink, Black, Sky Blue, Dark Green, Dark Brown, Lavender/Light Purple, Maroon, Navy Blue\nAlpha Keychain: Black, Brown, Tan, Blue, Red", "remarks": "No extra name and charm option."},
        {"title": "Bracelet", "description": "Rakhi, kada", "items": "Rakhi, Bracelet, Silver Kada, Golden Kada", "names": 1, "charms": 0, "extras": "none", "colour": False, "colours": "Rakhi: Not required\nBracelet: Silver, Black, Gold\nSilver Kada: Silver\nGolden Kada: Gold", "remarks": "No extra name and charm option."},
        {"title": "Sunglasses cover", "description": "Specs cover", "items": "Sunglasses Cover, Specs Cover", "names": 1, "charms": 1, "extras": "paid", "colour": True, "colours": "Sunglasses Cover / Specs Cover: Black, Blue, Brown, Tan, Green, Red, Grey", "remarks": "Give add name and charm option: extra name Rs 20, extra charm Rs 20."},
        {"title": "Necklace chain", "description": "Name chain", "items": "Necklace Chain, Name Chain", "names": 1, "charms": 0, "extras": "none", "colour": False, "colours": "", "remarks": "No extra name and charm option."},
        {"title": "Luggage tag", "description": "", "items": "Luggage Tag", "names": 1, "charms": 1, "extras": "none", "colour": True, "colours": "Luggage Tag: Greenish, Red, Tan, Brown, Grey, Peach, Pink, Black, Sky Blue, Dark Green, Dark Brown, Lavender/Light Purple, Maroon, Navy Blue", "remarks": "No extra name and charm option."},
        {"title": "Card holder", "description": "ATM card holder", "items": "Card Holder", "names": 1, "charms": 0, "extras": "none", "colour": True, "colours": "Card Holder: Black, Blue, Brown, Green, Grey, Red", "remarks": "No extra name and charm option."},
        {"title": "Belt", "description": "", "items": "Belt", "names": 0, "charms": 0, "extras": "none", "colour": False, "colours": "Belt: Black, Brown, Tan", "remarks": "No extra name and charm option."},
        {"title": "Rose", "description": "", "items": "Rose", "names": 0, "charms": 0, "extras": "none", "colour": False, "colours": "", "remarks": "No extra name and charm option."},
        {"title": "Card", "description": "", "items": "Card", "names": 0, "charms": 0, "extras": "none", "colour": False, "colours": "", "remarks": "No extra name and charm option."},
        {"title": "Heart Box", "description": "", "items": "Heart Box", "names": 0, "charms": 0, "extras": "none", "colour": False, "colours": "", "remarks": "No extra name and charm option."},
    ],
    "instructions": "",
}

FOLLOW_CHOICES = {"instagram": "Instagram", "facebook": "Facebook", "both": "Instagram and Facebook", "none": "No button"}


def _text(v: Any, limit: int) -> str:
    return str(v or "").strip()[:limit]


def _one_line(v: Any, limit: int) -> str:
    return " ".join(str(v or "").split())[:limit]


def clean(rule: Dict[str, Any]) -> Dict[str, Any]:
    """The rule as saved: checked against WhatsApp's limits. Raises ValueError with a message staff can act on."""
    out = copy.deepcopy(DEFAULT)
    if not isinstance(rule, dict):
        return out
    if isinstance(rule.get("rule_text"), list):
        out["rule_text"] = [t for t in (_text(x, 2000) for x in rule["rule_text"][:30]) if t]
    for key, limit in (("menu_text", 1000), ("returning_text", 1000), ("form_text", 1000), ("saved_text", 1000),
                       ("form_saved_text", 1000), ("ask_order_id", 1000), ("query_ask", 1000), ("query_done", 1000),
                       ("instructions", 6000)):
        if key in rule:
            out[key] = _text(rule[key], limit)
    for key in ("menu_button", "query_button"):
        if key in rule:
            out[key] = _one_line(rule[key], 20) or DEFAULT[key]
    if isinstance(rule.get("queries"), list):
        queries, seen = [], set()
        for i, row in enumerate(rule["queries"]):
            title = _one_line(row.get("title") if isinstance(row, dict) else row, 24)
            if not title:
                continue
            if title.casefold() in {q["title"].casefold() for q in queries}:
                raise ValueError(f"Two queries are called '{title}'.")
            qid = re.sub(r"[^a-z0-9_]", "", str((row.get("id") if isinstance(row, dict) else "") or "").lower())[:30] or f"q{i + 1}"
            while qid in seen:
                qid += "x"
            seen.add(qid)
            queries.append({"id": qid, "title": title})
        if len(queries) > 10:
            raise ValueError("WhatsApp shows at most 10 query options.")
        out["queries"] = queries
    for key in ("instagram_url", "facebook_url"):
        if key in rule:
            url = _one_line(rule[key], 300)
            if url and not re.match(r"https://", url):
                raise ValueError("Instagram and Facebook links must start with https://")
            out[key] = url
    for key in ("follow_meesho", "follow_flipkart"):
        if key in rule:
            out[key] = rule[key] if rule[key] in FOLLOW_CHOICES else DEFAULT[key]
    if "follow_text" in rule:
        out["follow_text"] = _text(rule["follow_text"], 900)
    for key in ("menu_on", "form_on", "follow_on"):
        if key in rule:
            out[key] = bool(rule[key])
    if isinstance(rule.get("menu"), list):
        menu, seen = [], set()
        for i, row in enumerate(rule["menu"]):
            if not isinstance(row, dict):
                continue
            title = _one_line(row.get("title"), 24)
            if not title:
                continue
            rid = re.sub(r"[^a-z0-9_]", "", str(row.get("id") or "").lower())[:30] or f"opt{i + 1}"
            while rid in seen:
                rid += "x"
            seen.add(rid)
            if title.casefold() in {m["title"].casefold() for m in menu}:
                raise ValueError(f"Two menu options are called '{title}'.")
            menu.append({"id": rid, "title": title, "reply": _text(row.get("reply"), 1000)})
        if len(menu) > 10:
            raise ValueError("WhatsApp shows at most 10 menu options.")
        out["menu"] = menu
    if isinstance(rule.get("categories"), list):
        cats, titles = [], set()
        for row in rule["categories"]:
            if not isinstance(row, dict):
                continue
            title = _one_line(row.get("title"), 30)
            if not title:
                continue
            if title.casefold() in titles:
                raise ValueError(f"Two categories are called '{title}'.")
            titles.add(title.casefold())
            try:
                names = max(0, min(3, int(row.get("names") or 0)))
                charms = max(0, min(3, int(row.get("charms") or 0)))
            except (TypeError, ValueError):
                raise ValueError(f"'{title}': names and charms must be numbers (0 to 3).") from None
            extras = row.get("extras") if row.get("extras") in EXTRAS else "none"
            if extras == "paid" and not charms:
                extras = "name"  # Owner (31 Dec 2026): an item without a charm (Pencil) never offers an extra one
            try:  # Owner (31 Dec 2026): a pencil box holds 10 pencils and takes 1 name; other names on some of them are extra
                pieces = max(0, min(100, int((row.get("pieces") if "pieces" in row else 10 * ("pencil" in title.casefold())) or 0)))
            except (TypeError, ValueError):
                raise ValueError(f"'{title}': the pencils in a box must be a number (0: not a box).") from None
            pieces = pieces if names == 1 and not charms and pieces > 1 else 0
            sheet = next((d for d in DEFAULT["categories"] if d["title"].casefold() == title.casefold()), {})
            colours = row.get("colours") if "colours" in row else sheet.get("colours", "")
            cats.append({"title": title, "description": _one_line(row.get("description"), 20),
                         "items": _one_line(row.get("items"), 600), "names": names, "charms": charms,
                         "extras": extras, "pieces": pieces,
                         "colour": bool(row.get("colour") if "colour" in row else sheet.get("colour", False)),
                         "colours": "\n".join(x for x in (_one_line(ln, 300) for ln in str(colours or "").splitlines()) if x)[:3000],
                         "remarks": _text(row.get("remarks"), 500)})
        if not cats:
            raise ValueError("Keep at least one category.")
        if len(cats) > 19:
            raise ValueError("The form's list shows at most 19 categories.")
        out["categories"] = cats
    return out


def menu_rows(rule: Dict[str, Any], editable: bool, returning: bool) -> List[Dict[str, str]]:
    """The start menu. New customers: Share Order ID. Returning customers: Previous order and New order instead.
    (editable is kept for callers; Previous order handles an order whose label is already made.)"""
    rows = []
    for row in rule.get("menu") or []:
        if row["id"] == "order" and returning:
            continue
        if row["id"] in ("previous", "new", "edit", "query") and not returning:
            continue
        rows.append(row)
    return rows[:10]


QUERY_REASON = {"missing": "order_problem", "damaged": "complaint", "return": "cancellation_refund"}


def box_text(pieces: int) -> str:
    """How the AI writes different names in one box of pencils (box_names)."""
    return (f"One box has {pieces} pencils and takes 1 name, which goes on all of them ('{pieces} pencils' is one box, not a quantity of "
            f"{pieces}). For different names in one box write how many pencils after each name: 'Asha ({pieces // 2} pencils) | Ravi "
            f"({pieces - pieces // 2} pencils)'; a name for the rest gets no number, and when they don't say how many, write only the names.")


def ai_text(rule: Dict[str, Any]) -> str:
    """What the bot's AI is told from the BOT Rule (the app itself sends the menu and the form)."""
    lines = ["Shop's BOT Rule (the app sends the start menu and the order form itself; use this for your replies):"]
    lines += [f"- {t}" for t in rule.get("rule_text") or []]
    lines.append("- Never ask the customer for a screenshot; ask for the Order ID (a screenshot they send is still read).")
    for c in rule.get("categories") or []:
        box = box_text(c["pieces"]) + " " if c.get("pieces") else ""
        lines.append(f"- {c['title']}: {c['names']} name, {c['charms']} charm included. {box}{EXTRAS.get(c['extras'], '')}. "
                     f"{c.get('remarks') or ''}".strip())
    if (rule.get("instructions") or "").strip():
        lines.append("Owner's extra instructions: " + rule["instructions"].strip())
    return "\n".join(lines)


def _kinds(rule: Dict[str, Any], items_in) -> List[Tuple[Dict[str, Any], str]]:
    """Every category with each of its item types. items_in reads item types from a name, e.g. 'MK Keychain' ->
    [leather keychain]."""
    out = []
    # an item type belongs to the category named after it: an item moved to another category changes nothing for the rest
    owner = {k: c["title"] for c in reversed(rule.get("categories") or []) for k in items_in(c["title"])}
    for c in rule.get("categories") or []:
        kinds: List[str] = []
        for name in [c["title"]] + [x for x in re.split(r"[,/]", c.get("items") or "") if x.strip()]:
            for k in items_in(name.strip()):
                if k not in kinds:
                    kinds.append(k)
        if any(k.endswith("pen") for k in kinds):
            kinds += [k for k in ("pen", "glitter pen", "metal pen") if k not in kinds]
        out += [(c, k) for k in kinds if owner.get(k, c["title"]) == c["title"]]
    return out


def item_rules(rule: Dict[str, Any], items_in) -> Tuple[set, Dict[str, int]]:
    """(items with no extra option, charms included per item) from the categories."""
    no_extra, charms = set(), {}
    for c, k in _kinds(rule, items_in):
        charms.setdefault(k, c["charms"])
        if c["extras"] == "none":
            no_extra.add(k)
    return no_extra, charms


def box_sizes(rule: Dict[str, Any], items_in) -> Dict[str, int]:
    """The items sold as a box of pieces with one name: {"pencil y1": 10}."""
    return {k: c["pieces"] for c, k in _kinds(rule, items_in) if c.get("pieces")}


# Rule (BOT Rule sheet): each item's colours, e.g. "MK Wallet: Black, Blue, Brown". Categories marked colour: yes show a
# Colour box in the order form (all their items' colours); Label Studio prints the customer's colour when it is one of
# that item's colours, otherwise "Check Colour".
CHECK_COLOUR = "Check Colour"
NOT_REQUIRED = "Not required"


def _plain(v: str) -> str:
    v = re.sub(r"[^a-z]", "", (v or "").casefold())
    return {"gray": "grey", "golden": "gold", "grenish": "greenish"}.get(v, v)


def colour_lines(c: Dict[str, Any]) -> List[Tuple[List[str], List[str]]]:
    """[(item names, colours)] from a category's colours text."""
    out = []
    for line in (c.get("colours") or "").splitlines():
        if ":" not in line:
            continue
        left, right = line.split(":", 1)
        items = [x.strip() for x in left.split("/") if x.strip()]
        colours = [x.strip() for x in right.split(",") if x.strip() and _plain(x) not in ("notrequired", "")]
        if items:
            out.append((items, colours))
    return out


def form_colours(c: Dict[str, Any]) -> List[str]:
    """A category's colours for the form's Colour box: every item's colours, first seen first."""
    seen, out = set(), []
    for _items, colours in colour_lines(c):
        for col in colours:
            if _plain(col) not in seen:
                seen.add(_plain(col))
                out.append(col)
    return out


def _fits(colour: str, allowed: List[str]) -> str:
    """The allowed colour the customer's colour is ('light purple' -> 'Lavender/Light Purple'), or ''."""
    want = _plain(colour)
    for a in allowed:
        if want and want in {_plain(x) for x in a.split("/")} | {_plain(a)}:
            return a
    return ""


def _item_key(v: str) -> str:
    """An item's name for comparing: "3 Fold Clutch" and "2 Fold Clutch" are two items."""
    return re.sub(r"[^a-z0-9]", "", (v or "").casefold())


def _names(c: Dict[str, Any]) -> List[str]:
    return [x.strip() for x in re.split(r"[,/]", c.get("items") or "") if x.strip()]


def allowed_colours(rule: Dict[str, Any], product: str, kind: str, items_in) -> Tuple[Any, bool]:
    """(the colours this product comes in, whether it has its own list). [] = colour not required; without its own list,
    its category's colours; None = an item no category covers."""
    name = _item_key(product)
    best, cat_list = None, None
    for c in rule.get("categories") or []:
        lines = colour_lines(c)
        for items, colours in lines:
            for it in items:
                p = _item_key(it)
                if p and (p == name or (len(p) > 3 and p in name)) and (best is None or len(p) > best[0]):
                    best = (len(p), colours)
        if cat_list is None and kind and kind in {k for n in [c["title"]] + _names(c) for k in items_in(n)}:
            cat_list = list(dict.fromkeys(col for _i, cols in lines for col in cols))
    return (best[1], True) if best is not None else (cat_list, False)


def label_colour(rule: Dict[str, Any], product: str, kind: str, colour: str, items_in) -> str:
    """What the label prints for the customer's colour on this product (e.g. 'MK Wallet', item type 'wallet'):
    the colour when the item comes in it, CHECK_COLOUR when not, nothing for an item whose colour is "Not required"
    (owner, 18 Dec 2026), and the colour as given for an item the sheet doesn't list."""
    colour = " ".join((colour or "").split())
    if not re.search(r"\w", colour) or _plain(colour) == "notrequired":
        return ""
    allowed, _own = allowed_colours(rule, product, kind, items_in)
    if allowed is None:
        return colour  # an item the sheet doesn't cover: printed as the customer gave it
    if not allowed:
        return ""  # colour "Not required" for this item: no colour on the label
    return _fits(colour, allowed) or CHECK_COLOUR


def colours_out(rule: Dict[str, Any], out: Dict[str, List[str]], product: str, kind: str, items_in) -> Tuple[List[str], List[str]]:
    """(colours out of stock, colours left) for a product. `out` is {item name: colours}, ticked by the owner. When only
    the category is known ("Wallet" from the order form), a colour is out once no item of that category has it left."""
    allowed, _own = allowed_colours(rule, product, kind, items_in)
    if not allowed or not out:
        return [], allowed or []
    marked = {_item_key(n): cols for n, cols in out.items()}
    lines = [({_item_key(i) for i in items}, cols, c) for c in rule.get("categories") or [] for items, cols in colour_lines(c)]
    name, best = _item_key(product), (0, None)
    for keys in [k for k, _cols, _c in lines] + [{k} for k in marked]:
        for k in keys:
            if k and (k == name or (len(k) > 3 and k in name)) and len(k) > best[0]:
                best = (len(k), keys)
    gone = lambda keys: [x for k in keys for x in marked.get(k, [])]  # noqa: E731
    if best[1]:
        left = [a for a in allowed if not _fits(a, gone(best[1]))]
    else:
        mine = [(keys, cols) for keys, cols, c in lines
                if kind in {k for n in [c["title"]] + _names(c) for k in items_in(n)}]
        still = [a for keys, cols in mine for a in cols if not _fits(a, gone(keys))]
        left = [a for a in allowed if _fits(a, still)]
    return [a for a in allowed if a not in left], left


# Owner (24 Dec 2026): Products & SKUs shows every item with its main category and colours, and the team fills them there.
# They are the same lists as Settings > Bot setting (this rule's categories), so the form and the label use them too.
def category_of(rule: Dict[str, Any], name: str, kind: str, items_in) -> str:
    """The main category an item is listed in, else the one of its kind (a Bottle Green Wallet: Wallet), else ''."""
    key, cats = _item_key(name), rule.get("categories") or []
    for c in cats:
        if key in {_item_key(x) for x in _names(c) + [n for items, _ in colour_lines(c) for n in items]}:
            return c["title"]
    for part in (lambda c: [c["title"]], _names):
        for c in cats:
            if kind and any(kind in items_in(n) for n in part(c)):
                return c["title"]
    return ""


def set_item(rule: Dict[str, Any], names: List[str], category: str, colours: List[str]) -> Dict[str, Any]:
    """The rule with an item (and its other names) in this main category, with these colours ([] = not required).
    Raises ValueError with a message staff can act on."""
    out = copy.deepcopy(rule)
    to = next((c for c in out["categories"] if c["title"].casefold() == category.strip().casefold()), None)
    if to is None:
        raise ValueError("Choose a main category.")
    names = [" ".join(n.split()) for n in names]
    if any(re.search(r"[,/:]", n) or not _item_key(n) for n in names):
        raise ValueError("An item's name can't have a comma, / or : in it.")
    picked: List[str] = []
    for col in (" ".join(str(c).split()) for c in colours):
        if re.search(r"[,:|]", col) or len(col) > 40:
            raise ValueError(f"'{col[:40]}' isn't one colour. Add colours one by one.")
        if _plain(col) and _plain(col) not in {_plain(x) for x in picked} | {"notrequired"}:
            picked.append(col)
    keys = {_item_key(n) for n in names}
    line = f"{' / '.join(names)}: {', '.join(picked) or NOT_REQUIRED}"
    for c in out["categories"]:
        had = _names(c)
        kept = had if c is to else [n for n in had if _item_key(n) not in keys]
        if c is to:
            kept = had + [n for n in names if _item_key(n) not in {_item_key(x) for x in had}]
        if kept != had:
            c["items"] = ", ".join(kept)
        lines, placed = [], False
        for text in (c.get("colours") or "").splitlines():
            left, sep, right = text.partition(":")
            each = [x.strip() for x in left.split("/") if x.strip()]
            others = [x for x in each if _item_key(x) not in keys]
            if not sep or len(others) == len(each):
                lines.append(text)
                continue
            if others:
                lines.append(f"{' / '.join(others)}: {right.strip()}")
            if c is to and not placed:
                lines.append(line)
                placed = True
        if c is to and not placed:
            lines.append(line)
        c["colours"] = "\n".join(lines)
        if len(c["items"]) > 600 or len(c["colours"]) > 3000 or any(len(x) > 300 for x in lines):
            raise ValueError(f"The '{c['title']}' list is full. Use fewer items or colours.")
    return out


def add_category(rule: Dict[str, Any], title: str, names: int, charms: int, extras: str, colour: bool) -> Dict[str, Any]:
    """The rule with one more main category (it is also a choice in the order form once that is published)."""
    title = " ".join((title or "").split())
    if len(_item_key(title)) < 2 or len(title) > 30 or re.search(r"[,/:|]", title) or re.match(r"(?:set \d|order id|quantity|photos|combo of)", title, re.I):
        raise ValueError("Give the category a name of up to 30 letters, without a comma, / or :")
    out = copy.deepcopy(rule)
    out["categories"].append({"title": title, "description": "", "items": "", "names": names, "charms": charms,
                              "extras": extras if extras in EXTRAS else "none", "colour": bool(colour), "colours": "", "remarks": ""})
    return clean(out)
