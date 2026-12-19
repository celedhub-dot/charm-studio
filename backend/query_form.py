"""The WhatsApp Query form (owner, 19 Dec 2026; docs/QUERY_FORM_DESIGN.md).

"Other queries" opens this form: the customer picks one of 8 topics (from the last 7 days of chats), then that
topic's options, the Order ID, a date (delivery, bulk), the details and photos (problem, bulk). Its answer comes back
as one message starting with the line "Query form" that the bot routes: settled by the bot, sent to the team (Team
Inquiry Chat) and, where the packer must act, printed on the label. Static Flow JSON (no endpoint), like the order form.
"""
import json
from typing import Any, Dict, List, Optional

FLOW_NAME = "Customer query"
FLOW_VERSION = "6.3"
FLOW_TOKEN = "query-form"
HEADER = "Query form"

# id, title (30 characters), description (20 characters), options (id, title), date box, photo box, details label
TOPICS: List[Dict[str, Any]] = [
    {"id": "change", "title": "Change my order", "description": "Name, charm, colour",
     "options": [("name", "Change name"), ("charm", "Change charm"), ("colour", "Change colour"),
                 ("extra", "Add extra name or charm"), ("names", "Different names per item")],
     "date": False, "photo": False, "details": "New name, charm or colour"},
    {"id": "delivery", "title": "Delivery", "description": "Date or urgent",
     "options": [("where", "Where is my parcel"), ("needby", "Need it by a date"), ("faster", "Faster dispatch")],
     "date": True, "photo": False, "details": "Anything else about delivery"},
    {"id": "photo", "title": "Photo before dispatch", "description": "Before it ships",
     "options": [], "date": False, "photo": False, "details": "Anything to check in the photo"},
    {"id": "gift", "title": "Gift", "description": "Wrap or card message",
     "options": [("wrap", "Gift wrap (Rs 40)"), ("card", "Card message")],
     "date": False, "photo": False, "details": "Card message or gift note"},
    {"id": "problem", "title": "Problem with item", "description": "Missing, damaged",
     "options": [("missing", "Missing item"), ("damaged", "Damaged item"), ("wrongname", "Wrong name or charm"),
                 ("wrongitem", "Wrong item or colour")],
     "date": False, "photo": True, "details": "What went wrong"},
    {"id": "cancel", "title": "Cancel or return", "description": "Cancel, return",
     "options": [("cancel", "Cancel my order"), ("return", "Return or replace")],
     "date": False, "photo": False, "details": "Reason"},
    {"id": "bulk", "title": "Bulk / logo / custom", "description": "Many pieces or logo",
     "options": [], "date": True, "photo": True, "details": "Item, quantity and names"},
    {"id": "other", "title": "Something else", "description": "Any other question",
     "options": [], "date": False, "photo": False, "details": "Your query"},
]
TOPIC = {t["id"]: t for t in TOPICS}
TOPIC_IDS = [t["id"] for t in TOPICS]

# What the AI finds in typed chat (staff inquiry reasons) -> the same topics, for the Team Inquiry Chat buttons
REASON_TOPIC = {
    "urgent_delivery": "delivery", "complaint": "problem", "order_problem": "problem", "cancellation_refund": "cancel",
    "custom_order": "bulk", "logo": "bulk", "additional_quantity": "bulk", "add_on": "change", "packing_change": "gift",
    "payment": "payment", "human_request": "other", "manual": "other",
}

KEYS = ["order_id", "topic", "topic_title", "details_label"]
BOOLS = ["show_options", "show_date", "show_photo"]


def topic_of_reason(reason: str) -> str:
    return reason if reason in TOPIC else REASON_TOPIC.get(reason or "", "other")


def _topic_payload(t: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "order_id": "${data.order_id}", "topic": t["id"], "topic_title": t["title"], "details_label": t["details"],
        "options": [{"id": oid, "title": title} for oid, title in t["options"]] or [{"id": "none", "title": "-"}],
        "show_options": bool(t["options"]), "show_date": t["date"], "show_photo": t["photo"],
    }


def flow_json() -> Dict[str, Any]:
    str_decl = lambda keys: {k: {"type": "string", "__example__": ""} for k in keys}  # noqa: E731
    return {"version": FLOW_VERSION, "screens": [
        {"id": "TOPIC", "title": "Your query", "data": str_decl(["order_id"]),
         "layout": {"type": "SingleColumnLayout", "children": [
             {"type": "NavigationList", "name": "topic_pick", "label": "What is your query about?", "list-items": [
                 {"id": t["id"], "main-content": {"title": t["title"], "description": t["description"]},
                  "on-click-action": {"name": "navigate", "next": {"type": "screen", "name": "DETAILS"},
                                      "payload": _topic_payload(t)}}
                 for t in TOPICS]}]}},
        {"id": "DETAILS", "title": "Query details", "terminal": True,
         "data": {**str_decl(KEYS), **{k: {"type": "boolean", "__example__": True} for k in BOOLS},
                  "options": {"type": "array", "items": {"type": "object", "properties": {
                      "id": {"type": "string"}, "title": {"type": "string"}}},
                      "__example__": [{"id": "name", "title": "Change name"}]}},
         "layout": {"type": "SingleColumnLayout", "children": [
             {"type": "TextSubheading", "text": "${data.topic_title}"},
             {"type": "RadioButtonsGroup", "name": "option", "label": "Choose one", "required": False,
              "data-source": "${data.options}", "visible": "${data.show_options}"},
             {"type": "TextInput", "name": "order_id", "label": "Order ID (if you have one)", "input-type": "text",
              "required": False, "init-value": "${data.order_id}"},
             {"type": "TextInput", "name": "need_by", "label": "Needed by (date)", "input-type": "text",
              "required": False, "visible": "${data.show_date}"},
             {"type": "TextArea", "name": "details", "label": "${data.details_label}", "required": False, "max-length": 600},
             {"type": "PhotoPicker", "name": "photos", "label": "Photos", "description": "Damaged item, logo or design",
              "photo-source": "camera_gallery", "min-uploaded-photos": 0, "max-uploaded-photos": 3,
              "visible": "${data.show_photo}"},
             {"type": "Footer", "label": "Send query", "on-click-action": {"name": "complete", "payload": {
                 "topic": "${data.topic}", "option": "${form.option}", "order_id": "${form.order_id}",
                 "need_by": "${form.need_by}", "details": "${form.details}", "photos": "${form.photos}"}}}]}},
    ]}


def flow_text() -> str:
    return json.dumps(flow_json(), ensure_ascii=False, separators=(",", ":"))


def _clean(v: Any, limit: int = 600) -> str:
    v = str(v or "").strip()
    return "" if v.startswith("${") else " ".join(v.split())[:limit]


def parse(response_json: str) -> Optional[Dict[str, Any]]:
    """The form's answer: {"topic", "option", "order_id", "need_by", "details", "photos": [{"id", "mime", "name"}]};
    None when it isn't this form's answer."""
    try:
        data = json.loads(response_json or "{}")
    except ValueError:
        return None
    if not isinstance(data, dict) or _clean(data.get("topic")) not in TOPIC:
        return None
    topic = TOPIC[_clean(data["topic"])]
    option = _clean(data.get("option"), 40)
    photos = []
    for p in data.get("photos") if isinstance(data.get("photos"), list) else []:
        if isinstance(p, dict) and p.get("id"):
            photos.append({"id": str(p["id"]), "mime": str(p.get("mime_type") or "image/jpeg"),
                           "name": str(p.get("file_name") or "photo.jpg")[:120]})
    return {"topic": topic["id"], "option": option if option in dict(topic["options"]) else "",
            "order_id": _clean(data.get("order_id"), 60), "need_by": _clean(data.get("need_by"), 40),
            "details": _clean(data.get("details")), "photos": photos}


def title(q: Dict[str, Any]) -> str:
    """'Change my order - Change name'."""
    t = TOPIC[q["topic"]]
    return t["title"] + (f" - {dict(t['options'])[q['option']]}" if q.get("option") else "")


def reply_text(q: Dict[str, Any]) -> str:
    """The answer as the message Chats shows and the bot reads:
         Query form
         Topic: Delivery - Need it by a date
         Order ID: 123456789012
         Needed by: 24 Dec
         Details: birthday gift
         Photos: 2"""
    lines = [HEADER, f"Topic: {title(q)}"]
    if q.get("order_id"):
        lines.append(f"Order ID: {q['order_id']}")
    if q.get("need_by"):
        lines.append(f"Needed by: {q['need_by']}")
    if q.get("details"):
        lines.append(f"Details: {q['details']}")
    if q.get("photos"):
        lines.append(f"Photos: {len(q['photos'])}")
    return "\n".join(lines)


def read_text(text: str) -> Optional[Dict[str, Any]]:
    """reply_text read back (the bot gets the chat's text, maybe with other messages around it)."""
    lines = [x.strip() for x in (text or "").splitlines()]
    if HEADER not in lines:
        return None
    lines = lines[lines.index(HEADER) + 1:]
    got: Dict[str, str] = {}
    for line in lines:
        key, sep, value = line.partition(":")
        if not sep:
            break
        got[key.strip().casefold()] = value.strip()
    topic_title, _, option_title = got.get("topic", "").partition(" - ")
    topic = next((t for t in TOPICS if t["title"] == topic_title.strip()), None)
    if not topic:
        return None
    option = next((oid for oid, ot in topic["options"] if ot == option_title.strip()), "")
    photos = int(got["photos"]) if got.get("photos", "").isdigit() else 0
    return {"topic": topic["id"], "option": option, "order_id": got.get("order id", ""), "need_by": got.get("needed by", ""),
            "details": got.get("details", ""), "photos": photos}


def label_alerts(topic: str, option: str, need_by: str, photos: bool, message: str) -> List[str]:
    """Owner: the red notes an open query prints on its order's label for the packer."""
    out: List[str] = []
    if topic == "photo":
        out.append("SEND PHOTO BEFORE DISPATCH")
    elif topic == "delivery" and option != "where":
        out.append(f"NEEDED BY {need_by.upper()}" if need_by else "URGENT DISPATCH")
    elif topic == "cancel":
        out.append("CANCEL ASKED, DON'T MAKE" if option != "return" else "RETURN ASKED, CHECK THE CHAT")
    elif topic == "payment":  # Owner (19 Dec 2026): extras wait for the payment screenshot
        out.append("EXTRA PAYMENT PENDING, CHECK THE CHAT")
    elif topic == "gift" and option == "card":
        out.append(f"CARD MESSAGE: {' '.join((message or '-').split())[:80]}")
    if photos and topic in ("problem", "bulk"):
        out.append("PHOTOS IN CHAT, CHECK THE CHAT")
    if not out and topic != "delivery":
        out.append(f"QUERY: {' '.join((message or topic).split())[:80]}")
    return out
