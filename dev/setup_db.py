"""
Fill the local practice database with tables and realistic sample data.

    python dev/setup_db.py

It ERASES and recreates the tables, so it only ever runs against the local
practice database (127.0.0.1) and refuses anything else, such as Supabase.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DEV_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:5433/postgres?sslmode=disable"

url = os.getenv("DEV_DATABASE_URL", DEV_DATABASE_URL)
if urlparse(url).hostname not in ("127.0.0.1", "localhost"):
    sys.exit("Refusing to run: this script erases data and only works on a local practice database.")
os.environ["DATABASE_URL"] = url  # set before importing inventory, so .env's Supabase URL is never used

sys.path.insert(0, str(ROOT))
import inventory as inv  # noqa: E402

PRODUCTS = [
    # sku, name, selling price, cost price, reorder level, description
    ("BEV-001", "Sparkling Soda 500ml", "25.00", "18.00", 40, ""),
    ("BEV-002", "Mineral Water 1L", "20.00", "12.50", 50, ""),
    ("BEV-003", "Mango Juice 1L", "65.00", "48.00", 20, ""),
    ("BEV-004", "Ground Coffee 500g", "320.00", "250.00", 15, "Locally roasted"),
    ("FOD-001", "Teff Flour 5kg", "780.00", "650.00", 10, ""),
    ("FOD-002", "Rice 5kg", "540.00", "470.00", 12, ""),
    ("FOD-003", "Cooking Oil 3L", "690.00", "600.00", 20, ""),
    ("FOD-004", "Pasta 500g", "70.00", "52.00", 40, ""),
    ("HOM-001", "Laundry Detergent 1kg", "180.00", "135.00", 15, ""),
    ("HOM-002", "Dish Soap 750ml", "95.00", "70.00", 12, ""),
    ("CAR-001", "Bath Soap 150g", "35.00", "22.00", 50, ""),
    ("CAR-002", "Toothpaste 120g", "85.00", "60.00", 25, ""),
]

STAFF = [
    # name, phone, low-stock alerts, telegram (id, username) or None = invite not used yet
    ("Dawit Alemu", "+251 911 000 101", True, (900000101, "dawit_store")),
    ("Selam Girma", "+251 911 000 102", False, (900000102, "selam_g")),
    ("Yonas Bekele", "+251 911 000 103", False, None),
]

# (days ago, hour, who, action, details). who: None = admin on the website, else staff index.
EVENTS = [
    (13, 9, None, "in", ("BEV-001", 120, "Supplier delivery", "PO-1031")),
    (13, 9, None, "in", ("BEV-002", 150, "Supplier delivery", "PO-1031")),
    (13, 9, None, "in", ("BEV-003", 60, "Supplier delivery", "PO-1031")),
    (13, 10, None, "in", ("BEV-004", 30, "Supplier delivery", "PO-1032")),
    (13, 10, None, "in", ("FOD-001", 25, "Supplier delivery", "PO-1032")),
    (13, 10, None, "in", ("FOD-002", 30, "Supplier delivery", "PO-1032")),
    (13, 11, None, "in", ("FOD-003", 40, "Supplier delivery", "PO-1033")),
    (13, 11, None, "in", ("FOD-004", 120, "Supplier delivery", "PO-1033")),
    (13, 11, None, "in", ("HOM-001", 35, "Supplier delivery", "PO-1033")),
    (13, 12, None, "in", ("HOM-002", 30, "Supplier delivery", "PO-1034")),
    (13, 12, None, "in", ("CAR-001", 160, "Supplier delivery", "PO-1034")),
    (13, 12, None, "in", ("CAR-002", 45, "Supplier delivery", "PO-1034")),
    (12, 10, 0, "sale", ([("BEV-001", 12), ("BEV-002", 6)], "CASH", None)),
    (12, 15, None, "sale", ([("FOD-001", 2)], "MOBILE_MONEY", "MM-31882")),
    (11, 11, 1, "sale", ([("FOD-004", 10), ("CAR-001", 8)], "CASH", None)),
    (10, 9, 0, "out", ("HOM-002", 3, "Damaged", None)),
    (10, 16, 1, "sale", ([("BEV-003", 14)], "CARD", "CARD-5521")),
    (9, 12, 0, "sale", ([("FOD-002", 6), ("FOD-003", 4)], "BANK_TRANSFER", "BT-7710")),
    (8, 10, None, "sale", ([("BEV-004", 5)], "CASH", None)),
    (7, 14, 1, "sale", ([("BEV-002", 30), ("BEV-001", 20)], "MOBILE_MONEY", "MM-32104")),
    (6, 9, 0, "count", ("CAR-001", 148, "Stock count", None)),
    (6, 13, 0, "sale", ([("CAR-002", 9), ("HOM-001", 4)], "CASH", None)),
    (5, 11, 1, "sale", ([("FOD-001", 5), ("FOD-002", 4)], "MOBILE_MONEY", "MM-32340")),
    (5, 17, None, "in", ("BEV-002", 60, "Supplier delivery", "PO-1040")),
    (4, 10, 0, "sale", ([("BEV-003", 20), ("FOD-004", 25)], "CASH", None)),
    (4, 15, 1, "out", ("BEV-001", 4, "Expired", None)),
    (3, 12, 0, "sale", ([("FOD-003", 10), ("HOM-001", 6)], "CARD", "CARD-5604")),
    (3, 16, None, "sale", ([("BEV-001", 24)], "CASH", None)),
    (2, 10, 1, "sale", ([("FOD-002", 8), ("CAR-002", 12)], "MOBILE_MONEY", "MM-32611")),
    (2, 14, 0, "sale", ([("BEV-002", 55), ("HOM-002", 15)], "CASH", None)),
    (1, 11, 0, "count", ("FOD-004", 82, "Stock count", None)),
    (1, 15, 1, "sale", ([("BEV-003", 18), ("BEV-004", 9)], "CASH", None)),
    (0, 9, 0, "sale", ([("BEV-001", 18), ("CAR-001", 20)], "CASH", None)),
    (0, 10, 1, "sale", ([("FOD-001", 8), ("FOD-002", 5)], "MOBILE_MONEY", "MM-32980")),
    (0, 11, None, "in", ("FOD-001", 10, "Supplier delivery", "PO-1046")),
]


def main():
    conn = inv.get_db()
    cur = conn.cursor()

    print("Creating tables...")
    cur.execute("DROP TABLE IF EXISTS sale_items, sales, stock_movements, products, staff CASCADE")
    cur.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))
    for migration in sorted((ROOT / "migrations").glob("*.sql")):
        cur.execute(migration.read_text(encoding="utf-8"))
    conn.commit()

    print("Adding products and users...")
    product_ids = {}
    for sku, name, price, cost, reorder, description in PRODUCTS:
        cur.execute(
            """INSERT INTO products (sku, name, description, unit_price, cost_price, current_stock, reorder_level)
               VALUES (%s, %s, %s, %s, %s, 0, %s) RETURNING id""",
            (sku, name, description, price, cost, reorder),
        )
        product_ids[sku] = cur.fetchone()["id"]

    staff_ids = []
    for name, phone, alerts, telegram in STAFF:
        staff_id = inv.create_staff(cur, name, phone, alerts)
        if telegram:
            cur.execute(
                """UPDATE staff SET telegram_user_id = %s, telegram_username = %s, linked_at = NOW(), invite_code = NULL
                   WHERE id = %s""",
                (telegram[0], telegram[1], staff_id),
            )
        staff_ids.append(staff_id)
    conn.commit()

    print("Recording two weeks of stock activity and sales...")
    now = datetime.now(timezone.utc).astimezone()
    for minute, (days_ago, hour, who, action, details) in enumerate(EVENTS):
        when = (now - timedelta(days=days_ago)).replace(hour=hour, minute=minute % 60, second=0, microsecond=0)
        if when > now:
            when = now - timedelta(minutes=len(EVENTS) - minute)
        staff_id = staff_ids[who] if who is not None else None
        source = "web" if who is None else "telegram"

        if action == "sale":
            lines, method, tx_ref = details
            inv.record_sale(cur, [{"product_id": product_ids[s], "quantity": q} for s, q in lines],
                            payment_method=method, tx_ref=tx_ref, staff_id=staff_id, source=source)
            cur.execute("UPDATE sales SET sold_at = %s, created_at = %s WHERE sold_at = NOW()", (when, when))
        else:
            sku, qty, reason, ref = details
            movement = {"in": "STOCK_IN", "out": "STOCK_OUT", "count": "ADJUSTMENT"}[action]
            inv.move_stock(cur, product_ids[sku], movement, qty, reason=reason, reference=ref,
                           staff_id=staff_id, source=source)
        cur.execute("UPDATE stock_movements SET created_at = %s WHERE created_at = NOW()", (when,))
        conn.commit()  # one transaction per event, so each gets its own timestamp

    cur.execute("SELECT COUNT(*) AS n FROM sales")
    sales = cur.fetchone()["n"]
    cur.execute("SELECT COUNT(*) AS n FROM products WHERE current_stock <= reorder_level")
    low = cur.fetchone()["n"]
    conn.close()
    print(f"Done: {len(PRODUCTS)} products, {len(STAFF)} users, {sales} sales, {low} products low on stock.")
    print("Start the website with:  python dev/run.py")


if __name__ == "__main__":
    main()
