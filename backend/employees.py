"""Employee capabilities. Unlisted API operations are owner-only."""
USERNAME = "emp101@gmail.com"
PERMISSIONS = {
    "customers": "View and filter Customer Data",
    "chats": "Read chats and attachments",
    "text": "Send text replies",
    "orders": "View orders",
    "media": "Send photos and documents",
    "templates": "Send approved templates",
    "create": "Create and import orders",
    "edit": "Edit orders",
    "extract": "Run WhatsApp extraction",
    "labels": "Standard label matching and PDFs",
    "ai_labels": "Use paid AI label analysis",
    "exports": "Export orders and chats",
    "dashboard": "View dashboard",
    "team": "Post messages and files in team group chats",
    "bot_rule": "View and edit the Bot setting (BOT Rule)",
}

# All permissions in a tuple are required. Sending returns a chat transcript.
ENDPOINTS = {
    "customer_data": ("customers",), "export_customer_data": ("customers", "exports"), "inbox_conversations": ("chats",),
    "inbox_unread": ("chats",), "inbox_history_labels": ("chats",), "inbox_thread": ("chats",), "inbox_media": ("chats",),
    "staff_inquiries": ("chats",), "update_staff_inquiry": ("chats",),
    # the team's part of the chats (owner, 28 Dec 2026): the 3-dot menu, Clear, the side popup and the payment buttons
    "inbox_chat_state": ("chats",), "clear_team_inquiries": ("chats",), "inbox_alerts": ("chats",),
    "confirm_inquiry_payment": ("chats", "text", "edit"),  # changes the order and tells the customer
    "inbox_read_orders": ("chats", "create", "edit"),  # Read chat: adds orders and fills in their details
    "inbox_send": ("chats", "text"), "reread_image": ("chats",), "inbox_bot_pause": ("chats", "text"), "inbox_send_media": ("chats", "media"),
    "inbox_templates": ("templates",), "inbox_send_template": ("chats", "templates"),
    "list_orders": ("orders",), "create_order": ("create",), "bulk_orders": ("create",),
    "update_order": ("edit",), "confirm_extra_charms": ("edit",), "export_orders_csv": ("exports", "orders"),
    "orders_sheet": ("exports", "orders"), "inbox_export_chat": ("exports", "chats"),
    "stats": ("dashboard",), "label_order_counts": ("dashboard",), "label_order_list": ("dashboard", "customers"), "extract": ("extract",), "extract_bulk_file": ("extract",),
    "pdf_analyze": ("labels",), "pdf_annotate": ("labels",), "engraving_txt_from_filled": ("labels",), "pdf_preview": ("labels",), "label_saved_state": ("labels",), "label_record": ("customers",), "export_label_record": ("customers", "exports"), "scan_label": ("chats",), "label_scans": ("chats",), "remove_label_scan": ("chats",), "label_everything": ("customers",),
    # packets out and back (owner, 29 Dec 2026): the numbers alone show no customer
    "packet_counts": (), "packet_list": ("chats",), "packets_pending": ("chats",), "scan_packet": ("chats",), "remove_packet": ("chats",), "product_photo": (),
    "list_wa_numbers": ("chats",), "team_post": ("chats", "team"), "team_file": ("chats", "team"), "get_settings": (), "extract_options": (),
    "product_names": (), "item_colours": (), "save_item_colours": ("create",), "add_main_category": ("create",), "add_product_name": ("create",), "add_item": ("create",), "catalogue_listings": (), "save_listing": ("create",), "new_skus_list": (), "new_skus_count": (), "business_os_sync": (), "sync_business_os_now": ("create",), "dismiss_new_sku": ("create",), "customer_database": ("customers",), "export_customer_database": ("customers", "exports"), "upload_customer_returns": ("customers", "create"),
    "direct_price_items": (), "direct_price_skus": (), "direct_price_quote": (), "get_bot_rule": ("bot_rule",), "save_bot_rule": ("bot_rule",), "publish_order_form": ("bot_rule",),
}

# ---------------------------------------------------------------------------
# Pages: the owner switches each page of the side menu, and each section inside Settings, on or off for the staff and
# the developer login. A page that is off is not in the menu, and the server refuses what only that page does.
# "Account" (their own password and phone) can't be switched off.
# ---------------------------------------------------------------------------
PAGES = {
    "dashboard": "Dashboard", "chats": "Chats", "important": "Important Chat/Order", "order-booking": "Required Order Booking", "scan": "Scan to Chat", "staff-inquiries": "Team Inquiry Chat",
    "customer-data": "Customer Order Data", "customer-database": "Database", "orders": "Orders",
    "extract": "WhatsApp Extract", "labels": "Label Studio", "products": "Products & SKUs",
    "direct-price": "Direct Order Price", "bot": "WhatsApp Bot",
}
SETTINGS_PAGES = {
    "set-employee": "Employee access", "set-whatsapp": "WhatsApp numbers", "set-saved": "Saved contacts",
    "set-catalogue": "Catalogue", "set-templates": "Templates", "set-shop": "Charm, Colour & Bot", "set-botrule": "Bot setting",
    "set-labels": "Label defaults", "set-security": "Security",
}
SECTIONS = {**PAGES, **SETTINGS_PAGES}
NOT_FOR_STAFF = {"set-employee", "set-security"}
STAFF_HIDDEN = {"bot"} | set(SETTINGS_PAGES) - {"set-botrule"}  # off for staff until the owner switches them on

_CHATS = {"chats", "important", "order-booking", "scan", "staff-inquiries"}
_ORDERS = {"orders", "labels", "extract"} | _CHATS
# action -> the pages it belongs to; refused only when all of them are off. Actions every page needs are not here.
SECTION_OF = {
    **dict.fromkeys(("inbox_conversations", "inbox_thread", "inbox_send", "inbox_send_media", "inbox_bot_pause", "inbox_chat_state", "inbox_alerts",
                     "inbox_read_orders", "inbox_edit_pending", "inbox_drop_pending", "reread_image", "inbox_clear_chat",
                     "inbox_delete_chat", "inbox_delete_chats", "inbox_delete_messages", "inbox_media", "inbox_export_chat",
                     "team_post", "team_file", "update_staff_inquiry"), _CHATS),
    **dict.fromkeys(("staff_inquiries", "clear_team_inquiries", "confirm_inquiry_payment"), {"staff-inquiries"}),
    "inbox_send_template": _CHATS | {"orders"},
    "inbox_templates": _CHATS | {"orders", "set-templates"}, "save_template_settings": _CHATS | {"orders", "set-templates"},
    **dict.fromkeys(("customer_data", "export_customer_data"), {"customer-data"}),
    **dict.fromkeys(("customer_database", "export_customer_database", "upload_customer_returns"), {"customer-database"}),
    "list_orders": _ORDERS | {"dashboard"}, **dict.fromkeys(("create_order", "bulk_orders", "update_order", "delete_order",
                                                             "confirm_extra_charms"), _ORDERS),
    **dict.fromkeys(("export_orders_csv", "orders_sheet", "delete_all_orders"), {"orders"}),
    **dict.fromkeys(("stats", "label_order_counts", "label_order_list"), {"dashboard"}),
    **dict.fromkeys(("extract", "extract_bulk_file", "save_ai_settings"), {"extract"}),
    **dict.fromkeys(("pdf_analyze", "pdf_preview", "pdf_annotate", "engraving_txt_from_filled", "label_saved_state"), {"labels"}),
    **dict.fromkeys(("direct_price_items", "direct_price_skus", "direct_price_quote"), {"direct-price"}),
    **dict.fromkeys(("packet_counts", "packets_pending", "scan_packet", "remove_packet"), {"scan", "dashboard"}), "packet_list": {"scan"},
    "label_record": {"products", "customer-database"}, "label_everything": {"products", "customer-database"}, "export_label_record": {"customer-database"},
    **dict.fromkeys(("scan_label", "label_scans", "remove_label_scan"), {"scan"}), "new_skus_list": {"products"},
    **dict.fromkeys(("business_os_sync", "sync_business_os_now"), {"products"}),
    **dict.fromkeys(("dismiss_new_sku", "save_listing", "add_item", "add_product_name", "save_item_colours", "add_main_category"),
                    {"products", "labels", "dashboard"}),
    **dict.fromkeys(("wa_status", "wa_conversations", "wa_test_send"), {"bot"}),
    **dict.fromkeys(("employee_access", "change_employee_access", "issue_employee_password", "set_employee_password",
                     "reset_employee_code"), {"set-employee"}),
    **dict.fromkeys(("add_wa_number", "update_wa_number", "delete_wa_number", "check_wa_number"), {"set-whatsapp"}),
    **dict.fromkeys(("saved_contacts_list", "saved_contacts_add", "saved_contacts_remove", "saved_contacts_import"), {"set-saved"}),
    **dict.fromkeys(("catalogue_summary", "catalogue_import", "screenshots_test"), {"set-catalogue"}),
    **dict.fromkeys(("save_shop_settings", "save_bot_settings", "save_colours_out", "bot_learning_list", "bot_learning_update",
                     "bot_learning_scan"), {"set-shop"}),
    **dict.fromkeys(("get_bot_rule", "save_bot_rule", "publish_order_form", "upload_gift_qr", "delete_gift_qr"), {"set-botrule"}),
    "save_label_settings": {"set-labels"}, "save_label_order": {"set-labels", "dashboard"},
    **dict.fromkeys(("recent_logins", "system_status", "logout_other_devices"), {"set-security"}),
}
# Staff get these actions with the page itself ("show:<page>"), not with a permission above
for _name, _page in {
    "wa_status": "bot", "wa_conversations": "bot", "wa_test_send": "bot",
    "add_wa_number": "set-whatsapp", "update_wa_number": "set-whatsapp", "delete_wa_number": "set-whatsapp", "check_wa_number": "set-whatsapp",
    "saved_contacts_list": "set-saved", "saved_contacts_add": "set-saved", "saved_contacts_remove": "set-saved", "saved_contacts_import": "set-saved",
    "catalogue_summary": "set-catalogue", "catalogue_import": "set-catalogue", "screenshots_test": "set-catalogue",
    "save_template_settings": "set-templates",
    "save_shop_settings": "set-shop", "save_bot_settings": "set-shop", "save_colours_out": "set-shop",
    "save_label_settings": "set-labels", "save_label_order": "set-labels",
}.items():
    ENDPOINTS[_name] = (f"show:{_page}",)


def hidden_pages(saved, staff: bool) -> set:
    """The pages that are off. saved: what the owner chose, None before the first change."""
    hidden = set(STAFF_HIDDEN if staff else ()) if saved is None else set(saved)
    return hidden | NOT_FOR_STAFF if staff else hidden


def refused(action: str, hidden: set) -> bool:
    pages = SECTION_OF.get(action)
    return bool(pages) and pages <= hidden
