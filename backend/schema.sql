-- Charm.Studio schema for Supabase (Postgres).
-- The backend runs this automatically on startup (idempotent). You can also paste it
-- into the Supabase SQL editor once.

CREATE TABLE IF NOT EXISTS orders (
    id           text PRIMARY KEY,
    order_id     text NOT NULL DEFAULT '',
    product_name text NOT NULL DEFAULT '',
    charm        text NOT NULL DEFAULT '',
    notes        text NOT NULL DEFAULT '',
    source       text NOT NULL DEFAULT 'manual',
    channel      text NOT NULL DEFAULT '',
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS orders_created_at_idx ON orders (created_at DESC);
CREATE INDEX IF NOT EXISTS orders_source_idx ON orders (source);

CREATE TABLE IF NOT EXISTS wa_conversations (
    business_number_id text NOT NULL,
    customer_phone     text NOT NULL,
    step               int  NOT NULL DEFAULT 0,
    fields             jsonb NOT NULL DEFAULT '{}'::jsonb,
    started_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (business_number_id, customer_phone)
);

CREATE TABLE IF NOT EXISTS wa_events (
    message_id  text PRIMARY KEY,
    received_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE wa_events ADD COLUMN IF NOT EXISTS done boolean NOT NULL DEFAULT true; -- false while the message is being handled

-- WhatsApp notifications not handled yet (normally empty). next_at is empty after the last failed try.
CREATE TABLE IF NOT EXISTS wa_inbox (
    id          bigserial PRIMARY KEY,
    number_id   text NOT NULL DEFAULT '',
    body        jsonb NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    attempts    integer NOT NULL DEFAULT 0,
    next_at     timestamptz
);
ALTER TABLE wa_inbox ENABLE ROW LEVEL SECURITY;

-- The owner's account (exactly one row, id = 1). An empty password_hash means
-- first-time setup hasn't happened yet (login falls back to ADMIN_PASSWORD once).
CREATE TABLE IF NOT EXISTS account (
    id                  int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    name                text NOT NULL DEFAULT '',
    email               text NOT NULL DEFAULT '',
    password_hash       text NOT NULL DEFAULT '',
    token_version       int  NOT NULL DEFAULT 1,
    session_days        int  NOT NULL DEFAULT 30,
    password_changed_at timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now()
);
INSERT INTO account (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- Key/value settings (shop profile, bot messages, label defaults, internal flags).
CREATE TABLE IF NOT EXISTS app_settings (
    key        text PRIMARY KEY,
    value      jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- WhatsApp business numbers. Access and verify tokens are AES-GCM encrypted.
CREATE TABLE IF NOT EXISTS wa_numbers (
    id               text PRIMARY KEY,
    label            text NOT NULL UNIQUE,
    display          text NOT NULL DEFAULT '',
    phone_id         text NOT NULL UNIQUE,
    token_enc        text NOT NULL,
    token_last4      text NOT NULL DEFAULT '',
    verify_token_enc text NOT NULL DEFAULT '',
    active           boolean NOT NULL DEFAULT true,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);

-- Recent login attempts, shown on the Security settings tab (kept 90 days).
CREATE TABLE IF NOT EXISTS login_events (
    id         bigserial PRIMARY KEY,
    at         timestamptz NOT NULL DEFAULT now(),
    ip         text NOT NULL DEFAULT '',
    user_agent text NOT NULL DEFAULT '',
    method     text NOT NULL DEFAULT '',
    success    boolean NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS login_events_at_idx ON login_events (at DESC);

-- One-time password reset links (only a SHA-256 hash of each token is stored).
CREATE TABLE IF NOT EXISTS password_resets (
    token_hash text PRIMARY KEY,
    expires_at timestamptz NOT NULL,
    used_at    timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Added later: link orders to the customer's WhatsApp number.
ALTER TABLE orders ADD COLUMN IF NOT EXISTS customer_phone text NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS orders_customer_phone_idx ON orders (customer_phone);

-- Added later: how each number connects and how its bot behaves.
--   provider: 'meta' (Phone Number ID + token) or '360dialog' (API key)
--   bot_mode: 'ask' (asks the customer step by step), 'read' (only reads and saves orders), 'off'
--   webhook_key: secret part of the per-number webhook address (360dialog)
ALTER TABLE wa_numbers ADD COLUMN IF NOT EXISTS provider    text NOT NULL DEFAULT 'meta';
ALTER TABLE wa_numbers ADD COLUMN IF NOT EXISTS bot_mode    text NOT NULL DEFAULT 'ask';
ALTER TABLE wa_numbers ADD COLUMN IF NOT EXISTS webhook_key text NOT NULL DEFAULT '';
ALTER TABLE wa_numbers ADD COLUMN IF NOT EXISTS waba_id     text NOT NULL DEFAULT '';  -- Meta: needed to list templates
-- When an order confirmation template was last sent for this order
ALTER TABLE orders ADD COLUMN IF NOT EXISTS confirmed_at timestamptz;
-- The Meesho/Flipkart order date, read from the customer's chat or the shipping label (NULL = unknown)
ALTER TABLE orders ADD COLUMN IF NOT EXISTS order_date date;
CREATE INDEX IF NOT EXISTS orders_order_date_idx ON orders (order_date);
-- Colour and quantity the customer chose (free text, as written)
ALTER TABLE orders ADD COLUMN IF NOT EXISTS colour   text NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS quantity text NOT NULL DEFAULT '';
-- Passport cover caption (up to 4 lines) and extra charms waiting for the Rs 20 payment to be confirmed by staff
ALTER TABLE orders ADD COLUMN IF NOT EXISTS caption text NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS extra_charms text NOT NULL DEFAULT '';
-- Master Prompt: names given beyond what the SKU's items take, waiting for the Rs 20 payment (staff confirm), and
-- whether staff confirmed the payment for this order's extra names / charms (the label then says "(paid for extra)")
ALTER TABLE orders ADD COLUMN IF NOT EXISTS extra_names text NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS extra_paid boolean NOT NULL DEFAULT false;
-- extra pens the customer asked for (Rs 40 each): their names 'Asha | Ravi', '-' while a name isn't given yet
ALTER TABLE orders ADD COLUMN IF NOT EXISTS extra_pens text NOT NULL DEFAULT '';
-- who the parcel goes to (from the order screenshot or the label): only for finding orders, never engraved
ALTER TABLE orders ADD COLUMN IF NOT EXISTS buyer_name text NOT NULL DEFAULT '';
-- when the bot asked this order's customer for a rating, 10 days after the order (NULL = not yet)
ALTER TABLE orders ADD COLUMN IF NOT EXISTS review_sent_at timestamptz;

-- Every WhatsApp message in and out (customer, bot, staff, or sent from the phone app).
CREATE TABLE IF NOT EXISTS wa_messages (
    id             text PRIMARY KEY,
    number_label   text NOT NULL,
    customer_phone text NOT NULL,
    direction      text NOT NULL,                 -- 'in' | 'out'
    kind           text NOT NULL DEFAULT 'text',  -- text, image, document, audio, video, sticker, location, ...
    body           text NOT NULL DEFAULT '',
    wa_message_id  text,
    status         text NOT NULL DEFAULT '',      -- received, sent, delivered, read, failed
    source         text NOT NULL DEFAULT '',      -- customer, bot, staff, phone_app
    error          text NOT NULL DEFAULT '',
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS wa_messages_wamid_idx ON wa_messages (wa_message_id) WHERE wa_message_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS wa_messages_thread_idx ON wa_messages (number_label, customer_phone, created_at DESC);
CREATE INDEX IF NOT EXISTS wa_messages_created_idx ON wa_messages (created_at);  -- the newest messages of all chats together
-- Photos, voice notes, videos and files: WhatsApp keeps the file; we keep its id and fetch it when shown.
ALTER TABLE wa_messages ADD COLUMN IF NOT EXISTS media_id   text NOT NULL DEFAULT '';
ALTER TABLE wa_messages ADD COLUMN IF NOT EXISTS media_mime text NOT NULL DEFAULT '';
ALTER TABLE wa_messages ADD COLUMN IF NOT EXISTS media_name text NOT NULL DEFAULT '';

-- One row per customer per number: what the Chats list shows.
CREATE TABLE IF NOT EXISTS wa_contacts (
    number_label    text NOT NULL,
    customer_phone  text NOT NULL,
    name            text NOT NULL DEFAULT '',
    last_preview    text NOT NULL DEFAULT '',
    last_message_at timestamptz NOT NULL DEFAULT now(),
    last_inbound_at timestamptz,
    unread          int  NOT NULL DEFAULT 0,
    PRIMARY KEY (number_label, customer_phone)
);
CREATE INDEX IF NOT EXISTS wa_contacts_recent_idx ON wa_contacts (last_message_at DESC);
-- Read-only bot: when this chat is due to be read (kept in the database so a restart doesn't lose it)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS read_due_at   timestamptz;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS read_attempts int NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS wa_contacts_read_due_idx ON wa_contacts (read_due_at) WHERE read_due_at IS NOT NULL;
-- Ask-questions bot: reply once the customer pauses (bot_since = first unanswered message)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS bot_due_at timestamptz;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS bot_since  timestamptz;
CREATE INDEX IF NOT EXISTS wa_contacts_bot_due_idx ON wa_contacts (bot_due_at) WHERE bot_due_at IS NOT NULL;
-- Chat list menu: pinned to the top, muted (left out of the unread count), archived (hidden until a new message)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS pinned_at timestamptz;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS muted     boolean NOT NULL DEFAULT false;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS archived  boolean NOT NULL DEFAULT false;
-- "Important Chat/Order" page: chats the team marked to check regularly, with an optional note (never sent to customers)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS important_at   timestamptz;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS important_note text NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS wa_contacts_important_idx ON wa_contacts (last_message_at DESC) WHERE important_at IS NOT NULL;
-- Required Order Booking page (owner, 27 Dec 2026): chats whose order the team still has to book
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS booking_at timestamptz;
CREATE INDEX IF NOT EXISTS wa_contacts_booking_idx ON wa_contacts (last_message_at DESC) WHERE booking_at IS NOT NULL;

-- Lock the tables away from Supabase's public REST API (anon/authenticated keys).
-- The backend connects as the table owner, which is not affected by RLS.
ALTER TABLE orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE account ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_numbers ENABLE ROW LEVEL SECURITY;
ALTER TABLE login_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE password_resets ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE wa_contacts ENABLE ROW LEVEL SECURITY;

ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS pending_details jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS details_read_at timestamptz;

ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS reply_language text NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS employee_access (
    username text PRIMARY KEY,
    password_hash text NOT NULL DEFAULT '',
    must_change boolean NOT NULL DEFAULT true,
    enabled boolean NOT NULL DEFAULT true,
    version bigint NOT NULL DEFAULT 1,
    permissions text[] NOT NULL
);
ALTER TABLE employee_access ENABLE ROW LEVEL SECURITY;

-- Saved contacts (team, family, suppliers...): the bot never replies to them or reads their chats, on any number
CREATE TABLE IF NOT EXISTS saved_contacts (
    phone      text PRIMARY KEY,
    name       text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE saved_contacts ENABLE ROW LEVEL SECURITY;

-- Group chats imported from the phone app (read-only; the bot never reads or replies there)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS chat_kind text NOT NULL DEFAULT 'direct';
ALTER TABLE wa_messages ADD COLUMN IF NOT EXISTS sender text NOT NULL DEFAULT '';
-- The 24-hour reply window counts only customer messages that reached WhatsApp's API, never ones copied in from a
-- phone export/backup (WhatsApp doesn't know about those, and refuses replies as "re-engagement")
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS window_inbound_at timestamptz;
UPDATE wa_contacts c SET window_inbound_at = m.at
FROM (SELECT number_label, customer_phone, max(created_at) AS at FROM wa_messages
      WHERE direction = 'in' AND wa_message_id IS NOT NULL GROUP BY 1, 2) m
WHERE c.window_inbound_at IS NULL AND m.number_label = c.number_label AND m.customer_phone = c.customer_phone;

-- What the AI read from an order screenshot (order ID, product), shown under the photo; never prices
ALTER TABLE wa_messages ADD COLUMN IF NOT EXISTS ai_note text NOT NULL DEFAULT '';
-- this photo was checked for the customer's name (older photos are checked once in the background)
ALTER TABLE wa_messages ADD COLUMN IF NOT EXISTS name_read boolean NOT NULL DEFAULT false;
-- Products from the Meesho / Flipkart export files: names, IDs and type only (no prices, stock or tax)
CREATE TABLE IF NOT EXISTS catalogue_products (
    shop        text NOT NULL,
    marketplace text NOT NULL,
    product_id  text NOT NULL,
    sku         text NOT NULL DEFAULT '',
    title       text NOT NULL,
    grp         text NOT NULL DEFAULT '',
    items       text NOT NULL DEFAULT '',
    active      boolean NOT NULL DEFAULT true,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (shop, marketplace, product_id)
);
ALTER TABLE catalogue_products ENABLE ROW LEVEL SECURITY;
-- what a combo / "Pack of" listing really contains, checked by the shop (e.g. "wallet,metal keychain,pen");
-- a catalogue file upload never overwrites it
ALTER TABLE catalogue_products ADD COLUMN IF NOT EXISTS items_fixed text NOT NULL DEFAULT '';

-- Faster "contains" searches in Chats, Orders and Customer Data (trigram indexes; skipped if the extension isn't allowed)
DO $$
BEGIN
    CREATE EXTENSION IF NOT EXISTS pg_trgm;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'pg_trgm not available: searches still work, just without the extra indexes';
END $$;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_opclass WHERE opcname = 'gin_trgm_ops') THEN
        EXECUTE 'CREATE INDEX IF NOT EXISTS wa_messages_body_trgm ON wa_messages USING gin (body gin_trgm_ops)';
        EXECUTE 'CREATE INDEX IF NOT EXISTS wa_contacts_preview_trgm ON wa_contacts USING gin (last_preview gin_trgm_ops)';
        EXECUTE 'CREATE INDEX IF NOT EXISTS wa_contacts_name_trgm ON wa_contacts USING gin (name gin_trgm_ops)';
    END IF;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'search indexes skipped: %', SQLERRM;
END $$;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_opclass WHERE opcname = 'gin_trgm_ops') THEN  -- the bot's notes: few messages have one
        EXECUTE 'CREATE INDEX IF NOT EXISTS wa_messages_note_trgm ON wa_messages USING gin (ai_note gin_trgm_ops) WHERE ai_note <> ''''';
        -- order IDs in messages, also typed with spaces
        EXECUTE 'CREATE INDEX IF NOT EXISTS wa_messages_digits_trgm ON wa_messages USING gin (regexp_replace(body, ''[^0-9]'', '''', ''g'') gin_trgm_ops) WHERE body ~ ''[0-9]''';
    END IF;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'search index skipped: %', SQLERRM;
END $$;

-- Team chat inside group chats: posts stay in Custom Label (never sent on WhatsApp)
ALTER TABLE wa_messages ADD COLUMN IF NOT EXISTS team_user text NOT NULL DEFAULT '';
-- Arrival order: several messages often share the same second (screenshots sent together)
ALTER TABLE wa_messages ADD COLUMN IF NOT EXISTS seq bigserial;
CREATE TABLE IF NOT EXISTS team_files (
    id         text PRIMARY KEY,
    data       bytea NOT NULL,
    mime       text NOT NULL DEFAULT '',
    name       text NOT NULL DEFAULT '',
    size       integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now()
);
-- Product photos of the Business OS, small, so that nobody has to ask it for them again. The name is made from the picture.
CREATE TABLE IF NOT EXISTS product_photo_files (
    name text PRIMARY KEY,
    data bytea NOT NULL,
    at   timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE product_photo_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE team_files ENABLE ROW LEVEL SECURITY;
CREATE TABLE IF NOT EXISTS team_reads (
    username       text NOT NULL,
    number_label   text NOT NULL,
    customer_phone text NOT NULL,
    read_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (username, number_label, customer_phone)
);
ALTER TABLE team_reads ENABLE ROW LEVEL SECURITY;

-- When the Order ID example picture was sent to this customer (sent at most once)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS guide_sent_at timestamptz;

-- When the charm chart picture was sent to this customer (with the charm question)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS charm_chart_sent_at timestamptz;
-- Bot paused in this chat by staff (until someone resumes it); screenshots are still read quietly
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS bot_paused_at timestamptz;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS bot_paused_by text NOT NULL DEFAULT '';

ALTER TABLE wa_numbers ADD COLUMN IF NOT EXISTS staff_inquiries boolean;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_status text;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_reason text NOT NULL DEFAULT '';
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_message text NOT NULL DEFAULT '';
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_order_id text NOT NULL DEFAULT '';
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_updated_at timestamptz;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_clarified boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS wa_contacts_inquiry_idx ON wa_contacts (inquiry_status, inquiry_updated_at DESC)
    WHERE inquiry_status IS NOT NULL;

-- The bot learns from chats: staff answers and open questions found each night, and staff corrections to orders the
-- bot saved. Nothing reaches the bot until the owner approves it (kind 'answer', status 'approved').
CREATE TABLE IF NOT EXISTS bot_learning (
    id          text PRIMARY KEY,
    kind        text NOT NULL,                  -- 'answer' | 'question' | 'correction'
    key         text NOT NULL UNIQUE,           -- the same suggestion found again updates its row
    question    text NOT NULL DEFAULT '',
    answer      text NOT NULL DEFAULT '',
    example     text NOT NULL DEFAULT '',
    times       integer NOT NULL DEFAULT 1,
    status      text NOT NULL DEFAULT 'new',    -- 'new' | 'approved' | 'ignored' | 'done'
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS bot_learning_list_idx ON bot_learning (kind, status, updated_at DESC);

-- the shop's own product names for a listing ("2 MK Passport Cover", "Leher Wallet, Metal Keychain, Glitter Pen"):
-- printed on the label box; items_fixed is kept in step with it
ALTER TABLE catalogue_products ADD COLUMN IF NOT EXISTS products_fixed text NOT NULL DEFAULT '';
-- product names staff added in the dashboard (the built-in ones live in catalogue.PRODUCT_NAMES)
CREATE TABLE IF NOT EXISTS product_names (
    name       text PRIMARY KEY,
    item       text NOT NULL,
    created_by text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE product_names ENABLE ROW LEVEL SECURITY;
-- items staff added with "+ New Item" that work like no built-in item: what each needs and how it is engraved
CREATE TABLE IF NOT EXISTS custom_items (
    item       text PRIMARY KEY,
    name_req   boolean NOT NULL DEFAULT true,
    charms     integer NOT NULL DEFAULT 0,
    engraving  text NOT NULL DEFAULT 'leather',
    created_by text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE custom_items ENABLE ROW LEVEL SECURITY;
-- details the bot asked the customer for at label download (items of the SKU with no name / charm yet)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS details_ask jsonb;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS details_ask_at timestamptz;
-- SKUs seen on labels that aren't saved in the product list (or whose products can't be read): staff fill them in
CREATE TABLE IF NOT EXISTS label_new_skus (
    marketplace text NOT NULL,
    sku         text NOT NULL,
    title       text NOT NULL DEFAULT '',
    seen        integer NOT NULL DEFAULT 1,
    first_seen  timestamptz NOT NULL DEFAULT now(),
    last_seen   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (marketplace, sku)
);
ALTER TABLE label_new_skus ENABLE ROW LEVEL SECURITY;
-- SKUs that came with the Business OS's data (source 'bos') wait in the same list; one taken off the list isn't brought back by the next sync
ALTER TABLE label_new_skus ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'label';
ALTER TABLE label_new_skus ADD COLUMN IF NOT EXISTS dismissed boolean NOT NULL DEFAULT false;

-- Customer database: each order's customer as printed on its shipping label (name, address, state), recorded when
-- labels are downloaded. Phone numbers come from the WhatsApp orders with the same order ID.
CREATE TABLE IF NOT EXISTS label_customers (
    order_key    text PRIMARY KEY,
    order_id     text NOT NULL DEFAULT '',
    marketplace  text NOT NULL DEFAULT '',
    buyer_name   text NOT NULL DEFAULT '',
    address      text NOT NULL DEFAULT '',
    city         text NOT NULL DEFAULT '',
    state        text NOT NULL DEFAULT '',
    pincode      text NOT NULL DEFAULT '',
    sku          text NOT NULL DEFAULT '',
    product      text NOT NULL DEFAULT '',
    qty          integer NOT NULL DEFAULT 1,
    needs_custom boolean,
    batch        text NOT NULL DEFAULT '',
    first_seen   timestamptz NOT NULL DEFAULT now(),
    last_seen    timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE label_customers ENABLE ROW LEVEL SECURITY;
-- Owner (26 Dec 2026), Dashboard > Orders by label: how the label is paid and whose it is, as printed on it, and whether it
-- was printed with a name or charm
ALTER TABLE label_customers ADD COLUMN IF NOT EXISTS payment text NOT NULL DEFAULT '';  -- 'cod', 'prepaid' or '' (not known)
ALTER TABLE label_customers ADD COLUMN IF NOT EXISTS shop text NOT NULL DEFAULT '';     -- 'celed', 'meestuffs' or ''
ALTER TABLE label_customers ADD COLUMN IF NOT EXISTS has_details boolean NOT NULL DEFAULT false;
-- Returns and RTO from the marketplaces' returns reports (proof for the suspicious-customer rule)
CREATE TABLE IF NOT EXISTS customer_returns (
    order_id   text PRIMARY KEY,
    kind       text NOT NULL DEFAULT 'return',
    reason     text NOT NULL DEFAULT '',
    returned   text NOT NULL DEFAULT '',
    source     text NOT NULL DEFAULT '',
    added_at   timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE customer_returns ENABLE ROW LEVEL SECURITY;

-- Owner (19 Dec 2026): the Query form's topic and details on the Team Inquiry Chat query (docs/QUERY_FORM_DESIGN.md)
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_topic text NOT NULL DEFAULT '';
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_option text NOT NULL DEFAULT '';
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_need_by text NOT NULL DEFAULT '';
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_details text NOT NULL DEFAULT '';
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_photos boolean NOT NULL DEFAULT false;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_reassured boolean NOT NULL DEFAULT false;
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS inquiry_proof text NOT NULL DEFAULT '';  -- the payment screenshot's message id
-- Owner (31 Dec 2026): what the bot can't read or left without an answer (a voice note, a photo, a link), for the team only.
-- Apart from the customer's own query (inquiry_...), so it never changes what the bot answers and no query takes its place.
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS unanswered text NOT NULL DEFAULT '';
ALTER TABLE wa_contacts ADD COLUMN IF NOT EXISTS unanswered_at timestamptz;

-- Labels on their way to the CELED Business OS (owner, 26 Dec 2026). The PDF is dropped as soon as it has arrived there.
CREATE TABLE IF NOT EXISTS label_outbox (
    id         text PRIMARY KEY,
    kind       text NOT NULL,                 -- 'labels' (an upload), 'printed' (names as printed) or 'history'
    file       text NOT NULL DEFAULT '',
    rows       jsonb NOT NULL,
    pdf        bytea,
    tries      integer NOT NULL DEFAULT 0,
    error      text NOT NULL DEFAULT '',
    result     jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    next_at    timestamptz NOT NULL DEFAULT now(),
    done_at    timestamptz
);
CREATE INDEX IF NOT EXISTS label_outbox_due_idx ON label_outbox (next_at) WHERE done_at IS NULL;
ALTER TABLE label_outbox ENABLE ROW LEVEL SECURITY;

-- Label Record (owner, 26 Dec 2026): every label uploaded in Label Studio, with its barcode number and all it says.
-- One row for each order and barcode number. code '' = not known (labels from before this was kept).
CREATE TABLE IF NOT EXISTS label_record (
    order_key  text NOT NULL,                 -- the order ID, or 'code:' / 'page:' for a label that shows none
    code       text NOT NULL DEFAULT '',      -- the number in the courier's barcode
    order_id   text NOT NULL DEFAULT '',
    channel    text NOT NULL DEFAULT '',
    shop       text NOT NULL DEFAULT '',
    pay        text NOT NULL DEFAULT '',
    sku        text NOT NULL DEFAULT '',
    asin       text NOT NULL DEFAULT '',
    title      text NOT NULL DEFAULT '',
    qty        integer NOT NULL DEFAULT 1,
    buyer      text NOT NULL DEFAULT '',
    address    text NOT NULL DEFAULT '',
    city       text NOT NULL DEFAULT '',
    state      text NOT NULL DEFAULT '',
    pincode    text NOT NULL DEFAULT '',
    custom     text NOT NULL DEFAULT '',
    order_day  date,
    file       text NOT NULL DEFAULT '',
    first_seen timestamptz NOT NULL DEFAULT now(),
    last_seen  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (order_key, code)
);
CREATE INDEX IF NOT EXISTS label_record_seen_idx ON label_record (first_seen DESC);
CREATE INDEX IF NOT EXISTS label_record_code_idx ON label_record (code);
CREATE INDEX IF NOT EXISTS label_record_sku_idx ON label_record (lower(sku), channel);
ALTER TABLE label_record ENABLE ROW LEVEL SECURITY;
-- labels from before come in with what was kept of them
INSERT INTO label_record (order_key, order_id, channel, shop, pay, sku, title, qty, buyer, address, city, state, pincode, first_seen, last_seen)
SELECT order_key, order_id, CASE WHEN marketplace <> '' THEN marketplace WHEN upper(order_id) LIKE 'OD%' THEN 'flipkart' ELSE 'meesho' END,
       shop, payment, sku, product, qty, buyer_name, address, city, state, pincode, first_seen, last_seen
FROM label_customers l WHERE order_key <> '' AND NOT EXISTS (SELECT 1 FROM label_record r WHERE r.order_key = l.order_key);

-- All that is on a label (owner, 29 Dec 2026): what each barcode and square code reads (said), the numbers in them that find the
-- label again (codes), its whole printed text, and the picture of a label that has no text (Amazon).
CREATE TABLE IF NOT EXISTS label_full (
    order_key text NOT NULL,
    code      text NOT NULL DEFAULT '',
    codes     text[] NOT NULL DEFAULT '{}',
    said      text[] NOT NULL DEFAULT '{}',
    body      text NOT NULL DEFAULT '',
    picture   bytea,
    saved_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (order_key, code),
    FOREIGN KEY (order_key, code) REFERENCES label_record (order_key, code) ON UPDATE CASCADE ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS label_full_codes_idx ON label_full USING gin (codes);
ALTER TABLE label_full ENABLE ROW LEVEL SECURITY;

-- Packets that left and came back (owner, 29 Dec 2026): one row for each packet and way. Scanned here, or sent by the CELED
-- Business OS (who = 'os'). channel and shop are used only while the label isn't in the Label Database.
CREATE TABLE IF NOT EXISTS packet_scans (
    code    text NOT NULL,             -- the label's barcode number, else its order ID, else what was scanned
    way     text NOT NULL,             -- 'out' or 'back'
    kind    text NOT NULL,             -- out: 'sent', or 'cancelled' (it will not go out); back: 'rto', 'return', or 'back' (not known which)
    channel text NOT NULL DEFAULT '',
    shop    text NOT NULL DEFAULT '',
    day     date NOT NULL,             -- Indian time
    at      timestamptz NOT NULL DEFAULT now(),
    who     text NOT NULL DEFAULT '',
    PRIMARY KEY (code, way)
);
CREATE INDEX IF NOT EXISTS packet_scans_day_idx ON packet_scans (day);
ALTER TABLE packet_scans ENABLE ROW LEVEL SECURITY;
-- Packets that were scanned here or taken back, until the CELED Business OS knows of it (owner, 30 Dec 2026).
CREATE TABLE IF NOT EXISTS packet_changes (
    code text NOT NULL,
    way  text NOT NULL,
    at   timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (code, way)
);
ALTER TABLE packet_changes ENABLE ROW LEVEL SECURITY;

-- Scan to Chat (owner, 28 Dec 2026): the labels the team scanned in the last 24 hours, each with the chat of its order.
CREATE TABLE IF NOT EXISTS label_scans (
    code           text PRIMARY KEY,           -- the label's barcode number, else what was scanned
    order_key      text NOT NULL DEFAULT '',   -- its label_record row; '' = not in the Label Database
    number_label   text NOT NULL DEFAULT '',   -- the chat; '' = none found
    customer_phone text NOT NULL DEFAULT '',
    scanned_at     timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE label_scans ENABLE ROW LEVEL SECURITY;

-- 2-step login. who: 'owner', 'developer' or the employee's username. secret_enc is AES-GCM encrypted; backup codes are
-- kept as keyed hashes. pending_enc: a new phone being connected, not in use until its first code is right.
CREATE TABLE IF NOT EXISTS two_step (
    who           text PRIMARY KEY,
    secret_enc    text NOT NULL DEFAULT '',
    pending_enc   text NOT NULL DEFAULT '',
    required      boolean NOT NULL DEFAULT false,
    confirmed_at  timestamptz,
    last_counter  bigint NOT NULL DEFAULT 0,
    backup_hashes text[] NOT NULL DEFAULT '{}'
);
ALTER TABLE two_step ENABLE ROW LEVEL SECURITY;
-- Devices that skip the code for 30 days (only a hash of the device's key is stored)
CREATE TABLE IF NOT EXISTS trusted_devices (
    token_hash text PRIMARY KEY,
    who        text NOT NULL,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE trusted_devices ENABLE ROW LEVEL SECURITY;
-- The developer's login (none or one row), added by the owner
CREATE TABLE IF NOT EXISTS developer_access (
    id                  int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    name                text NOT NULL DEFAULT '',
    email               text NOT NULL,
    password_hash       text NOT NULL DEFAULT '',
    must_change         boolean NOT NULL DEFAULT true,
    enabled             boolean NOT NULL DEFAULT true,
    version             bigint NOT NULL DEFAULT 1,
    password_changed_at timestamptz,
    created_at          timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE developer_access ENABLE ROW LEVEL SECURITY;
ALTER TABLE login_events ADD COLUMN IF NOT EXISTS who text NOT NULL DEFAULT '';
ALTER TABLE password_resets ADD COLUMN IF NOT EXISTS who text NOT NULL DEFAULT 'owner';
-- Pages switched off for this login (NULL: never changed, so the usual ones)
ALTER TABLE employee_access ADD COLUMN IF NOT EXISTS hidden text[];
ALTER TABLE developer_access ADD COLUMN IF NOT EXISTS hidden text[];
-- Direct order price (owner, 27 Dec 2026): costs from the owner's costing sheet. Only the owner sees them.
CREATE TABLE IF NOT EXISTS price_items (
    name     text PRIMARY KEY,
    cost     double precision NOT NULL,
    position int NOT NULL DEFAULT 0
);
ALTER TABLE price_items ENABLE ROW LEVEL SECURITY;
CREATE TABLE IF NOT EXISTS price_skus (
    sku     text PRIMARY KEY,
    parts   jsonb NOT NULL,       -- {"MK Wallet": 1, "Diary": 2}
    packing double precision      -- NULL: the usual packing cost
);
ALTER TABLE price_skus ENABLE ROW LEVEL SECURITY;
CREATE TABLE IF NOT EXISTS price_rules (
    id         int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    min_profit double precision,  -- each piece; NULL: not set yet, so nothing is quoted
    packing    double precision NOT NULL DEFAULT 0,
    gst        double precision NOT NULL DEFAULT 0,
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE price_rules ENABLE ROW LEVEL SECURITY;
