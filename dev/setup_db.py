"""
Create the tables in the local practice database. No sample data is added:
you enter your own products, users, stock and sales on the website.

    python dev/setup_db.py           # creates the tables if they don't exist yet
    python dev/setup_db.py --reset   # ERASES everything and starts empty again

It only ever runs against the local practice database (127.0.0.1) and refuses
anything else, such as Supabase.
"""
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DEV_DATABASE_URL = "postgresql://postgres:postgres@127.0.0.1:5433/postgres?sslmode=disable"

url = os.getenv("DEV_DATABASE_URL", DEV_DATABASE_URL)
if urlparse(url).hostname not in ("127.0.0.1", "localhost"):
    sys.exit("Refusing to run: this script only works on a local practice database.")
os.environ["DATABASE_URL"] = url  # set before importing inventory, so .env's Supabase URL is never used

sys.path.insert(0, str(ROOT))
import inventory as inv  # noqa: E402


def main():
    reset = "--reset" in sys.argv[1:]
    conn = inv.get_db()
    cur = conn.cursor()

    cur.execute("SELECT to_regclass('public.products') IS NOT NULL AS exists")
    if cur.fetchone()["exists"] and not reset:
        conn.close()
        print("The practice database already has its tables; your data was left as it is.")
        print("To erase everything and start empty:  python dev/setup_db.py --reset")
        return

    print("Creating empty tables...")
    cur.execute("DROP TABLE IF EXISTS sale_items, sales, stock_movements, products, staff CASCADE")
    cur.execute((ROOT / "schema.sql").read_text(encoding="utf-8"))
    for migration in sorted((ROOT / "migrations").glob("*.sql")):
        cur.execute(migration.read_text(encoding="utf-8"))
    conn.commit()
    conn.close()
    print("Done: the database is empty. Add your products on the Products page.")
    print("Start the website with:  python dev/run.py")


if __name__ == "__main__":
    main()
