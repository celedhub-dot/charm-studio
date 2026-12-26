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
    "inbox_send": ("chats", "text"), "reread_image": ("chats",), "inbox_bot_pause": ("chats", "text"), "inbox_send_media": ("chats", "media"),
    "inbox_templates": ("templates",), "inbox_send_template": ("chats", "templates"),
    "list_orders": ("orders",), "create_order": ("create",), "bulk_orders": ("create",),
    "update_order": ("edit",), "confirm_extra_charms": ("edit",), "export_orders_csv": ("exports", "orders"),
    "orders_sheet": ("exports", "orders"), "inbox_export_chat": ("exports", "chats"),
    "stats": ("dashboard",), "label_order_counts": ("dashboard",), "label_order_list": ("dashboard", "customers"), "extract": ("extract",), "extract_bulk_file": ("extract",),
    "pdf_analyze": ("labels",), "pdf_annotate": ("labels",), "engraving_txt_from_filled": ("labels",), "pdf_preview": ("labels",), "label_saved_state": ("labels",), "label_record": ("labels", "customers"), "product_photo": (),
    "list_wa_numbers": ("chats",), "team_post": ("chats", "team"), "team_file": ("chats", "team"), "get_settings": (), "extract_options": (),
    "product_names": (), "item_colours": (), "save_item_colours": ("create",), "add_main_category": ("create",), "add_product_name": ("create",), "catalogue_listings": (), "save_listing": ("create",), "new_skus_list": (), "new_skus_count": (), "dismiss_new_sku": ("create",), "customer_database": ("customers",), "export_customer_database": ("customers", "exports"), "upload_customer_returns": ("customers", "create"),
    "get_bot_rule": ("bot_rule",), "save_bot_rule": ("bot_rule",), "publish_order_form": ("bot_rule",),
}
