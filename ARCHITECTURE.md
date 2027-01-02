# Architecture

How Charm.Studio is built, how data moves through it, and why it is shaped this way. For setup and deployment steps see [README.md](README.md); for project background, conventions and decisions see [CONTEXT.md](CONTEXT.md).

## System overview

```
                         ┌────────────────────────────┐
  Seller's browser ────> │  Vercel: React SPA (CRA)   │
                         │  frontend/                 │
                         └─────────────┬──────────────┘
                                       │ HTTPS, JSON / multipart  (axios, REACT_APP_BACKEND_URL)
                                       v
  Meta WhatsApp ──webhook──> ┌────────────────────────────┐ ──> Anthropic API (Claude)
  Cloud API  <──send msg──── │ Railway: FastAPI (uvicorn) │      or Ollama (Anthropic-compatible)
                             │  backend/ (server.py)      │
                             └─────────────┬──────────────┘
                                           │ asyncpg pool (TLS, Session pooler)
                                           v
                             ┌────────────────────────────┐
                             │  Supabase: Postgres        │
                             │  orders, wa_conversations, │
                             │  wa_events                 │
                             └────────────────────────────┘
```

| Part | Tech | Hosted on | Source |
|---|---|---|---|
| Frontend | React 18, React Router 7, Tailwind 3, Radix (shadcn-style), Phosphor icons, Sonner, axios, Papa Parse | Vercel (static build + SPA rewrite) | `frontend/` |
| Backend | Python, FastAPI, asyncpg, PyMuPDF, httpx, Anthropic SDK | Railway service | `backend/` (started from `server.py`) |
| Database | Postgres | Supabase | `backend/schema.sql` |
| AI | Claude `claude-sonnet-5-5` (default) or an Ollama model | Anthropic / Ollama Cloud | `claude_text()` in `backend/ai.py` |
| Messaging | WhatsApp Cloud API (Graph API) | Meta | `backend/whatsapp.py`, webhook `/api/wa/*` |

The backend is a single stateless process. All durable state lives in Postgres, so Railway can restart or redeploy it at any time.

## Backend

Until December 2026 almost everything was in `server.py` (12,671 lines). Now a file only uses files above it in this table, and `tests/test_files.py` checks that:

| File | What it holds |
|---|---|
| `security.py` | Crypto helpers (scrypt password hashing, HMAC token signing, AES-GCM `SecretBox`, password rules); no app imports, so it can be reviewed on its own |
| `core.py` | Configuration from the environment, the database pool (`open_database()`, `db()`), and what is held in memory: `ACCOUNT`, `SETTINGS`, `WA_ALL` / `WA_NUMBERS` |
| `logins.py` | Who is asking and what they may do: login tokens, staff permissions, the unlock for locked pages, and the three routers |
| `login_guard.py` | The limit on wrong tries, the login history, checking a name, email or password, logging someone out |
| `login_mail.py` | Emails about logins: sending one, telling the owner about a changed password, code or login |
| `login_codes.py` | The second step of a login: the phone code, backup codes, trusted devices |
| `order_ids.py` | Order IDs and order dates: finding, cleaning and comparing them |
| `ai.py` | `get_ai()` (provider-aware client), `claude_text()`, reading JSON answers, OCR |
| `whatsapp.py` | Calls to Meta and 360dialog, sending messages and files, `record_message()` |
| `products.py` | The product list held in memory (`CATALOGUE`), and which product an SKU is |
| `pieces.py` | What is on one order: its items, and the name, charm and extras of each |
| `all_labels.py` | Every uploaded label as one order, with what its product needs: for the Dashboard, the customer database and the returns check |
| `orders.py` | Saving, changing and reading orders in the database |
| `form_sync.py` | Keeps the order and query forms at Meta up to date (what stands on them: `order_form.py`, `query_form.py`) |
| `customer_list.py` | The customer database (its rules: `customers.py`) |
| `labels.py` | Reading a label PDF, matching each label to its order, and what is printed on it (the drawing: `label_pdf.py`) |
| `business_os.py` | Sends the uploaded labels to the CELED Business OS, through the table `label_outbox` |
| `label_full.py` | All that is on a label: reads its barcodes and square codes, and the details in its text (courier, invoice, tax). No database |
| `label_record.py` | Every uploaded label with its barcode number, and what the Business OS sends: product photos, new SKUs, barcode numbers, packets scanned there |
| `os_exchange.py` | Packet scans both ways and the SKU items, between this app and the CELED Business OS, through the table `packet_changes` |
| `packets.py` | Packets dispatched and returned, and the labels still pending for dispatch |
| `chat_store.py` | One chat with its messages, the 24-hour window, which number a message goes out from |
| `templates.py` | Message templates of Meta: reading, filling and sending them |
| `bot/words.py` | The bot's fixed questions and answers |
| `bot/language.py` | The customer's language: telling it from the chat, answering in it |
| `bot/team.py` | Handing a chat to the team |
| `bot/learning.py` | What the bot learned from the team's own replies |
| `bot/names_list.py` | The names of an order with many pieces: asking for the missing ones with their numbers, reading a typed or numbered list, front and back |
| `bot/keep_names.py` | New names, charms and colours next to the saved ones: a short answer never takes the place of a longer list; not clear which piece: ask |
| `bot/charm.py` | Charms in a chat: which one was meant, the chart picture, charms out of stock |
| `bot/extra_pens.py` | Extra pens (Rs 40): when a customer really asks for one, how many are still to pay, what they are told |
| `bot/product.py` | Which product a chat is about, what it needs, and sets of items |
| `bot/details.py` | What is still missing for an order, asking for it, reading a typed answer without AI |
| `bot/screenshots.py` | Reading order screenshots |
| `bot/form_charm.py` | A charm written in the chat after a form without one: put on its own item, or left for the team when it isn't clear |
| `bot/form.py` | A filled order form becomes saved orders |
| `bot/which_order.py` | Which order a message is about |
| `bot/reading.py` | Reading the order details out of a whole chat with AI |
| `bot/inquiry.py` | A question that isn't about the order's details: sorted by AI, handed to the team |
| `bot/ask_ai.py` | One turn of the bot with AI: what it is told, what comes back |
| `bot/payment.py` | The payment QR, gift wrap, a payment screenshot |
| `bot/menu.py` | The menus of the BOT Rule and what each tap does |
| `bot/detail_asks.py` | Asking for a detail that is missing when the label is made |
| `bot/colours_out.py` | Colours out of stock |
| `bot/follow_up.py` | After an order is saved: changes, another piece, a new or bulk order |
| `bot/message.py` | One message while the bot answers it, with what is known about the chat |
| `bot/first_answers.py` | The answers that need no order details: language, forms and buttons, menus, a greeting, the charm chart, delivery and photos |
| `bot/collect.py` | Collecting an order's details: which order, its Order ID, the set, the name and the charm |
| `bot/save_order.py` | Saving the order the bot collected, and telling the customer |
| `bot/reply.py` | `handle_bot_message()`: every message goes through the list `STEPS`, one step per rule, until one answers it |
| `bot/unanswered.py` | What the bot can't read or leaves without an answer (a voice note, a photo, a link): marked for the team |
| `bot/late.py` | A message that arrives long after it was sent (our server was off): no second answer, nothing newer changed, what is new goes to the team |
| `bot/incoming.py` | What WhatsApp sends us: saved first, then handled, and handled again after a crash |
| `pages/account.py` | Login, first-time setup, Settings > Account: profile, password, how long a login lasts, login history |
| `pages/two_step.py` | The phone code: the second step of a login, connecting a phone, opening the sensitive settings, backup codes |
| `pages/staff_logins.py` | Settings > Employee access and Developer: logins, passwords, permissions, which pages they see |
| `pages/password_reset.py` | A forgotten password: the email with a link, choosing a new one |
| `pages/prices.py` | Direct order price |
| `pages/products.py` | Products: SKUs, custom charms, colours, sets, and the listings of every shop |
| `pages/settings.py`, `pages/numbers.py` | Settings and the WhatsApp numbers (add / edit / pause / delete / check with Meta; tokens encrypted at rest) |
| `pages/orders.py`, `pages/customers.py`, `pages/extract.py` | Orders and the dashboard, the Database page, WhatsApp Extract |
| `pages/label_record.py`, `pages/scan.py`, `pages/packets.py` | Label Record and the connection to the Business OS, Scan to Chat, packets scanned out and back |
| `pages/templates.py`, `pages/media.py`, `pages/team.py`, `pages/chat_export.py` | In Chats: templates, photos and files, the team's own posts, exporting a chat |
| `pages/labels.py` | Label Studio: `/api/pdf/analyze`, `/api/pdf/annotate` |
| `pages/chats.py` | The list of chats, one chat with its orders and switches, sending a message |
| `pages/inquiries.py`, `pages/customer_data.py`, `pages/saved_contacts.py` | Team Inquiry Chat, Customer Order Data, saved contacts |
| `pages/bot.py` | The WhatsApp Bot page: trying a screenshot or a message, what the bot learned |
| `pages/webhook.py` | The addresses WhatsApp calls |
| `server.py` | Start-up (`server:app`): connects the database, loads what is held in memory, starts the workers, takes in every page |

Files with rules only, used by many of these: `charms.py`, `catalogue.py`, `label_text.py` (what a marketplace label says), `order_names.py` (the names in an order), `label_fit.py` (which name goes on which piece), `box_names.py` (several names in one box of pencils), `engraving.py` (the laser's lists), `order_form.py`, `query_form.py`, `bot_rule.py`, `label_pdf.py`, `label_orders.py`, `customers.py`, `employees.py`, `direct_price.py`, `product_search.py`, `emojis.py`, `label_sync.py`, `watch.py`, `less_data.py` (answers go out compressed, and empty when the browser already has the same one).

Tests use the app through `tests/whole_app.py`, which finds a function in whichever file it lives and replaces it everywhere at once.

At the start `server.py` creates the asyncpg pool (optionally in `DB_SCHEMA`), runs `schema.sql` (idempotent), loads the in-memory copies (`ACCOUNT`, `SETTINGS`, `WA_ALL` / `WA_NUMBERS`, `CATALOGUE`, reloaded after every change, single process), imports legacy `WA_*` numbers once, and starts seven workers: waiting chat reads and bot replies, names on screenshots, learning, the order form at Meta, waiting webhooks, labels for the Business OS, and asking it for its new SKUs and photos (every 3 hours).

CORS exposes the headers the frontend reads, such as `X-Matched-Pages`, `X-Not-Found-Pages` and `Content-Disposition`.

Every route sits under the `/api` prefix. There are three routers:
- `public`, with no login: `/`, `/health`, `/auth/config`, `/auth/login`, `/auth/forgot`, `/auth/reset`, and the WhatsApp webhook `GET`/`POST /wa/webhook`.
- `session`, which accepts any valid token: `/auth/me`, `/account/setup`, `/account/password`.
- `api`, which needs a full-access token on every route.

### Database access

- `asyncpg.create_pool(DATABASE_URL, statement_cache_size=0, ...)`. Statement caching is off so the pool also works behind Supabase's transaction pooler (PgBouncer), which doesn't support prepared statements.
- A per-connection `init` registers JSON codecs, so `jsonb` columns come back as Python dicts.
- Rows are turned into plain dicts by `row_dict()`, which also converts `datetime` to an ISO-8601 string. The API never exposes database internals; every record is identified by its own `id` string (a UUID4).
- SQL is always parameterized (`$1, $2, …`). The only dynamic SQL is the `UPDATE` column lists in `PATCH /orders/{id}`, `update_account()` and `PATCH /wa/numbers/{id}`, and their column names come from code, never from request data.
- Optional `DB_SCHEMA` sets the connection `search_path` to a separate schema (created if missing). The tests use it to run against a throwaway `charm_test` schema in the production database without touching real tables.

### Authentication

One owner account (single-row `account` table) with name, email and a scrypt password hash.

```
POST /api/auth/login {email, password}
   ├─ 10 failures from one IP in 15 min -> 429 (in-memory counter; resets on restart)
   ├─ RESET_PASSWORD set and matches             -> scope "password" (or "setup" if never set up)
   ├─ account not set up: ADMIN_PASSWORD matches -> scope "setup"   (first login only)
   ├─ email matches (case-insensitive) and scrypt password verifies -> scope "full"
   └─ otherwise -> 401, recorded in login_events

token = base64url({"sub":"owner","scope":…,"iat":…,"exp":…}) + "." + base64url(HMAC-SHA256(key, payload))
key   = HMAC-SHA256(AUTH_SECRET, "charm-studio:v2:" + password_hash + ":" + token_version)
exp   = session_days (1/7/30/90) for "full"; 1 hour for "setup" / "password"

require_session(): any valid token          require_full(): scope must be "full" (else 403)
```

- **Scopes:** a `setup` token can only call `/account/setup` (name, email, new password). A `password` token, from `RESET_PASSWORD`, can only call `/account/password` without the old password. Both then return a fresh full token.
- **Revocation:** the key includes the password hash and `token_version`. Changing the password, resetting it, finishing setup, or "log out all other devices" (which bumps `token_version`) invalidates every earlier token. The endpoints that do this return a new token, so the current device stays logged in.
- **Email reset:** `POST /auth/forgot` always gives the same reply (no account enumeration), rate-limited to 5 per IP per 15 minutes. If the email matches and `RESEND_API_KEY` is set, it stores the SHA-256 of a random token (30-minute expiry) in `password_resets` and emails `FRONTEND_URL/reset-password?token=…` through the Resend API. If `FRONTEND_URL` isn't set, it uses the request's `Origin`, but only when that origin is allowed by CORS. `POST /auth/reset` accepts each token once, then deletes every other pending link.
- **Password rules** (`password_problem`, mirrored in `src/lib/session.js` for instant feedback): 8–128 characters, not in a short list of common passwords, at least 3 distinct characters, not equal to the email.
- **Fails closed:** without `AUTH_SECRET` (32+ chars), or before setup without `ADMIN_PASSWORD` or `RESET_PASSWORD`, protected routes return 503. Unedited `<placeholder>` values count as unset.
- **Frontend:** `src/lib/auth.js` stores the token in `localStorage` (memory fallback). An axios interceptor adds `Authorization: Bearer …`, and any 401 outside the public auth routes fires a logout event. `App.js` reads `/auth/me` and shows Login, AccountSetup (setup or password scope), or the app. `/reset-password` renders without logging in.
- **Downloads:** CSV export and the annotated PDF are fetched through axios as blobs so they carry the token.
- **Webhook:** `/api/wa/webhook` has to stay public because Meta calls it. The handshake is protected by `WA_VERIFY_TOKEN` or a per-number verify token; payload signatures aren't checked yet (see the gaps below).

### Data model

```
orders                                   wa_conversations                         wa_events
───────────────────────────────          ─────────────────────────────────        ──────────────────────
id            text  PK (uuid4)           business_number_id text  ┐ PK            message_id  text PK
order_id      text  (Meesho/Flipkart)    customer_phone     text  ┘               received_at timestamptz
product_name  text  (name to print)      step               int   (0..3)
charm         text                       fields             jsonb (answers so far)
notes         text                       started_at         timestamptz
source        text  manual|ai|csv|whatsapp  updated_at      timestamptz
channel       text  (WA number name)
customer_phone text (digits only; links to Chats)
order_date    date (Meesho/Flipkart order date from chat or label; NULL = unknown)
confirmed_at  timestamptz (last confirmation template sent)
created_at    timestamptz
```

- `orders.order_id` is **not unique**: the same marketplace ID can be recorded twice, for example once from a chat and once by hand. Label matching uses the newest matching order first (orders are loaded `ORDER BY created_at DESC`; exact matches are ranked ahead of fuzzy ones).
- `wa_conversations` holds one row per customer per business number, only while a bot conversation is in progress. The row is deleted when the order is saved.
- `wa_events` is the dedupe log for incoming WhatsApp message IDs.

```
wa_messages                                    wa_contacts
───────────────────────────────────────        ─────────────────────────────────────
id text PK (uuid4)                             number_label, customer_phone  PK
number_label, customer_phone                   name (WhatsApp profile name)
direction  in|out                              last_message_at, last_inbound_at
kind, body                                     last_preview, unread
                                               (unread resets when opened)
status  received|sent|delivered|read|failed
source  customer|bot|staff|phone_app
error, created_at
media_id, media_mime, media_name (photos, voice notes, files)
```

- `wa_messages` is every message in and out, including replies sent from the WhatsApp Business phone app (coexistence `smb_message_echoes`). Status updates only move forward (`sent → delivered → read`, or `failed`).
- `wa_contacts` is one row per chat, for the Chats list. `last_inbound_at` drives the 24-hour reply window.
- `wa_numbers` also has `provider` (`meta` | `360dialog`), `bot_mode` (`ask` | `read` | `off`), `webhook_key` (the secret in a 360dialog number's webhook URL) and `waba_id` (Meta only: the WhatsApp Business Account that owns the number's templates). Deleting a number keeps its message history.

```
account (1 row)               wa_numbers                         app_settings          login_events        password_resets
──────────────────────        ───────────────────────────        ──────────────        ───────────────     ────────────────
id            = 1             id               text PK           key   text PK         id bigserial PK     token_hash text PK
name, email                   label            text UNIQUE       value jsonb           at, ip, user_agent  expires_at
password_hash (scrypt)        display, phone_id (UNIQUE)          (shop, bot, labels,   method, success     used_at
token_version, session_days   token_enc        AES-GCM "v1:…"      wa_env_imported)     (kept 90 days)
password_changed_at           token_last4, verify_token_enc
                              active (pause)
```

- `wa_numbers.label` is the number's name. It's also the conversation key (`wa_conversations.business_number_id`) and the order `channel`. Renaming a number moves its in-progress chats; old orders keep the old name.
- Tokens are encrypted with `SecretBox` (AES-256-GCM, key = HMAC-SHA256(`AUTH_SECRET`, "charm-studio:secrets")). If `AUTH_SECRET` changes, they can't be decrypted: the number shows "Re-enter token" and is skipped by the bot.
- All tables have Row Level Security enabled with no policies. That blocks Supabase's public REST API (anon or authenticated keys). The backend connects as the table owner, which RLS doesn't restrict.

### AI provider layer

```
claude_text(system, user, max_tokens, effort)
   │
   ├─ AI_PROVIDER=anthropic ─> AsyncAnthropic(api_key=ANTHROPIC_API_KEY)
   │                           beta.messages.create(model=claude-sonnet-5-5,
   │                             betas=[server-side-fallback-2026-07-01],
   │                             extra_body={fallbacks:"default", output_config:{effort}})
   │                           stop_reason == "refusal"  ->  RuntimeError
   │
   └─ AI_PROVIDER=ollama ────> AsyncAnthropic(base_url=OLLAMA_BASE_URL, auth_token=OLLAMA_API_KEY,
                                 anthropic-version: 2023-06-01)
                               messages.create(model=OLLAMA_MODEL)   # no Anthropic-only extras
```

- Both providers go through the Anthropic SDK; only the base URL, auth and model change. Ollama exposes an Anthropic-compatible `/v1/messages` endpoint.
- Passing an explicit `auth_token` to the Ollama client stops the SDK from reading `ANTHROPIC_API_KEY` from the environment, so the Anthropic key is never sent to Ollama.
- The client is created lazily on the first AI call, so the app starts and every non-AI feature works without any AI key.
- `parse_json_any()` handles replies wrapped in Markdown fences or surrounded by stray prose, and `_clean_row()` normalizes each row to the four string fields.

### Frontend

```
src/
  index.js, App.js            Auth state machine + Router: / /orders /extract /labels /bot /settings, /reset-password
  lib/api.js                  axios instance (baseURL = REACT_APP_BACKEND_URL + /api) and one function per endpoint
  lib/auth.js, lib/session.js token storage; SessionContext (me, settings); client-side password rules
  lib/utils.js                cn(), date helpers, emptyOrder()
  components/Layout.jsx       fixed sidebar (desktop) / top bar and drawer (mobile), <Outlet/>
  components/common.jsx       PageHeader, StatCard, SourceBadge, EmptyState, EditableRows
  components/ui/              shadcn-style primitives on Radix: button, primitives (input, card, badge,
                              switch, table, alert…), overlays (dialog, confirm, tabs, accordion, select)
  components/AuthShell.jsx    card layout for Login, AccountSetup, ResetPassword; PasswordInput.jsx
  components/StickerPreview.jsx  a small label with the box in the chosen corner (Label Studio and Settings)
  pages/                      one file for each page: Dashboard, Chats (also Important Chat/Order and Required
                              Order Booking), ScanChat, Orders, LabelStudio, Products, Database, Settings, Login…
  pages/chats/                the pieces of the Chats page: ConversationList (the list), Thread (one open chat, also
                              on Scan to Chat) with ThreadHeader, MessageList and ReplyForm, and OrdersPanel with
                              OrderEditor, PendingEditor and ComboOrderForm; format (times, links), select (ticks)
  pages/labels/               the pieces of Label Studio: UploadBox, PageCard (one label), OverrideDialog (its order),
                              LabelPreview and PreviewDialog, NewSkus, SavedInBusinessOs, notes
  pages/orders/               the pieces of the Orders page: NewOrder (the form), OrderFilters and dates, OrderRow (one order,
                              saved or being changed), ImportCsv, OrderSheetDialog
  pages/settings/             one file for each tab: AccountTab, WhatsAppNumbersTab, ShopBotTab, LabelsTab, SecurityTab…
```

- State is mostly local to each page (`useState`). The logged-in account and app settings live in `SessionContext` (used by the sidebar, Settings and Label Studio defaults).
- `EditableRows` is the shared preview grid for AI results and CSV imports: rows stay editable until the user clicks Save, which calls `POST /orders/bulk`.
- The theme lives in `tailwind.config.js`: `forest` `#2D4A22`, `terracotta` `#D97757`, `cream` `#F7F5F0`, Manrope for headings and IBM Plex Sans for body text.
- Every interactive element has a `data-testid`.

## Key flows

### 1. Manual order and CSV import

```
Orders page ──POST /api/orders──────────────> INSERT orders (source=manual)
CSV file ──Papa Parse in browser──> preview (EditableRows) ──POST /api/orders/bulk──> INSERT … (source=csv), one transaction
```

The CSV is parsed client-side, and header aliases are mapped to the four fields (`order_id`/`sub order no`, `name`/`print name`, …). The server only ever receives clean JSON.

### 2. AI extraction from WhatsApp chats

```
Paste text ──POST /api/extract──> claude_text(EXTRACT_SYSTEM, text) ──> parse_orders() ──> {orders}

Chat .txt ──POST /api/extract/bulk-file──> chunk_text(~15,000 chars, split on line boundaries)
                                         ──> asyncio.gather(claude_text per chunk), at most 3 at a time
                                         ──> merge ──> dedupe_orders(by normalized order_id;
                                                       later non-empty fields fill earlier blanks)
                                         ──> {orders, chunks_processed, duplicates_removed}

Either way: the preview stays editable in the browser ──POST /api/orders/bulk──> source=ai
```

Nothing is saved until the seller reviews the rows and clicks **Save all**.

### 3. PDF Label Studio

```
Upload PDF ──POST /api/pdf/analyze──────────────────────────────────────────────────────────┐
   for each page:  page.get_text()  ──>  detect_ids()  ──>  match_orders(ids, ALL orders)   │
                   status = matched | not_found | no_id                                     │
                   thumbnail = PNG at 0.5 zoom, base64                                      │
   <── {summary, pages[]} ──────────────────────────────────────────────────────────────────┘

The seller optionally assigns an order to a page by hand (overrides: page -> order uuid), or
creates a new order pre-filled with the detected ID.

Generate ──POST /api/pdf/annotate (file, position, skip_unmatched, font_size, overrides)──>
   for each page:  override ?? first match
     matched   -> green "CUSTOMISATION" box: Name / Charm / Notes; label's printed order date saved if missing
     unmatched -> red "ORDER NOT FOUND" box with the detected ID (unless skip_unmatched)
   build_label_pdf lays the pages out for printing (see Layout below)
   <── application/pdf + X-Matched-Pages + X-Not-Found-Pages + X-Order-Dates-Saved
```

**ID detection** (`detect_ids`) uses the Meesho and Flipkart patterns first; only if neither matches does it take the number after "Order No." / "Order Id" (10+ digits, for other channels), and only then any long number. A shorter hit inside a longer one is dropped (the `_1` form replaces the bare purchase-order number), and hits 6+ digits shorter than the longest one on the page are dropped too (SKU codes like `1671380291_8` under the "Order No." heading, courier AWB numbers). Checked on 438 real label pages: every page's first ID was the right one.

| Pattern | Marketplace | Example |
|---|---|---|
| `\b\d{10,}[_-]\d{1,}\b` | Meesho sub-order number | `123456789012_1` |
| `\bOD\d{15,}\b` (case-insensitive) | Flipkart order ID | `OD123456789012345678` |
| `\b\d{13,}\b` | fallback long numeric | `9876543210123456` |

**Matching** (`ids_match`): both IDs are normalized (non-alphanumerics removed, uppercased). They match if they are equal, or if the shorter one is at least 8 characters long and any 8-character run of it appears in the longer one. All orders are loaded once per request and matched in memory.

**Layout** (`build_label_pdf`), per page:
- **A4 label + invoice pages** (Meesho: up to the "Product Details" row; Flipkart: up to "Printed at / Not for resale"): `label_bottom` finds where the label ends (the border line under it). A new page shows the label, then the box `BOX_GAP` (8 pt) below it, then the rest of the original page moved down (`show_pdf_page` with clips; shrunk only if it wouldn't fit).
- **Small labels** (narrower than 400 pt, e.g. Flipkart 4x6 at 221x360): four per A4 sheet in a 2x2 grid at full size, each with its box 8 pt below, plus light dashed cut guides. Labels too big for a quarter sheet stay on their own page with the box right under their content (`page_content_boxes`), and the page is made taller only if there's no room.
- **Anything else**: `draw_sticker` looks for empty space nearest the chosen corner using a map of text, images and barcodes (thin filled bars grouped in crowds are barcodes; lone thin bars are table rules), and only as a last resort uses the corner itself.

Boxes are white with a thin border, a filled header strip and Helvetica text; lines are cut to fit with `...` (base-14 Helvetica can't draw `…`).

### 4. WhatsApp bot

```
Meta ──POST /api/wa/webhook──> respond 200 immediately ── BackgroundTask: process_webhook(body)
   for entry.changes[].value:
     cfg = WA_NUMBERS[value.metadata.phone_number_id]   (unknown or paused number -> ignore)
     for each text message:
        INSERT wa_events(message_id) ON CONFLICT DO NOTHING   (duplicate delivery -> skip)
        handle_bot_message(cfg, from, text)

handle_bot_message: the steps of STEPS (bot/reply.py) one after the other, until one has answered
   no answer at all     group or saved contact, a chat staff paused or are writing in
   not about an order   the reply to something we asked, "thanks", the language, an S- code, a filled form or a tapped
                        button, "change / query", a new chat (start menu), "hi", "restart", the charm chart, delivery and
                        photo questions, a question for the team
   a saved order        the change or extra goes on it, or its question is answered (bot/follow_up.py)
   an order's details   screenshot -> product, Order ID, set; the AI reads the message (patterns without it) -> fields
                        an order that is here already -> fill it, "updated"
                        nothing is missing            -> save the order, DELETE the conversation, send the summary
                        else                          -> UPSERT wa_conversations(step, fields), ask for what is missing

Replies: POST https://graph.facebook.com/{WA_GRAPH_VERSION}/{phone_id}/messages  (Bearer token)
```

Steps: `order_id → product_name → charm → notes`. `notes` counts as answered even when empty; the other steps need a value.

Routing is by `phone_number_id` only, so several business numbers can share one deployment and one webhook URL. Each order records which number it came from in `channel`.

`GET /api/wa/webhook` handles Meta's verification handshake. It echoes `hub.challenge` when `hub.verify_token` matches `WA_VERIFY_TOKEN` or any saved number's verify token.

**Bot modes.** `ask` is the flow above. `read` never messages customers: each incoming message sets `wa_contacts.read_due_at` to now + `READ_DEBOUNCE_SECONDS` (default 20), pushing it back with every new message. A worker started with the app (`read_worker`) checks every few seconds for chats that are due, claims each one with a conditional `UPDATE ... WHERE read_due_at = <the value it saw>` (so a newer message or a second instance can't cause a double read), and reads it; a failed read is retried up to 3 times, 2 minutes apart (`read_attempts`). Because the schedule is in Postgres, reads waiting during a restart or deploy run when the app comes back. When the chat goes quiet, the AI reads the recent messages with `CHAT_EXTRACT_SYSTEM` (or the regex `detect_ids` when no AI is set up) and `save_extracted_order` creates orders or fills only *blank* fields of existing ones, so staff edits win. `off` only records messages.

**360dialog.** Same message JSON as Meta, sent to `D360_BASE_URL` (`https://waba-v2.360dialog.io`) `/messages` with a `D360-API-KEY` header. Its webhooks aren't signed, so each number gets `POST /api/wa/webhook/n/{number_id}/{webhook_key}` with a random key; adding a number sets it through `POST /v1/configs/webhook`. Payloads use Meta's `entry[].changes[].value` shape; a flat `value` is accepted too.

**Chats (inbox).** `/api/inbox/*` reads `wa_contacts` and `wa_messages`. Staff replies go through `send_wa(..., source="staff")` and are refused with 409 outside the 24-hour window.

**Media.** Incoming photos, videos, voice notes, stickers and documents keep WhatsApp's `media_id`, mime type and file name in `wa_messages`; the caption (or file name) is the body, so captioned photos also feed the read-only bot. `GET /api/inbox/media/{message_id}` fetches the file on demand (Meta: `GET /{media_id}` for a short-lived URL, then download with the bearer token; 360dialog: `GET {D360_BASE}/{media_id}`, then the same URL with `lookaside.fbsbx.com` swapped for the 360dialog host and the API key) and keeps up to 40 MB in an in-memory cache. Files aren't copied to our database, so they disappear when WhatsApp drops them (about 30 days). `POST /api/inbox/send-media` uploads the file (`POST /media`), sends it by id, and caches the bytes so the sent copy shows immediately. The browser loads files with the login token and turns them into `blob:` URLs.

**Templates.** `GET /api/inbox/templates` loads the number's templates (Meta: `GET /{waba_id}/message_templates`; 360dialog: `GET /v1/configs/templates`), cached 5 minutes per number. `normalize_template` keeps the text header, body, footer and button labels, lists the blanks (`{{1}}` positional or `{{name}}` named), and marks a template unsendable if it isn't approved, has a media header, or has a link button with a variable. `POST /api/inbox/send-template` checks every blank is filled (WhatsApp rejects new lines in variables, so whitespace is collapsed), sends `type: template` through `send_payload` (which records it in `wa_messages` with `kind = template` and the filled-in text), and sets `orders.confirmed_at` when an `order_id` is given. Templates don't reopen the 24-hour window. Which order field fills each blank is chosen in the browser and remembered in `app_settings.templates` (`maps["name|language"]`); typed text is never remembered as-is.

**Late replies.** `app_settings.templates.late_reply` names a template whose saved mapping contains the `{message}` token. `POST /api/inbox/send` checks the window with `reply_window_open`; when it's closed and a late-reply template is set (`late_reply_template_name()`, also returned as `number.late_reply` in the thread so the composer stays enabled), `send_late_reply` fills the blanks server-side from the contact name (default "there"), the customer's newest order, the shop name and the typed text, then sends through the same `deliver_template` used by `send-template`. A blank whose value is empty returns 409 rather than sending an incomplete template. The frontend polls: the chat list every 5 s, an open chat every 4 s, the unread badge every 15 s.

Numbers are managed in Settings (`/api/wa/numbers`). Adding a number or changing its token or phone ID first calls `GET graph.facebook.com/{version}/{phone_id}` with the token. A rejection returns **424**, and the UI offers "Save anyway" (`skip_check`). The check also fills in the display number.

## Configuration

All configuration comes from environment variables: `backend/.env` locally and the Variables page of the Railway service in production. Nothing is hard-coded.

| Variable | Used for |
|---|---|
| `DATABASE_URL`, `DB_POOL_SIZE` | Supabase connection (Session pooler URI) and pool size |
| `CORS_ORIGINS`, `CORS_ORIGIN_REGEX` | allowed frontend origins; the regex is for Vercel preview URLs |
| `AI_PROVIDER` | `anthropic` (default) or `ollama` |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `ANTHROPIC_EXTRACT_MODEL`, `ANTHROPIC_EXTRACT_EFFORT` | Claude: the key, the model for the WhatsApp bots, the model for WhatsApp Extract (default `claude-sonnet-5-5`) and its optional effort (`low`-`max`) |
| `OLLAMA_API_KEY`, `OLLAMA_MODEL`, `OLLAMA_BASE_URL` | Ollama Cloud or a self-hosted server |
| `WA_GRAPH_VERSION`, `WA_VERIFY_TOKEN` | WhatsApp Cloud API version, webhook verify token |
| `WA_NUMBERS`, `WA_<ID>_*` | legacy; imported into Settings once |
| `AUTH_SECRET` | signs logins and encrypts saved tokens (32+ chars); don't change once numbers are saved |
| `ADMIN_PASSWORD` | first login only (account setup) |
| `RESET_PASSWORD` | emergency login that forces a new password; remove after use |
| `RESEND_API_KEY`, `RESEND_FROM`, `FRONTEND_URL` | password reset emails and where their links point |
| `DB_SCHEMA` | optional separate Postgres schema (testing) |
| `PUBLIC_BASE_URL` | optional override for the public URL used for webhook callbacks |
| `READ_DEBOUNCE_SECONDS` | read-only bot: quiet time before reading a chat (default 20) |
| `D360_BASE_URL` | 360dialog API base (default `https://waba-v2.360dialog.io`) |
| `REACT_APP_BACKEND_URL` (frontend) | API base URL, baked into the bundle at build time |

## Deployment

```
GitHub (celedhub-dot/charm-studio, branch main)
   ├──> Railway service (Root Directory /backend, start and health check as in backend/railway.json)
   │      uvicorn server:app --port $PORT
   │      health check: GET /api/health  (runs SELECT 1)
   └──> Vercel project (Root Directory frontend)          CI=false npm run build -> build/
          frontend/vercel.json rewrites /(.*) -> /index.html
```

- The server moved from Render to Railway on 31 Dec 2026, because Render's free plan stops the app after 5 GB of traffic in a month. `render.yaml` still works for a server there.
- The screens' address of the server stands in `frontend/vercel.json` (build command) and, for the release check, in `.github/workflows/release.yml`. After a move: change both, then Meta's callback URL.
- `backend/.python-version` pins Python 3.11. Local development has also been run on Python 3.15, which is why `requirements.txt` uses plain `uvicorn`: the `[standard]` extras had no 3.15 wheels.
- Supabase's direct connection is IPv6-only, and neither Railway nor Render reaches it by default. Use the **Session pooler** URI.
- On Render, the free plan sleeps after about 15 minutes idle, so the first request after a sleep (including a WhatsApp webhook) takes about 30–60 s.

## Security model and known gaps

What's in place:
- **Password login** on every API route except health, login and the WhatsApp webhook, with signed, expiring tokens and a lockout after 10 wrong passwords (see [Authentication](#authentication)).
- Secrets live only in backend env vars; the frontend bundle contains just the API URL. Both `.env` files are git-ignored.
- RLS blocks Supabase's public REST API from reading the tables.
- Passwords are stored as scrypt hashes; reset links are stored only as SHA-256 hashes, expire in 30 minutes and work once.
- WhatsApp tokens are AES-GCM encrypted at rest and never returned by the API (only the last 4 characters).
- Recent logins and account changes are recorded in `login_events` and shown in Settings → Security.
- SQL is parameterized.

**Gaps still open:**

1. **Webhook payloads aren't verified.** `POST /api/wa/webhook` doesn't check Meta's `X-Hub-Signature-256` header, so a forged request could create orders. The fix is to verify an HMAC-SHA256 of the raw body using the Meta App Secret.
2. **Webhook processing isn't durable.** A message ID is recorded in `wa_events` *before* it is handled. If the process dies mid-handling (for example, Render restarts), Meta's retry is treated as a duplicate and that message is dropped. A queue, or marking events done only after handling, would fix it.

## Limitations and scaling notes

- **Label matching loads every order into memory** on each analyze or annotate request. That's fine up to tens of thousands of orders. Beyond that, filter in SQL first (for example, normalized `order_id` prefixes).
- **The fuzzy 8-character rule can produce false positives** between long numeric IDs that happen to share digits. When a page has more than one match, the UI flags it and the first match is used.
- **Analyze returns every page thumbnail as base64 inside one JSON response.** Very large PDFs (hundreds of pages) produce big responses and use a lot of memory on a small Render instance.
- **PDFs are processed fully in memory**, so the instance's RAM caps the upload size.
- **Pages with a `/Rotate` value aren't specially handled.** The sticker position is computed from `page.rect`, so check the output on rotated label layouts.
- **Helvetica can't draw non-Latin scripts** (Devanagari, for example); those names won't render on stickers.
- **`wa_events` grows forever.** A periodic `DELETE … WHERE received_at < now() - interval '30 days'` would keep it small.
- **One process, no background worker.** Webhook tasks run inside the web process.
- **The account, settings and number caches live in memory.** That's correct for one instance; running several instances would need them reloaded from the database on each request (or a pub/sub signal).
- **The login and reset rate limits are in memory** too, so they reset on restart and aren't shared between instances.

## Extension points

- **New marketplace ID formats**: add a regex to `ID_PATTERNS` (order matters; earlier patterns win).
- **New order fields**: update `schema.sql` (add a column with `ALTER TABLE … ADD COLUMN IF NOT EXISTS`), `ORDER_COLUMNS`, `build_order()`, `order_args()`, the Pydantic models, the extraction prompts, and the form and columns in `Orders.jsx`, `pages/orders/` (`NewOrder`, `OrderRow`, the CSV headings in `ImportCsv`) and `EditableRows`.
- **Another AI provider**: add a branch to `get_ai()` and `claude_text()`.
- **More bot steps**: extend `STEP_KEYS` and add an `ask_<step>` entry to `DEFAULT_SETTINGS["bot"]` and `BotSettingsIn`. Then add the field to `BOT_FIELDS` in `ShopBotTab.jsx` and `STEP_LABELS` in `WhatsAppBot.jsx`.
- **A new setting**: add a section or key to `DEFAULT_SETTINGS` and a Pydantic model with a `PUT /settings/<section>` route. Stored values are merged over the defaults, so older rows keep working.
