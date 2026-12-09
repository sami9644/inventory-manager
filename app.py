import csv
import hmac
import io
import logging
import os
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from functools import wraps
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

import psycopg2
from flask import Flask, request, session, redirect, url_for, render_template, flash, jsonify, Response
from markupsafe import Markup
from werkzeug.middleware.proxy_fix import ProxyFix
from dotenv import load_dotenv

import inventory as inv
import telegram_api

load_dotenv()

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

# --- SETTINGS ---
# APP_ENV=development relaxes the checks below for local testing (dev/run.py sets it).
# Anything else is treated as production.
APP_ENV = os.getenv("APP_ENV", "production").strip().lower()
IS_PRODUCTION = APP_ENV != "development"

ADMIN_USER = os.getenv("admin_user", "")
ADMIN_PASS = os.getenv("admin_pass", "")
SECRET_KEY = os.getenv("SECRET_KEY", "")
WEAK_PASSWORDS = {"admin", "admin123", "password", "12345678", "123456789", "qwerty123"}


def _settings_problems():
    problems = []
    if len(SECRET_KEY) < 16:
        problems.append("SECRET_KEY must be a long random value (at least 16 characters).")
    if not ADMIN_USER or not ADMIN_PASS:
        problems.append("admin_user and admin_pass must be set.")
    elif len(ADMIN_PASS) < 8 or ADMIN_PASS.lower() in WEAK_PASSWORDS:
        problems.append("admin_pass is too weak: use at least 8 characters and not a common password.")
    if not os.getenv("DATABASE_URL"):
        problems.append("DATABASE_URL must be set.")
    return problems


_problems = _settings_problems()
if _problems and IS_PRODUCTION:
    raise RuntimeError("Not starting, fix these settings in .env:\n  - " + "\n  - ".join(_problems))
for _problem in _problems:
    log.warning("Development only: %s", _problem)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=SECRET_KEY if len(SECRET_KEY) >= 16 else secrets.token_hex(32),  # random key only in development
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Secure cookies need HTTPS. Set SESSION_COOKIE_SECURE=0 only for a production test without HTTPS.
    SESSION_COOKIE_SECURE=IS_PRODUCTION and os.getenv("SESSION_COOKIE_SECURE", "1") != "0",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    MAX_CONTENT_LENGTH=1024 * 1024,  # forms here are tiny; refuse huge request bodies
)

# Behind a proxy/load balancer (Render, Railway, Nginx…), set TRUST_PROXY=1 so the
# real visitor IP and https are seen (needed for login rate limiting).
if os.getenv("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

# The database connection (DATABASE_URL) and all stock/sale rules live in
# inventory.py, shared with the Telegram bot (bot.py).
get_db = inv.get_db

GENERIC_ERROR = "Something went wrong and nothing was saved. Please try again."


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("logged_in"):
            flash("Please log in first.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated_function


@app.context_processor
def template_globals():
    return {
        "telegram_ready": telegram_api.is_configured() and bool(os.getenv("TELEGRAM_BOT_USERNAME")),
        "payment_methods": inv.PAYMENT_METHODS,
    }


@app.template_filter("local")
def local_time(value):
    """Show a stored (UTC) time in the shop's time zone (APP_TIMEZONE)."""
    return inv.to_local(value)


# --- CSRF PROTECTION ---
# Every form carries a secret token from the session; a form posted from another
# website can't know it, so it is refused.

def csrf_token():
    token = session.get("_csrf")
    if not token:
        token = session["_csrf"] = secrets.token_urlsafe(32)
    return token


def csrf_field():
    return Markup('<input type="hidden" name="csrf_token" value="%s">') % csrf_token()


app.jinja_env.globals.update(csrf_token=csrf_token, csrf_field=csrf_field)


def render_error(status, title, message):
    return render_template("error.html", title=title, message=message, status=status), status


@app.before_request
def protect_from_csrf():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        expected = session.get("_csrf", "")
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
        if not expected or not hmac.compare_digest(expected, sent):
            log.warning("CSRF check failed: %s %s from %s", request.method, request.path, request.remote_addr)
            if request.is_json:
                return jsonify({"error": "Missing or invalid CSRF token (send it in the X-CSRF-Token header)."}), 400
            return render_error(400, "Please try again",
                                "This form expired or came from another website. Go back, refresh the page and try again.")


# --- SECURITY HEADERS ---

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'; object-src 'none'")


@app.after_request
def security_headers(response):
    response.headers.setdefault("Content-Security-Policy", CSP)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.endpoint != "static":
        # Pages show live stock and private data: never cache them.
        response.headers.setdefault("Cache-Control", "no-store")
    if app.config["SESSION_COOKIE_SECURE"]:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


# --- ERROR PAGES ---

@app.errorhandler(404)
def not_found(_error):
    return render_error(404, "Page not found", "This page doesn't exist. Check the address or use the menu.")


@app.errorhandler(405)
def method_not_allowed(_error):
    return render_error(405, "Not allowed", "That action isn't available here.")


@app.errorhandler(413)
def too_large(_error):
    return render_error(413, "Too much data", "The form sent too much data.")


@app.errorhandler(psycopg2.OperationalError)
def database_unavailable(error):
    log.error("Database unavailable: %s", error)
    return render_error(503, "Database unavailable",
                        "The database can't be reached right now. Nothing was changed. Please try again in a minute.")


@app.errorhandler(500)
def server_error(error):
    log.error("Unhandled error on %s %s: %s", request.method, request.path, getattr(error, "original_exception", error))
    return render_error(500, "Something went wrong", "Nothing was saved. Please try again.")


def form_number(name, label, default=None, whole=False, maximum=Decimal("1000000000")):
    """Read a number from the submitted form, or raise a friendly InventoryError."""
    raw = (request.form.get(name) or "").strip()
    if raw == "" and default is not None:
        return default
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise inv.InventoryError(f"{label} must be a number.")
    if not value.is_finite() or value < 0:
        raise inv.InventoryError(f"{label} must be 0 or more.")
    if value > maximum:
        raise inv.InventoryError(f"{label} is too large.")
    if whole:
        if value != value.to_integral_value():
            raise inv.InventoryError(f"{label} must be a whole number.")
        return int(value)
    return value.quantize(Decimal("0.01"))


# --- AUTH ROUTES ---
# Failed sign-ins are limited per IP address: after 10 failures in 15 minutes,
# that address must wait. (Kept in memory per worker process.)

MAX_FAILED_LOGINS = 10
FAILED_LOGIN_WINDOW = 15 * 60
_failed_logins = defaultdict(deque)
_failed_logins_lock = threading.Lock()


def _recent_failures(ip):
    now = time.monotonic()
    with _failed_logins_lock:
        attempts = _failed_logins[ip]
        while attempts and now - attempts[0] > FAILED_LOGIN_WINDOW:
            attempts.popleft()
        if not attempts:
            _failed_logins.pop(ip, None)
            return 0
        return len(attempts)


def _record_failure(ip):
    with _failed_logins_lock:
        _failed_logins[ip].append(time.monotonic())


def _credentials_match(username, password):
    if not ADMIN_USER or not ADMIN_PASS:
        return False
    # compare_digest takes the same time whether or not the text matches (no timing leaks)
    user_ok = hmac.compare_digest(username.encode(), ADMIN_USER.encode())
    pass_ok = hmac.compare_digest(password.encode(), ADMIN_PASS.encode())
    return user_ok and pass_ok


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ip = request.remote_addr or "unknown"
        if _recent_failures(ip) >= MAX_FAILED_LOGINS:
            log.warning("Login blocked for %s: too many failed attempts", ip)
            flash("Too many failed sign-in attempts. Please wait 15 minutes and try again.", "error")
            return render_template("login.html"), 429

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        if _credentials_match(username, password):
            with _failed_logins_lock:
                _failed_logins.pop(ip, None)
            session.clear()  # new session on login (prevents session fixation)
            session.permanent = True  # expires after PERMANENT_SESSION_LIFETIME
            session["logged_in"] = True
            session["admin_user"] = ADMIN_USER
            log.info("Admin signed in from %s", ip)
            return redirect(url_for("dashboard"))

        _record_failure(ip)
        log.warning("Failed sign-in for %r from %s", username[:50], ip)
        flash("Invalid credentials.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have signed out.", "success")
    return redirect(url_for("login"))


# --- DASHBOARD & DAILY SALES REPORT ---

@app.route("/")
@login_required
def dashboard():
    report_date_str = request.args.get("date")
    try:
        report_date = datetime.strptime(report_date_str, "%Y-%m-%d").date() if report_date_str else inv.today()
    except ValueError:
        report_date = inv.today()
    # The whole day in the shop's time zone, as a range the database can use its index for.
    day_start, day_end = inv.day_range(report_date, report_date)

    conn = get_db()
    cur = conn.cursor()
    try:
        # Daily sales summary
        cur.execute("""
            SELECT
                COUNT(id) AS total_transactions,
                COALESCE(SUM(total_amount), 0) AS total_revenue
            FROM sales
            WHERE sold_at >= %s AND sold_at < %s
        """, (day_start, day_end))
        summary = cur.fetchone()

        # Breakdown by payment method for the selected day
        cur.execute("""
            SELECT
                payment_method,
                COUNT(id) AS tx_count,
                SUM(total_amount) AS amount
            FROM sales
            WHERE sold_at >= %s AND sold_at < %s
            GROUP BY payment_method
        """, (day_start, day_end))
        payment_breakdown = cur.fetchall()

        # Detailed sales & sold items for the selected day
        cur.execute("""
            SELECT
                s.id AS sale_id,
                s.receipt_number,
                s.payment_method,
                s.tx_ref,
                s.total_amount,
                s.sold_at,
                s.source,
                COALESCE(st.full_name, 'Admin') AS sold_by,
                p.name AS product_name,
                p.sku,
                si.quantity,
                si.unit_price,
                si.line_total
            FROM sales s
            JOIN sale_items si ON s.id = si.sale_id
            JOIN products p ON si.product_id = p.id
            LEFT JOIN staff st ON st.id = s.staff_id
            WHERE s.sold_at >= %s AND s.sold_at < %s
            ORDER BY s.sold_at DESC
        """, (day_start, day_end))
        daily_sales = cur.fetchall()

        # Low stock alert items
        cur.execute("""
            SELECT * FROM products
            WHERE is_active = TRUE AND current_stock <= reorder_level
            ORDER BY current_stock ASC
        """)
        low_stock = cur.fetchall()

        # Latest stock activity from the website and Telegram
        cur.execute("""
            SELECT sm.movement_type, sm.quantity_delta, sm.stock_after, sm.reason, sm.source, sm.created_at,
                   p.name AS product_name, COALESCE(st.full_name, 'Admin') AS done_by
            FROM stock_movements sm
            JOIN products p ON p.id = sm.product_id
            LEFT JOIN staff st ON st.id = sm.staff_id
            ORDER BY sm.created_at DESC
            LIMIT 8
        """)
        recent_activity = cur.fetchall()

    finally:
        cur.close()
        conn.close()

    return render_template(
        "dashboard.html",
        report_date=report_date,
        summary=summary,
        payment_breakdown=payment_breakdown,
        daily_sales=daily_sales,
        low_stock=low_stock,
        recent_activity=recent_activity,
    )


# --- PRODUCTS CRUD ---

@app.route("/products")
@login_required
def list_products():
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("SELECT * FROM products WHERE is_active = TRUE ORDER BY created_at DESC")
        products = cur.fetchall()
    finally:
        cur.close()
        conn.close()
    return render_template("products.html", products=products, form_ref=uuid.uuid4())


DUPLICATE_SKU_MESSAGE = "That SKU is already used by another product (possibly one that was removed). Choose a different SKU."


def _product_form():
    sku = request.form.get("sku", "").strip()
    name = request.form.get("name", "").strip()
    if not sku or not name:
        raise inv.InventoryError("Product name and SKU are required.")
    return {
        "sku": sku,
        "name": name,
        "description": request.form.get("description", "").strip(),
        "unit_price": form_number("unit_price", "Selling price"),
        "cost_price": form_number("cost_price", "Cost price", default=Decimal(0)),
        "reorder_level": form_number("reorder_level", "Reorder level", default=5, whole=True),
    }


@app.route("/products/add", methods=["POST"])
@login_required
def add_product():
    conn = get_db()
    cur = conn.cursor()
    try:
        data = _product_form()
        initial_stock = form_number("current_stock", "Opening stock", default=0, whole=True)
        cur.execute("""
            INSERT INTO products (sku, name, description, unit_price, cost_price, current_stock, reorder_level)
            VALUES (%s, %s, %s, %s, %s, 0, %s)
            RETURNING id
        """, (data["sku"], data["name"], data["description"], data["unit_price"], data["cost_price"], data["reorder_level"]))
        product_id = cur.fetchone()["id"]

        # Opening stock is recorded as a normal stock-in, so it appears in the history.
        if initial_stock > 0:
            inv.move_stock(cur, product_id, "STOCK_IN", initial_stock, reason="Opening stock", source="web")

        conn.commit()
        flash(f"Product added: {data['name']}.", "success")
    except inv.InventoryError as e:
        conn.rollback()
        flash(str(e), "error")
    except psycopg2.IntegrityError:
        conn.rollback()
        flash(DUPLICATE_SKU_MESSAGE, "error")
    except Exception:
        conn.rollback()
        log.exception("Adding a product failed")
        flash(GENERIC_ERROR, "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("list_products"))


@app.route("/products/<uuid:product_id>/edit", methods=["POST"])
@login_required
def edit_product(product_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        data = _product_form()
        cur.execute("""
            UPDATE products
            SET sku = %s, name = %s, description = %s, unit_price = %s,
                cost_price = %s, reorder_level = %s, updated_at = NOW()
            WHERE id = %s
        """, (data["sku"], data["name"], data["description"], data["unit_price"],
              data["cost_price"], data["reorder_level"], str(product_id)))
        conn.commit()
        flash("Product updated.", "success")
    except inv.InventoryError as e:
        conn.rollback()
        flash(str(e), "error")
    except psycopg2.IntegrityError:
        conn.rollback()
        flash(DUPLICATE_SKU_MESSAGE, "error")
    except Exception:
        conn.rollback()
        log.exception("Updating a product failed")
        flash(GENERIC_ERROR, "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("list_products"))


@app.route("/products/<uuid:product_id>/delete", methods=["POST"])
@login_required
def delete_product(product_id):
    conn = get_db()
    cur = conn.cursor()
    try:
        # Soft delete to preserve historical sales & stock movement foreign keys
        cur.execute("UPDATE products SET is_active = FALSE, updated_at = NOW() WHERE id = %s AND is_active = TRUE",
                    (str(product_id),))
        conn.commit()
        flash("Product removed." if cur.rowcount else "That product was already removed.", "success")
    except Exception:
        conn.rollback()
        log.exception("Removing a product failed")
        flash(GENERIC_ERROR, "error")
    finally:
        cur.close()
        conn.close()

    return redirect(url_for("list_products"))


# --- STOCK IN / STOCK OUT / STOCK COUNT ---

@app.route("/stock/move", methods=["POST"])
@login_required
def stock_move():
    # movement_type: STOCK_IN (add), STOCK_OUT (remove) or ADJUSTMENT (quantity = amount counted)
    conn = get_db()
    cur = conn.cursor()
    result = None
    try:
        result = inv.move_stock(
            cur,
            request.form.get("product_id"),
            request.form.get("movement_type"),
            request.form.get("quantity", ""),
            reason=request.form.get("reason", ""),
            reference=request.form.get("reference_code", ""),
            source="web",
            client_ref=request.form.get("client_ref"),
        )
        conn.commit()
        label = inv.MOVEMENT_LABELS[result["movement_type"]]
        flash(f"{label} saved: {result['name']} {result['before']} → {result['after']}.", "success")
    except inv.AlreadyRecorded as e:
        conn.rollback()
        result = None
        flash(str(e), "success")
    except inv.InventoryError as e:
        conn.rollback()
        result = None
        flash(f"Stock not updated: {e}", "error")
    except Exception:
        conn.rollback()
        result = None
        log.exception("Stock change failed")
        flash(GENERIC_ERROR, "error")
    finally:
        cur.close()
        conn.close()

    if result:
        inv.send_low_stock_alerts([result])
    return redirect(url_for("list_products"))


@app.route("/stock/history")
@login_required
def stock_history():
    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("""
            SELECT sm.*, p.name AS product_name, p.sku, COALESCE(st.full_name, 'Admin') AS done_by
            FROM stock_movements sm
            JOIN products p ON sm.product_id = p.id
            LEFT JOIN staff st ON st.id = sm.staff_id
            ORDER BY sm.created_at DESC
            LIMIT 200
        """)
        movements = cur.fetchall()
    finally:
        cur.close()
        conn.close()
    return render_template("stock_history.html", movements=movements)


# --- SALES (CHECKOUT & RECORDING SOLD ITEMS) ---

@app.route("/sales/new", methods=["GET", "POST"])
@login_required
def create_sale():
    if request.method == "GET":
        conn = get_db()
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM products WHERE is_active = TRUE AND current_stock > 0 ORDER BY name ASC")
            products = cur.fetchall()
        finally:
            cur.close()
            conn.close()
        return render_template("new_sale.html", products=products, form_ref=uuid.uuid4())

    # Accepts JSON ({"items": [{"product_id", "quantity"}], ...}) or the form (product_id[] + quantity[])
    data = request.get_json(silent=True) if request.is_json else request.form
    if not isinstance(data, dict) and not hasattr(data, "getlist"):
        return jsonify({"error": "Send a JSON object."}), 400
    if request.is_json:
        items = data.get("items")
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            return jsonify({"error": "items must be a list of {product_id, quantity}."}), 400
    else:
        items = [{"product_id": pid, "quantity": q or 0}
                 for pid, q in zip(request.form.getlist("product_id[]"), request.form.getlist("quantity[]"))]

    conn = get_db()
    cur = conn.cursor()
    try:
        sale = inv.record_sale(
            cur, items,
            payment_method=data.get("payment_method", "CASH"),
            tx_ref=data.get("tx_ref"),
            receipt_number=data.get("receipt_number"),
            source="web",
            client_ref=data.get("client_ref"),
        )
        conn.commit()
    except inv.AlreadyRecorded as e:
        conn.rollback()
        if request.is_json:
            return jsonify({"message": str(e)}), 200
        flash(str(e), "success")
        return redirect(url_for("dashboard"))
    except inv.InventoryError as e:
        conn.rollback()
        if request.is_json:
            return jsonify({"error": str(e)}), 400
        flash(f"Sale not recorded: {e}", "error")
        return redirect(url_for("create_sale"))
    except Exception:
        conn.rollback()
        log.exception("Recording a sale failed")
        if request.is_json:
            return jsonify({"error": GENERIC_ERROR}), 500
        flash(GENERIC_ERROR, "error")
        return redirect(url_for("create_sale"))
    finally:
        cur.close()
        conn.close()

    inv.send_low_stock_alerts(sale["lines"])
    if request.is_json:
        return jsonify({"message": "Sale recorded", "sale_id": sale["sale_id"], "receipt_number": sale["receipt_number"]}), 201
    flash(f"Sale recorded ({sale['receipt_number']}) · Total {inv.money(sale['total'])}.", "success")
    return redirect(url_for("dashboard"))


# --- USERS (STAFF WHO USE THE TELEGRAM BOT) ---

@app.route("/users")
@login_required
def list_users():
    conn = get_db()
    cur = conn.cursor()
    try:
        staff = inv.list_staff(cur)
    finally:
        cur.close()
        conn.close()
    for person in staff:
        person["invite_link"] = inv.invite_link(person["invite_code"])
    return render_template(
        "users.html",
        staff=staff,
        show_invite=request.args.get("invite"),
        bot_username=(os.getenv("TELEGRAM_BOT_USERNAME") or "").lstrip("@"),
    )


def _staff_action(action, success_message):
    """Run one staff change in a transaction and flash the result. Returns the action's result or None."""
    conn = get_db()
    cur = conn.cursor()
    try:
        result = action(cur)
        conn.commit()
        flash(success_message(result), "success")
        return result
    except inv.InventoryError as e:
        conn.rollback()
        flash(str(e), "error")
    except Exception:
        conn.rollback()
        log.exception("Saving a user failed")
        flash(GENERIC_ERROR, "error")
    finally:
        cur.close()
        conn.close()
    return None


def _alerts_checked():
    return request.form.get("low_stock_alerts") == "on"


@app.route("/users/add", methods=["POST"])
@login_required
def add_user():
    name = request.form.get("full_name", "").strip()
    staff_id = _staff_action(
        lambda cur: inv.create_staff(cur, name, request.form.get("phone"), _alerts_checked()),
        lambda _: f"{name} added. Send them their Telegram invite link.",
    )
    # Show the new person's invite link straight away.
    return redirect(url_for("list_users", invite=staff_id) if staff_id else url_for("list_users"))


@app.route("/users/<uuid:staff_id>/edit", methods=["POST"])
@login_required
def edit_user(staff_id):
    _staff_action(
        lambda cur: inv.update_staff(cur, staff_id, request.form.get("full_name"), request.form.get("phone"), _alerts_checked()),
        lambda _: "User updated.",
    )
    return redirect(url_for("list_users"))


@app.route("/users/<uuid:staff_id>/status", methods=["POST"])
@login_required
def set_user_status(staff_id):
    active = request.form.get("active") == "1"
    _staff_action(
        lambda cur: inv.set_staff_active(cur, staff_id, active),
        lambda name: f"{name} can use the bot again." if active else f"{name} is deactivated and can no longer use the bot.",
    )
    return redirect(url_for("list_users"))


@app.route("/users/<uuid:staff_id>/reset-link", methods=["POST"])
@login_required
def reset_user_link(staff_id):
    name = _staff_action(
        lambda cur: inv.reset_telegram_link(cur, staff_id),
        lambda name: f"New invite link created for {name}. Their old Telegram connection was removed.",
    )
    return redirect(url_for("list_users", invite=str(staff_id)) if name else url_for("list_users"))


# --- REPORTS ---

@app.route("/reports")
@login_required
def reports():
    start, end = inv.parse_date_range(request.args.get("from"), request.args.get("to"))
    conn = get_db()
    cur = conn.cursor()
    try:
        report = inv.build_report(cur, start, end)
    finally:
        cur.close()
        conn.close()
    today = inv.today()
    quick_ranges = [  # (label, start date); each ends today
        ("Today", today),
        ("Last 7 days", today - timedelta(days=6)),
        ("Last 30 days", today - timedelta(days=29)),
        ("This month", today.replace(day=1)),
    ]
    return render_template("reports.html", report=report, today=today, quick_ranges=quick_ranges)


@app.route("/reports/export")
@login_required
def export_report():
    start, end = inv.parse_date_range(request.args.get("from"), request.args.get("to"))
    conn = get_db()
    cur = conn.cursor()
    try:
        rows = inv.sales_lines_for_export(cur, start, end)
    finally:
        cur.close()
        conn.close()

    def cell(value):
        # Stop spreadsheet apps from running text such as "=HYPERLINK(...)" as a formula.
        text = "" if value is None else str(value)
        return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Date", "Time", "Receipt", "Product", "SKU", "Quantity", "Unit price", "Line total",
                     "Payment", "Transaction ref", "Sold by", "Via"])
    for r in rows:
        sold_at = inv.to_local(r["sold_at"])
        writer.writerow([
            sold_at.strftime("%Y-%m-%d"), sold_at.strftime("%H:%M"), cell(r["receipt_number"]),
            cell(r["product_name"]), cell(r["sku"]), r["quantity"], f"{r['unit_price']:.2f}", f"{r['line_total']:.2f}",
            inv.PAYMENT_METHODS.get(r["payment_method"], r["payment_method"]), cell(r["tx_ref"]),
            cell(r["sold_by"]), "Telegram" if r["source"] == "telegram" else "Web",
        ])
    filename = f"sales-{start.isoformat()}-to-{end.isoformat()}.csv"
    return Response(
        "﻿" + out.getvalue(),  # BOM so Excel opens it as UTF-8
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


if __name__ == "__main__":
    # Local use only. In production run: gunicorn app:app
    # Never enable debug on a server: the debugger lets visitors run code.
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
