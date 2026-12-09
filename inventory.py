"""
Inventory rules shared by the website (app.py) and the Telegram bot (bot.py).

Every stock change and sale goes through these functions, so both apps follow
the same rules, update the same tables and show up in the same history.

Each function takes an open cursor and does NOT commit: the caller commits
(or rolls back) so one request or one bot action is one transaction.
"""
import logging
import os
import secrets
import threading
import uuid
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import psycopg2
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

import telegram_api

load_dotenv()

log = logging.getLogger("inventory")

DATABASE_URL = os.getenv("DATABASE_URL")

# The shop's time zone, used for "today", daily totals and the times shown on pages.
# Example: APP_TIMEZONE=Africa/Addis_Ababa  (default UTC). Stored times are always UTC.
APP_TIMEZONE = os.getenv("APP_TIMEZONE", "UTC").strip() or "UTC"
# Time zone names need the "tzdata" package on Windows (it's in requirements.txt).
SHOP_TZ = timezone.utc if APP_TIMEZONE.upper() == "UTC" else ZoneInfo(APP_TIMEZONE)

MAX_QUANTITY = 1_000_000  # largest quantity accepted in one action (stops typos like 1e9 and DB overflow)

MOVEMENT_LABELS = {"STOCK_IN": "Stock in", "STOCK_OUT": "Stock out", "ADJUSTMENT": "Stock count"}
PAYMENT_METHODS = {
    "CASH": "Cash",
    "CARD": "Card",
    "MOBILE_MONEY": "Mobile money",
    "BANK_TRANSFER": "Bank transfer",
    "OTHER": "Other",
}
SALE_REASON = "Item sold"  # reason stored on the stock-out created by a sale


class InventoryError(Exception):
    """A problem the user can fix (shown to them as-is)."""


class AlreadyRecorded(InventoryError):
    """The same form was submitted twice (double click, refresh, slow network); the first one was saved."""


def get_db():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor, connect_timeout=10)


@contextmanager
def connection():
    """
    One database transaction:
        with inv.connection() as conn:
            ...
    Commits when the block ends normally, rolls back if it raises, always closes.
    """
    conn = get_db()
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def transaction():
    """Like connection(), but gives a cursor directly:  with inv.transaction() as cur: ..."""
    with connection() as conn:
        yield conn.cursor()


# ---------- Dates in the shop's time zone ----------

def today():
    return datetime.now(SHOP_TZ).date()


def day_range(start, end):
    """[start 00:00, day after end 00:00) in the shop's time zone, as aware datetimes.
    Range filters (not DATE(column)) let the database use its indexes."""
    return (datetime.combine(start, time.min, SHOP_TZ),
            datetime.combine(end + timedelta(days=1), time.min, SHOP_TZ))


def to_local(value):
    """Convert a stored (UTC) timestamp to the shop's time zone for display."""
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(SHOP_TZ)
    return value


# ---------- Small helpers ----------

def _uuid(value, what="Product"):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError):
        raise InventoryError(f"{what} not found.")


def _whole_number(value, label="Quantity"):
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, AttributeError):
        raise InventoryError(f"{label} must be a whole number.")
    if not number.is_finite() or number != number.to_integral_value():
        raise InventoryError(f"{label} must be a whole number.")
    if abs(number) > MAX_QUANTITY:
        raise InventoryError(f"{label} is too large (maximum {MAX_QUANTITY:,}).")
    return int(number)


def money(value):
    return f"{Decimal(value or 0):,.2f}"


def stock_status(product):
    if product["current_stock"] <= 0:
        return "out"
    if product["current_stock"] <= product["reorder_level"]:
        return "low"
    return "ok"


def _became_low(before, after, reorder_level):
    """True when this change takes the product to (or below) its reorder level."""
    return after <= reorder_level and (before > reorder_level or (after == 0 < before))


# ---------- Products ----------

def find_products(cur, text, limit=8, in_stock_only=False):
    """Search active products by name or SKU (case-insensitive)."""
    pattern = "%" + text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    cur.execute(
        f"""
        SELECT id, sku, name, unit_price, current_stock, reorder_level
        FROM products
        WHERE is_active = TRUE
          AND (name ILIKE %s OR sku ILIKE %s)
          {"AND current_stock > 0" if in_stock_only else ""}
        ORDER BY (LOWER(sku) = LOWER(%s)) DESC, name ASC
        LIMIT %s
        """,
        (pattern, pattern, text.strip(), limit),
    )
    return cur.fetchall()


def get_product(cur, product_id):
    cur.execute(
        "SELECT id, sku, name, unit_price, current_stock, reorder_level FROM products WHERE id = %s AND is_active = TRUE",
        (_uuid(product_id),),
    )
    product = cur.fetchone()
    if not product:
        raise InventoryError("Product not found.")
    return product


def low_stock_products(cur):
    cur.execute(
        """
        SELECT id, sku, name, current_stock, reorder_level FROM products
        WHERE is_active = TRUE AND current_stock <= reorder_level
        ORDER BY current_stock ASC, name ASC
        """
    )
    return cur.fetchall()


# ---------- Stock changes ----------

def _client_ref(value):
    """Optional one-time ID sent with a form, so a double submit is saved only once."""
    if not value:
        return None
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError):
        return None


def _is_duplicate_submit(error):
    constraint = getattr(getattr(error, "diag", None), "constraint_name", "") or ""
    return "client_ref" in constraint


def move_stock(cur, product_id, movement_type, quantity, reason="", reference=None, staff_id=None, source="web",
               client_ref=None):
    """
    Record one stock change.
      STOCK_IN    adds `quantity` (received goods)
      STOCK_OUT   removes `quantity` (damaged, expired, used…; sales use record_sale)
      ADJUSTMENT  sets the stock to `quantity`, the amount counted on the shelf
    Returns a summary dict with the product name and stock before/after.
    Raises AlreadyRecorded if this client_ref was saved before (double submit).
    """
    if movement_type not in MOVEMENT_LABELS:
        raise InventoryError("Choose stock in, stock out or stock count.")
    qty = _whole_number(quantity)

    cur.execute(
        "SELECT id, name, sku, current_stock, reorder_level, is_active FROM products WHERE id = %s FOR UPDATE",
        (_uuid(product_id),),
    )
    product = cur.fetchone()
    if not product or not product["is_active"]:
        raise InventoryError("Product not found.")

    before = product["current_stock"]
    if movement_type == "STOCK_IN":
        if qty < 1:
            raise InventoryError("Quantity must be 1 or more.")
        after = before + qty
    elif movement_type == "STOCK_OUT":
        if qty < 1:
            raise InventoryError("Quantity must be 1 or more.")
        if qty > before:
            raise InventoryError(f"Only {before} of {product['name']} in stock.")
        after = before - qty
    else:  # ADJUSTMENT = stock count
        if qty < 0:
            raise InventoryError("The counted quantity can't be negative.")
        if qty == before:
            raise InventoryError(f"The count matches the system ({before}), so nothing needs to change.")
        after = qty

    delta = after - before
    cur.execute("SAVEPOINT before_move")
    try:
        cur.execute("UPDATE products SET current_stock = %s, updated_at = NOW() WHERE id = %s", (after, product["id"]))
        cur.execute(
            """
            INSERT INTO stock_movements
                (product_id, movement_type, quantity_delta, stock_before, stock_after, reason, reference_code,
                 staff_id, source, client_ref)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (product["id"], movement_type, delta, before, after, (reason or "").strip()[:255] or None,
             (reference or "").strip()[:100] or None, staff_id, source, _client_ref(client_ref)),
        )
    except psycopg2.IntegrityError as error:
        cur.execute("ROLLBACK TO SAVEPOINT before_move")
        if _is_duplicate_submit(error):
            raise AlreadyRecorded("This stock change was already saved.")
        raise
    return {
        "product_id": str(product["id"]),
        "name": product["name"],
        "sku": product["sku"],
        "movement_type": movement_type,
        "before": before,
        "after": after,
        "delta": delta,
        "reorder_level": product["reorder_level"],
        "became_low": _became_low(before, after, product["reorder_level"]),
    }


def record_sale(cur, items, payment_method="CASH", tx_ref=None, receipt_number=None, staff_id=None, source="web",
                client_ref=None):
    """
    Record a sale and take the items out of stock.
      items: [{"product_id": ..., "quantity": ...}, ...]  (quantities of 0 are ignored)
    Returns the receipt number, total and lines.
    Raises AlreadyRecorded if this client_ref was saved before (double submit).
    """
    method = (payment_method or "CASH").upper()
    if method not in PAYMENT_METHODS:
        raise InventoryError("Choose a valid payment method.")

    wanted = {}
    for item in items:
        qty = _whole_number(item.get("quantity", 0))
        if qty < 0:
            raise InventoryError("Quantities can't be negative.")
        if qty:
            pid = _uuid(item.get("product_id"))
            wanted[pid] = wanted.get(pid, 0) + qty
    if not wanted:
        raise InventoryError("Add at least one product to the sale.")

    # Lock rows in a fixed order so two sales at once can't deadlock.
    lines = []
    total = Decimal(0)
    for pid in sorted(wanted):
        cur.execute(
            "SELECT id, name, sku, unit_price, current_stock, reorder_level, is_active FROM products WHERE id = %s FOR UPDATE",
            (pid,),
        )
        product = cur.fetchone()
        if not product or not product["is_active"]:
            raise InventoryError("One of the products is no longer available.")
        qty = wanted[pid]
        if qty > product["current_stock"]:
            raise InventoryError(f"Only {product['current_stock']} of {product['name']} in stock.")
        line_total = product["unit_price"] * qty
        total += line_total
        lines.append({
            "product_id": pid,
            "name": product["name"],
            "sku": product["sku"],
            "quantity": qty,
            "unit_price": product["unit_price"],
            "line_total": line_total,
            "before": product["current_stock"],
            "after": product["current_stock"] - qty,
            "reorder_level": product["reorder_level"],
        })

    receipt = (receipt_number or "").strip()[:64] or f"RCP-{today():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
    tx_ref = (tx_ref or "").strip()[:128] or None

    cur.execute("SAVEPOINT before_sale")
    try:
        cur.execute(
            """
            INSERT INTO sales (receipt_number, payment_method, tx_ref, total_amount, sold_at, staff_id, source, client_ref)
            VALUES (%s, %s, %s, %s, NOW(), %s, %s, %s)
            RETURNING id
            """,
            (receipt, method, tx_ref, total, staff_id, source, _client_ref(client_ref)),
        )
    except psycopg2.IntegrityError as error:
        cur.execute("ROLLBACK TO SAVEPOINT before_sale")
        if _is_duplicate_submit(error):
            raise AlreadyRecorded("This sale was already recorded.")
        constraint = getattr(getattr(error, "diag", None), "constraint_name", "") or ""
        if "tx_ref" in constraint:
            raise InventoryError("That transaction reference was already used for another sale.")
        raise InventoryError("That receipt number was already used. Leave it blank to create a new one.")
    sale_id = cur.fetchone()["id"]

    for line in lines:
        cur.execute(
            "INSERT INTO sale_items (sale_id, product_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
            (sale_id, line["product_id"], line["quantity"], line["unit_price"]),
        )
        cur.execute("UPDATE products SET current_stock = %s, updated_at = NOW() WHERE id = %s", (line["after"], line["product_id"]))
        cur.execute(
            """
            INSERT INTO stock_movements
                (product_id, movement_type, quantity_delta, stock_before, stock_after, reason, reference_code, staff_id, source)
            VALUES (%s, 'STOCK_OUT', %s, %s, %s, %s, %s, %s, %s)
            """,
            (line["product_id"], -line["quantity"], line["before"], line["after"], SALE_REASON, receipt, staff_id, source),
        )
        line["became_low"] = _became_low(line["before"], line["after"], line["reorder_level"])

    return {"sale_id": str(sale_id), "receipt_number": receipt, "payment_method": method, "total": total, "lines": lines}


# ---------- Low-stock alerts ----------

def send_low_stock_alerts(changes, wait=False):
    """
    Message staff who asked for low-stock alerts about products that just became low.
    `changes` are results from move_stock / record_sale lines. Call AFTER commit.
    Runs in the background so a slow Telegram never delays the sale or page
    (wait=True runs it now and returns how many messages were sent; used by tests).
    Never raises: an alert failing must not break the action that triggered it.
    """
    crossed = [c for c in changes if c.get("became_low")]
    if not crossed or not telegram_api.is_configured():
        return 0
    if not wait:
        threading.Thread(target=_send_alerts, args=(crossed,), daemon=True, name="low-stock-alerts").start()
        return None
    return _send_alerts(crossed)


def _send_alerts(crossed):
    try:
        with transaction() as cur:
            cur.execute(
                """
                SELECT telegram_user_id FROM staff
                WHERE is_active = TRUE AND low_stock_alerts = TRUE AND telegram_user_id IS NOT NULL
                """
            )
            recipients = [row["telegram_user_id"] for row in cur.fetchall()]
    except Exception:  # noqa: BLE001
        log.exception("Low-stock alerts: could not load recipients")
        return 0

    lines = ["⚠️ <b>Low stock</b>"]
    for c in crossed:
        state = "out of stock" if c["after"] == 0 else f"{c['after']} left (min {c['reorder_level']})"
        lines.append(f"• {telegram_api.escape(c['name'])}: {state}")
    text = "\n".join(lines)

    sent = 0
    for chat_id in recipients:
        try:
            telegram_api.send_message(chat_id, text)
            sent += 1
        except Exception as error:  # noqa: BLE001
            log.warning("Low-stock alert to %s failed: %s", chat_id, error)
    return sent


# ---------- Staff & Telegram linking ----------

def new_invite_code():
    return secrets.token_urlsafe(12)  # letters, digits, - and _ (allowed in Telegram start links)


def invite_link(code):
    """https://t.me/<bot>?start=<code>, or None if the bot username isn't configured."""
    bot = (os.getenv("TELEGRAM_BOT_USERNAME") or "").lstrip("@").strip()
    return f"https://t.me/{bot}?start={code}" if bot and code else None


def list_staff(cur):
    cur.execute(
        """
        SELECT s.*,
               (SELECT MAX(created_at) FROM stock_movements m WHERE m.staff_id = s.id) AS last_activity
        FROM staff s
        ORDER BY s.is_active DESC, s.full_name ASC
        """
    )
    return cur.fetchall()


def create_staff(cur, full_name, phone="", low_stock_alerts=False):
    name = (full_name or "").strip()
    if not name:
        raise InventoryError("Enter the person's name.")
    cur.execute(
        """
        INSERT INTO staff (full_name, phone, low_stock_alerts, invite_code)
        VALUES (%s, %s, %s, %s) RETURNING id
        """,
        (name[:120], (phone or "").strip()[:32] or None, bool(low_stock_alerts), new_invite_code()),
    )
    return str(cur.fetchone()["id"])


def update_staff(cur, staff_id, full_name, phone="", low_stock_alerts=False):
    name = (full_name or "").strip()
    if not name:
        raise InventoryError("Enter the person's name.")
    cur.execute(
        """
        UPDATE staff SET full_name = %s, phone = %s, low_stock_alerts = %s, updated_at = NOW()
        WHERE id = %s RETURNING id
        """,
        (name[:120], (phone or "").strip()[:32] or None, bool(low_stock_alerts), _uuid(staff_id, "User")),
    )
    if not cur.fetchone():
        raise InventoryError("User not found.")


def set_staff_active(cur, staff_id, active):
    cur.execute(
        "UPDATE staff SET is_active = %s, updated_at = NOW() WHERE id = %s RETURNING full_name",
        (bool(active), _uuid(staff_id, "User")),
    )
    row = cur.fetchone()
    if not row:
        raise InventoryError("User not found.")
    return row["full_name"]


def reset_telegram_link(cur, staff_id):
    """Unlink the current Telegram account and create a fresh invite code."""
    cur.execute(
        """
        UPDATE staff SET telegram_user_id = NULL, telegram_username = NULL, linked_at = NULL,
                         invite_code = %s, updated_at = NOW()
        WHERE id = %s RETURNING full_name
        """,
        (new_invite_code(), _uuid(staff_id, "User")),
    )
    row = cur.fetchone()
    if not row:
        raise InventoryError("User not found.")
    return row["full_name"]


def link_telegram(cur, invite_code, telegram_user_id, telegram_username=None):
    """Called by the bot when someone opens their invite link. Returns the staff row."""
    cur.execute("SELECT * FROM staff WHERE invite_code = %s FOR UPDATE", ((invite_code or "").strip(),))
    person = cur.fetchone()
    if not person:
        raise InventoryError("This invite link isn't valid any more. Ask your admin for a new one.")
    if not person["is_active"]:
        raise InventoryError("Your account is deactivated. Please contact your admin.")

    cur.execute("SELECT full_name FROM staff WHERE telegram_user_id = %s AND id <> %s", (telegram_user_id, person["id"]))
    other = cur.fetchone()
    if other:
        raise InventoryError(f"This Telegram account is already linked to {other['full_name']}. Ask your admin to reset it.")

    cur.execute(
        """
        UPDATE staff SET telegram_user_id = %s, telegram_username = %s, linked_at = NOW(),
                         invite_code = NULL, updated_at = NOW()
        WHERE id = %s RETURNING *
        """,
        (telegram_user_id, (telegram_username or "")[:64] or None, person["id"]),
    )
    return cur.fetchone()


def staff_by_telegram(cur, telegram_user_id):
    cur.execute("SELECT * FROM staff WHERE telegram_user_id = %s", (telegram_user_id,))
    return cur.fetchone()


# ---------- Reports ----------

def parse_date_range(start_text=None, end_text=None, default_days=7):
    """Returns (start, end) dates, inclusive. Defaults to the last `default_days` days (shop time zone)."""
    now = today()
    try:
        end = datetime.strptime(end_text, "%Y-%m-%d").date() if end_text else now
    except ValueError:
        end = now
    try:
        start = datetime.strptime(start_text, "%Y-%m-%d").date() if start_text else end - timedelta(days=default_days - 1)
    except ValueError:
        start = end - timedelta(days=default_days - 1)
    if start > end:
        start, end = end, start
    if (end - start).days > 366 * 5:  # keep one report from scanning decades of data
        start = end - timedelta(days=366 * 5)
    return start, end


def build_report(cur, start, end):
    """Everything the Reports page shows for dates start..end (inclusive, shop time zone)."""
    since, until = day_range(start, end)
    p = {"since": since, "until": until, "tz": APP_TIMEZONE, "sale_reason": SALE_REASON}

    cur.execute(
        """
        SELECT COUNT(*) AS sales_count, COALESCE(SUM(total_amount), 0) AS revenue
        FROM sales WHERE sold_at >= %(since)s AND sold_at < %(until)s
        """,
        p,
    )
    summary = cur.fetchone()
    cur.execute(
        """
        SELECT COALESCE(SUM(si.quantity), 0) AS items_sold,
               COALESCE(SUM(si.quantity * (si.unit_price - p.cost_price)), 0) AS gross_profit
        FROM sale_items si JOIN sales s ON s.id = si.sale_id JOIN products p ON p.id = si.product_id
        WHERE s.sold_at >= %(since)s AND s.sold_at < %(until)s
        """,
        p,
    )
    summary.update(cur.fetchone())
    summary["average_sale"] = (summary["revenue"] / summary["sales_count"]) if summary["sales_count"] else Decimal(0)

    cur.execute(
        """
        SELECT (sold_at AT TIME ZONE %(tz)s)::date AS day, COUNT(*) AS sales_count, SUM(total_amount) AS revenue
        FROM sales WHERE sold_at >= %(since)s AND sold_at < %(until)s
        GROUP BY 1 ORDER BY day DESC
        """,
        p,
    )
    by_day = cur.fetchall()

    cur.execute(
        """
        SELECT payment_method, COUNT(*) AS sales_count, SUM(total_amount) AS revenue
        FROM sales WHERE sold_at >= %(since)s AND sold_at < %(until)s
        GROUP BY payment_method ORDER BY revenue DESC
        """,
        p,
    )
    by_payment = cur.fetchall()

    cur.execute(
        """
        SELECT p.name, p.sku, SUM(si.quantity) AS quantity, SUM(si.quantity * si.unit_price) AS revenue
        FROM sale_items si JOIN sales s ON s.id = si.sale_id JOIN products p ON p.id = si.product_id
        WHERE s.sold_at >= %(since)s AND s.sold_at < %(until)s
        GROUP BY p.id, p.name, p.sku ORDER BY revenue DESC, quantity DESC LIMIT 10
        """,
        p,
    )
    top_products = cur.fetchall()

    # One row per person; NULL staff_id = the admin on the website.
    cur.execute(
        """
        WITH s AS (
            SELECT staff_id, COUNT(*) AS sales_count, SUM(total_amount) AS sales_amount
            FROM sales WHERE sold_at >= %(since)s AND sold_at < %(until)s GROUP BY staff_id
        ), m AS (
            SELECT staff_id,
                   SUM(CASE WHEN movement_type = 'STOCK_IN' THEN quantity_delta ELSE 0 END) AS units_in,
                   SUM(CASE WHEN movement_type = 'STOCK_OUT' AND COALESCE(reason, '') <> %(sale_reason)s
                            THEN -quantity_delta ELSE 0 END) AS units_out,
                   SUM(CASE WHEN movement_type = 'ADJUSTMENT' THEN 1 ELSE 0 END) AS counts
            FROM stock_movements WHERE created_at >= %(since)s AND created_at < %(until)s GROUP BY staff_id
        ), people AS (
            SELECT staff_id FROM s UNION SELECT staff_id FROM m
        )
        SELECT people.staff_id, COALESCE(st.full_name, 'Admin (web)') AS name,
               COALESCE(s.sales_count, 0) AS sales_count, COALESCE(s.sales_amount, 0) AS sales_amount,
               COALESCE(m.units_in, 0) AS units_in, COALESCE(m.units_out, 0) AS units_out,
               COALESCE(m.counts, 0) AS counts
        FROM people
        LEFT JOIN staff st ON st.id = people.staff_id
        LEFT JOIN s ON s.staff_id IS NOT DISTINCT FROM people.staff_id
        LEFT JOIN m ON m.staff_id IS NOT DISTINCT FROM people.staff_id
        ORDER BY sales_amount DESC, name ASC
        """,
        p,
    )
    by_person = cur.fetchall()

    cur.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN movement_type = 'STOCK_IN' THEN quantity_delta END), 0) AS units_in,
            COALESCE(SUM(CASE WHEN movement_type = 'STOCK_OUT' AND COALESCE(reason, '') = %(sale_reason)s THEN -quantity_delta END), 0) AS units_sold,
            COALESCE(SUM(CASE WHEN movement_type = 'STOCK_OUT' AND COALESCE(reason, '') <> %(sale_reason)s THEN -quantity_delta END), 0) AS units_removed,
            COALESCE(SUM(CASE WHEN movement_type = 'ADJUSTMENT' THEN quantity_delta END), 0) AS count_difference,
            COUNT(*) FILTER (WHERE source = 'telegram') AS via_telegram,
            COUNT(*) AS movements
        FROM stock_movements WHERE created_at >= %(since)s AND created_at < %(until)s
        """,
        p,
    )
    movements = cur.fetchone()

    return {
        "start": start,
        "end": end,
        "summary": summary,
        "by_day": by_day,
        "by_payment": by_payment,
        "top_products": top_products,
        "by_person": by_person,
        "movements": movements,
        "low_stock": low_stock_products(cur),
    }


def sales_lines_for_export(cur, start, end):
    since, until = day_range(start, end)
    cur.execute(
        """
        SELECT s.sold_at, s.receipt_number, s.payment_method, s.tx_ref, s.source,
               COALESCE(st.full_name, 'Admin (web)') AS sold_by,
               p.name AS product_name, p.sku, si.quantity, si.unit_price, si.quantity * si.unit_price AS line_total
        FROM sales s
        JOIN sale_items si ON si.sale_id = s.id
        JOIN products p ON p.id = si.product_id
        LEFT JOIN staff st ON st.id = s.staff_id
        WHERE s.sold_at >= %s AND s.sold_at < %s
        ORDER BY s.sold_at ASC, p.name ASC
        """,
        (since, until),
    )
    return cur.fetchall()
