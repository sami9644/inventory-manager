import csv
import io
import os
from functools import wraps
from datetime import datetime, date, timedelta
from decimal import Decimal, InvalidOperation

import psycopg2
from flask import Flask, request, session, redirect, url_for, render_template, flash, jsonify, Response
from dotenv import load_dotenv

import inventory as inv
import telegram_api

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "super-secret-shop-key-change-me")

ADMIN_USER = os.getenv("admin_user", "admin")
ADMIN_PASS = os.getenv("admin_pass", "admin123")

# The database connection (DATABASE_URL) and all stock/sale rules live in
# inventory.py, shared with the Telegram bot (bot.py).
get_db = inv.get_db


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


def form_number(name, label, default=None, whole=False):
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
    if whole:
        if value != value.to_integral_value():
            raise inv.InventoryError(f"{label} must be a whole number.")
        return int(value)
    return value


# --- AUTH ROUTES ---

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        if username == ADMIN_USER and password == ADMIN_PASS:
            session["logged_in"] = True
            session["admin_user"] = username
            return redirect(url_for("dashboard"))

        flash("Invalid credentials.", "error")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


# --- DASHBOARD & DAILY SALES REPORT ---

@app.route("/")
@login_required
def dashboard():
    report_date_str = request.args.get("date")
    try:
        report_date = datetime.strptime(report_date_str, "%Y-%m-%d").date() if report_date_str else date.today()
    except ValueError:
        report_date = date.today()

    conn = get_db()
    cur = conn.cursor()
    try:
        # Daily sales summary
        cur.execute("""
            SELECT
                COUNT(id) AS total_transactions,
                COALESCE(SUM(total_amount), 0) AS total_revenue
            FROM sales
            WHERE DATE(sold_at) = %s
        """, (report_date,))
        summary = cur.fetchone()

        # Breakdown by payment method for the selected day
        cur.execute("""
            SELECT
                payment_method,
                COUNT(id) AS tx_count,
                SUM(total_amount) AS amount
            FROM sales
            WHERE DATE(sold_at) = %s
            GROUP BY payment_method
        """, (report_date,))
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
            WHERE DATE(s.sold_at) = %s
            ORDER BY s.sold_at DESC
        """, (report_date,))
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
    return render_template("products.html", products=products)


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
    except Exception as e:
        conn.rollback()
        flash(f"Error adding product: {e}", "error")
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
    except Exception as e:
        conn.rollback()
        flash(f"Error updating product: {e}", "error")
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
        cur.execute("UPDATE products SET is_active = FALSE, updated_at = NOW() WHERE id = %s", (str(product_id),))
        conn.commit()
        flash("Product removed.", "success")
    except Exception as e:
        conn.rollback()
        flash(f"Error deleting product: {e}", "error")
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
        )
        conn.commit()
        label = inv.MOVEMENT_LABELS[result["movement_type"]]
        flash(f"{label} saved: {result['name']} {result['before']} → {result['after']}.", "success")
    except inv.InventoryError as e:
        conn.rollback()
        result = None
        flash(f"Stock not updated: {e}", "error")
    except Exception as e:
        conn.rollback()
        result = None
        flash(f"Stock update failed: {e}", "error")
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
        return render_template("new_sale.html", products=products)

    # Accepts JSON ({"items": [{"product_id", "quantity"}], ...}) or the form (product_id[] + quantity[])
    data = request.get_json(silent=True) or request.form
    if request.is_json:
        items = data.get("items", [])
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
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        message = str(e) if isinstance(e, inv.InventoryError) else f"Sale failed: {e}"
        if request.is_json:
            return jsonify({"error": message}), 400
        flash(f"Sale not recorded: {message}" if isinstance(e, inv.InventoryError) else message, "error")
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
    except Exception as e:
        conn.rollback()
        flash(f"Could not save: {e}", "error")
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
    today = date.today()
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

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Date", "Time", "Receipt", "Product", "SKU", "Quantity", "Unit price", "Line total",
                     "Payment", "Transaction ref", "Sold by", "Via"])
    for r in rows:
        writer.writerow([
            r["sold_at"].strftime("%Y-%m-%d"), r["sold_at"].strftime("%H:%M"), r["receipt_number"],
            r["product_name"], r["sku"], r["quantity"], f"{r['unit_price']:.2f}", f"{r['line_total']:.2f}",
            inv.PAYMENT_METHODS.get(r["payment_method"], r["payment_method"]), r["tx_ref"] or "",
            r["sold_by"], "Telegram" if r["source"] == "telegram" else "Web",
        ])
    filename = f"sales-{start.isoformat()}-to-{end.isoformat()}.csv"
    return Response(
        "﻿" + out.getvalue(),  # BOM so Excel opens it as UTF-8
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


if __name__ == "__main__":
    app.run(debug=True)
