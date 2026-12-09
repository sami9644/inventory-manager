# Single-Shop Inventory & Sales Manager

A Python (Flask) and PostgreSQL (Supabase-compatible) inventory and point-of-sale (POS) application for a single shop. The **admin** manages everything on the website; **staff** check stock, receive goods, take stock out, count stock and record sales from a **Telegram bot**. Both use the same rules and the same database, so every change shows up everywhere immediately.

## How it works

| Who | Where | What they do |
| :--- | :--- | :--- |
| Admin (owner) | Website | Products, prices, stock in/out/count, sales, stock history, reports, managing staff |
| Staff | Telegram bot | 📦 Check stock · ⚠️ Low stock · ➕ Stock in · ➖ Stock out · 🔢 Count · 🛒 Sale |

* **Adding staff:** the admin adds a person on the **Users** page and sends them the invite link shown there. They open it in Telegram and tap **Start**; their account is then connected (each link works once).
* **Stock count:** enter the number counted on the shelf; the system records the difference.
* **Who did what:** every stock change and sale records the person and whether it came from the website or Telegram (Stock history, Dashboard, Reports).
* **Low-stock alerts:** staff with alerts switched on get a Telegram message when a product reaches its reorder level.

## Features

* **Admin Authentication:** Session-based admin login backed by environment credentials (`admin_user`, `admin_pass`) and protected via a `@login_required` decorator.
* **Product Catalog & CRUD:** Add, edit, list, and soft-delete products (`is_active = FALSE`) while preserving historical sales and stock logs.
* **Atomic Stock Movements:** `STOCK_IN`, `STOCK_OUT` and `ADJUSTMENT` (stock count) using row-level locks (`FOR UPDATE`) and full `stock_before` / `stock_after` audit trails.
* **POS Checkout (Form, JSON & Telegram):** Multi-item sales with `receipt_number`, `payment_method`, `tx_ref`, automatically deducting stock and logging `STOCK_OUT` movements.
* **Telegram Bot:** Button-driven bot for staff with invite-link onboarding, confirmations before every change, and low-stock alerts.
* **Users:** Add, edit, deactivate staff; create new invite links.
* **Reports:** Sales by day, payment methods, best sellers, activity per person, stock movement summary, low stock; CSV export.

## Tech Stack

* **Backend:** Python 3, Flask
* **Database:** PostgreSQL 13+ / Supabase (via `psycopg2-binary` with `RealDictCursor`)
* **Telegram:** Bot API over HTTPS (standard library only, no extra package)
* **Configuration:** `python-dotenv`
* **Frontend:** HTML5 (Jinja2 templates), CSS, JavaScript

## Project Structure

```text
.
├── app.py                  # Flask website: one route per page/action
├── inventory.py            # Shared rules for stock, sales, staff, reports + database helpers
│                           #   (used by app.py AND bot.py, so both behave the same)
├── bot.py                  # Telegram bot for staff (run: python bot.py)
├── telegram_api.py         # Small Telegram Bot API client
├── schema.sql              # Original tables and indexes
├── migrations/             # Database changes to run after schema.sql, in order
├── templates/
│   ├── base.html           # Page skeleton shared by every page
│   ├── layouts/app.html    # Sidebar + top bar for signed-in pages
│   ├── partials/           # Reusable pieces: flash messages, icons
│   └── *.html              # One template per page (dashboard, products, new_sale, users, reports…)
├── static/
│   ├── css/main.css        # Colors, forms, buttons, cards, tables, dialogs (shared by all pages)
│   ├── css/layout.css      # Sidebar + top bar
│   ├── css/pages/          # Styles used by a single page
│   ├── js/core/            # Shared by pages: ui.js (helpers, confirm pop-up), app-shell.js (phone menu)
│   ├── js/pages/           # One script per page
│   └── images/
├── dev/                    # Local practice database (development only)
├── .env.example            # Every setting, explained; copy to .env
└── requirements.txt
```

**Where to change things**

| To change… | Edit |
| :--- | :--- |
| A stock, sale or staff rule (applies to web **and** Telegram) | `inventory.py` |
| A web page's URL, form handling or data | `app.py` (route) + `templates/<page>.html` |
| How a page looks | `static/css/pages/<page>.css`, or `static/css/main.css` for shared parts |
| What a page does in the browser | `static/js/pages/<page>.js` |
| A bot message or button | `bot.py` |
| The database structure | a new file in `migrations/` (never edit an applied one) |

## Database Schema Overview

1. **`products`**: SKU, name, description, `unit_price`, `cost_price`, `current_stock`, `reorder_level`, `is_active`.
2. **`stock_movements`**: Ledger of every `STOCK_IN`, `STOCK_OUT` and `ADJUSTMENT` with `quantity_delta`, `stock_before`, `stock_after`, `reason`, `reference_code`, plus `staff_id`, `source` (`web` / `telegram`), `client_ref` (one-time form ID) and `sale_id` (set only on the stock-out written by a sale, so reports tell sales from manual removals without reading the reason text).
3. **`sales`**: `receipt_number`, `payment_method` (`CASH`, `CARD`, `MOBILE_MONEY`, `BANK_TRANSFER`, `OTHER`), `tx_ref`, `total_amount`, `sold_at`, plus `staff_id` and `source`.
4. **`sale_items`**: Line items (`sale_id`, `product_id`, `quantity`, `unit_price`, generated `line_total`).
5. **`staff`**: People who use the bot: name, phone, `is_active`, `low_stock_alerts`, Telegram link (`telegram_user_id`, `invite_code`). Added by `migrations/001_staff_and_telegram.sql`.

`staff_id` is empty for actions the admin takes on the website.

## Setup & Installation

### 1. Install Python Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and fill it in (every setting is explained there):

```env
DATABASE_URL=postgresql://postgres.[your-project-ref]:[your-password]@aws-0-[region].pooler.supabase.com:6543/postgres
admin_user=admin
admin_pass=a-strong-password           # 8+ characters, not "admin"/"admin123"/"password"
SECRET_KEY=...                         # python -c "import secrets; print(secrets.token_hex(32))"
APP_TIMEZONE=Africa/Addis_Ababa        # the shop's time zone (default UTC)
APP_ENV=production                     # use "development" only on your own computer
TRUST_PROXY=1                          # number of proxies in front of the app (Render, Railway, Nginx: 1); 0 = none
TELEGRAM_BOT_TOKEN=123456789:AA...     # from @BotFather
TELEGRAM_BOT_USERNAME=your_shop_bot    # the bot's username, without @
```

**The website refuses to start in production** if `SECRET_KEY` is missing, `admin_pass` is weak, or `DATABASE_URL` is missing; the error says exactly what to fix.

### 3. Apply the Database Schema

**Existing database (already has products/sales):** run only the migrations, once each and in order, in the Supabase SQL Editor:

```bash
psql "$DATABASE_URL" -f migrations/001_staff_and_telegram.sql
psql "$DATABASE_URL" -f migrations/002_link_sale_stock_movements.sql
```

**New database:** run `schema.sql`, then every file in `migrations/` in order.

`001` adds the `staff` table, `staff_id` / `source` / `client_ref` columns and database checks (every stock change must add up; `source` is `web` or `telegram`). `002` adds `sale_id` to `stock_movements` and links existing sales to their stock-outs (matched by receipt number **and** product). Both only add things, change no existing values, run as one transaction (all or nothing) and are safe to run twice. The bot refuses to start until both are applied.

### 4. Create the Telegram Bot (once)

1. In Telegram, open **@BotFather** and send `/newbot`.
2. Choose a name (e.g. *Shop Inventory*) and a username ending in `bot` (e.g. `myshop_inventory_bot`).
3. Copy the token it gives you into `.env` as `TELEGRAM_BOT_TOKEN`, and the username as `TELEGRAM_BOT_USERNAME`.

### 5. Run the Website and the Bot

Run both, each in its own terminal:

```bash
python app.py     # website at http://127.0.0.1:5000
python bot.py     # Telegram bot (keep it running)
```

In production run the website with `gunicorn app:app` and keep `python bot.py` running as a background worker (e.g. a Render/Railway "worker" service or a systemd service). Only run **one** copy of the bot. Never run `app.py` with `FLASK_DEBUG=1` on a server.

## Production Checklist

- [ ] HTTPS in front of the site (login cookies are only sent over HTTPS in production).
- [ ] Strong `admin_pass` and a random `SECRET_KEY` in `.env`. `.env` is ignored by git (only `.env.example`, with placeholders, is committed).
- [ ] `APP_TIMEZONE` set to the shop's time zone; `TRUST_PROXY=1` if behind one proxy (the app refuses to start in production with an invalid value).
- [ ] Migrations `001` and `002` applied, in order.
- [ ] Website (`gunicorn app:app`) and exactly one bot (`python bot.py`) running.
- [ ] Supabase backups enabled (Project Settings → Database → Backups).
- [ ] **Rotate credentials that were ever committed.** `.env` was tracked in git until this change, so the Supabase database password, `admin_pass` and `SECRET_KEY` from it are in the repository history: change all three (Supabase → Database → Reset password; new `admin_pass`; new `SECRET_KEY`, which also signs everyone out).

### Built-in protection

| Area | What the app does |
| :--- | :--- |
| Sign-in | Constant-time password check; throttled per address **and** per username: 5 free failures, then each attempt waits 1, 2, 4… up to 60 seconds (attempts while waiting aren't counted, so the real admin never waits more than a minute); new session at login; sessions expire after 12 hours |
| Cookies | `HttpOnly`, `SameSite=Lax`, `Secure` in production |
| Forms | CSRF token on every form (JSON API: send it in the `X-CSRF-Token` header); sign-out is a POST |
| Pages | Content-Security-Policy, no framing (clickjacking), `nosniff`, private pages not cached |
| Stock | Row locks in a fixed order (no overselling, no deadlocks); database checks that every change adds up and stock never goes negative |
| Double submits | Each sale / stock form and bot action carries a one-time ID; sending it twice saves it once and the second request is told "already saved" (checked before the stock rules and again under the row lock; a unique constraint is the final guard) |
| Telegram | Only linked, active staff; one-time invite links; confirmation before every change; each action has a one-time ID; a sale is only recorded at the prices the staff member confirmed (if a price changed, the new total is shown and confirmed again); if the confirmation message is lost, tapping Confirm again says it was already saved |
| Errors | Friendly pages (404, expired form, database unavailable, unexpected error); details go to the server log, never to the page; out-of-range dates in URLs fall back to the default instead of failing |
| Exports | CSV cells starting with `=`, `+`, `-`, `@` are neutralised so spreadsheets don't run them as formulas |

### Known limits (by design, to keep things simple)

- The Products and New sale pages list every product on one page: comfortable up to roughly 1,500 products. A larger catalogue would need server-side search and paging on those two pages.
- Failed sign-in counts are kept in memory per worker process, so with several gunicorn workers each worker throttles separately (still at most a 60-second wait).
- Bot conversations are kept in memory: if the bot restarts, someone in the middle of an action simply starts it again.

## Trying It Locally With Practice Data

`dev/` contains a local PostgreSQL (PGlite, runs in Node.js), so you can try everything without touching Supabase. It starts empty: add your own products, users, stock and sales on the website.

```bash
# Terminal 1 – practice database (needs Node.js)
cd dev
npm install        # first time only
npm run db

# Terminal 2 – from the project root
python dev/setup_db.py   # creates empty tables (add --reset to erase everything and start over)
python dev/run.py        # website at http://127.0.0.1:5001  ·  admin / admin123
python dev/run.py bot    # optional: the bot, using the practice data (needs the token in .env)
```

`dev/run.py` and `dev/setup_db.py` refuse to run against anything except the local practice database.

## Application Routes

All routes except `/login` require an authenticated admin session (`@login_required`). Every `POST` needs the CSRF token (form field `csrf_token`, or header `X-CSRF-Token` for JSON).

| Method | Route | Description |
| :--- | :--- | :--- |
| `GET`, `POST` | `/login` | Admin login using `.env` (`admin_user` & `admin_pass`). |
| `POST` | `/logout` | Signs out (needs the CSRF token). |
| `GET` | `/` | Dashboard for a day (`?date=YYYY-MM-DD`): sales, payments, low stock, latest stock activity. |
| `GET` | `/products` | Active products. |
| `POST` | `/products/add` | Creates a product; opening stock is logged as a `STOCK_IN`. |
| `POST` | `/products/<uuid:product_id>/edit` | Updates details, prices and reorder level. |
| `POST` | `/products/<uuid:product_id>/delete` | Soft-deletes a product. |
| `POST` | `/stock/move` | `STOCK_IN` / `STOCK_OUT` (`quantity` = amount) or `ADJUSTMENT` (`quantity` = amount counted). |
| `GET` | `/stock/history` | Latest 200 stock movements, with who and where. |
| `GET`, `POST` | `/sales/new` | Checkout page, or records a sale (form arrays or JSON). |
| `GET` | `/users` | Staff list with Telegram status and invite links. |
| `POST` | `/users/add` | Adds a staff member and creates their invite link. |
| `POST` | `/users/<uuid:staff_id>/edit` | Updates name, phone and low-stock alerts. |
| `POST` | `/users/<uuid:staff_id>/status` | Activates (`active=1`) or deactivates (`active=0`). |
| `POST` | `/users/<uuid:staff_id>/reset-link` | Disconnects their Telegram and creates a new invite link. |
| `GET` | `/reports` | Report for a date range (`?from=YYYY-MM-DD&to=YYYY-MM-DD`, default last 7 days). |
| `GET` | `/reports/export` | Sales lines for the range as CSV. |

## API Checkout Payload Example (`POST /sales/new`)

In addition to standard HTML form submissions (`product_id[]` and `quantity[]`), `/sales/new` accepts `application/json` requests from a signed-in session, with the `X-CSRF-Token` header. The optional `client_ref` (a UUID) makes retries safe: the same `client_ref` is only recorded once.

```json
{
  "payment_method": "MOBILE_MONEY",
  "tx_ref": "TXN-20261126-8841",
  "receipt_number": "RCP-20261126-001",
  "client_ref": "0b1f6c1e-6a0f-4a34-9d3e-0c8f3f2a9b10",
  "items": [
    {
      "product_id": "550e8400-e29b-41d4-a716-446655440000",
      "quantity": 2
    }
  ]
}
```
