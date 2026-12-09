"""
Run the website or the Telegram bot against the local practice database
instead of Supabase.

    python dev/run.py          website at http://127.0.0.1:5001 (login: admin / admin123)
    python dev/run.py bot      Telegram bot (needs TELEGRAM_BOT_TOKEN in .env)

Port 5001 keeps it separate from the real app (python app.py uses 5000).
"""
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
PORT = int(os.getenv("DEV_PORT", "5001"))

# Set before the app loads .env, so the real database is never used.
os.environ["DATABASE_URL"] = os.getenv("DEV_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5433/postgres?sslmode=disable")
os.environ["admin_user"] = "admin"
os.environ["admin_pass"] = "admin123"
# Development mode: allows the simple practice login and plain http://127.0.0.1.
os.environ["APP_ENV"] = "development"
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import inventory  # noqa: E402

# Safety check: never run the practice setup against a real database.
if urlparse(inventory.DATABASE_URL).hostname not in ("127.0.0.1", "localhost"):
    sys.exit("Refusing to start: the practice runner must use the local practice database.")

if len(sys.argv) > 1 and sys.argv[1] == "bot":
    import bot
    bot.main()
else:
    import app
    print(f"\n  Website (practice data): http://127.0.0.1:{PORT}/login  -  admin / admin123\n")
    app.app.run(debug=True, port=PORT)
