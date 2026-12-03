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
├── app.py              # Flask website: routes for every page
├── inventory.py        # Shared rules for stock, sales, staff and reports (used by app.py AND bot.py)
├── bot.py              # Telegram bot for staff (run: python bot.py)
├── telegram_api.py     # Small Telegram Bot API client
├── schema.sql          # Original tables and indexes
├── migrations/         # Database changes to run after schema.sql, in order
├── templates/          # Jinja2 pages (dashboard, products, stock history, new sale, users, reports…)
├── static/             # CSS, JavaScript, images
├── dev/                # Local practice database + sample data (development only)
├── .env.example        # Settings to copy into .env
└── requirements.txt
```

## Database Schema Overview

1. **`products`**: SKU, name, description, `unit_price`, `cost_price`, `current_stock`, `reorder_level`, `is_active`.
2. **`stock_movements`**: Ledger of every `STOCK_IN`, `STOCK_OUT` and `ADJUSTMENT` with `quantity_delta`, `stock_before`, `stock_after`, `reason`, `reference_code`, plus `staff_id` and `source` (`web` / `telegram`).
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

Copy `.env.example` to `.env` and fill it in:

```env
DATABASE_URL=postgresql://postgres.[your-project-ref]:[your-password]@aws-0-[region].pooler.supabase.com:6543/postgres
admin_user=admin
admin_pass=your_strong_password
SECRET_KEY=your_random_flask_secret_key
TELEGRAM_BOT_TOKEN=123456789:AA...        # from @BotFather
TELEGRAM_BOT_USERNAME=your_shop_bot      # the bot's username, without @
```

### 3. Apply the Database Schema

**Existing database (already has products/sales):** run only the migration, once, in the Supabase SQL Editor:

```bash
psql "$DATABASE_URL" -f migrations/001_staff_and_telegram.sql
```

**New database:** run `schema.sql`, then every file in `migrations/` in order.

The migration only adds the `staff` table and two columns to `stock_movements` and `sales`; it doesn't change existing data and is safe to run twice.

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

In production run the website with `gunicorn app:app` and keep `python bot.py` running as a background worker (e.g. a Render/Railway "worker" service or a systemd service). Only run **one** copy of the bot.

## Trying It Locally With Practice Data

`dev/` contains a local PostgreSQL (PGlite, runs in Node.js) and two weeks of sample sales, so you can try everything without touching Supabase.

```bash
# Terminal 1 – practice database (needs Node.js)
cd dev
npm install        # first time only
npm run db

# Terminal 2 – from the project root
python dev/setup_db.py   # creates tables + sample data (erases the practice data)
python dev/run.py        # website at http://127.0.0.1:5001  ·  admin / admin123
python dev/run.py bot    # optional: the bot, using the practice data (needs the token in .env)
```

`dev/run.py` and `dev/setup_db.py` refuse to run against anything except the local practice database.

## Application Routes

All routes except `/login` require an authenticated admin session (`@login_required`).

| Method | Route | Description |
| :--- | :--- | :--- |
| `GET`, `POST` | `/login` | Admin login using `.env` (`admin_user` & `admin_pass`). |
| `GET` | `/logout` | Clears the active admin session. |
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

In addition to standard HTML form submissions (`product_id[]` and `quantity[]`), `/sales/new` accepts `application/json` requests:

```json
{
  "payment_method": "MOBILE_MONEY",
  "tx_ref": "TXN-20261126-8841",
  "receipt_number": "RCP-20261126-001",
  "items": [
    {
      "product_id": "550e8400-e29b-41d4-a716-446655440000",
      "quantity": 2
    }
  ]
}
```
