"""
Telegram bot for staff. Run it next to the website:

    python bot.py

Staff tap the buttons to check stock, receive stock, take stock out, count
stock and record sales. Everything goes through inventory.py, so it shows up
on the website immediately (Products, Stock history, Dashboard, Reports).

Staff must be added on the website's Users page first; they connect by
opening the invite link shown there.
"""
import logging
import os
import sys
import time
import uuid

import inventory as inv
import telegram_api as tg
from telegram_api import escape as esc

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")

# ---------- Menu ----------

MENU_BUTTONS = {
    "📦 Check stock": "check",
    "⚠️ Low stock": "low",
    "➕ Stock in": "in",
    "➖ Stock out": "out",
    "🔢 Count": "count",
    "🛒 Sale": "sale",
}
COMMANDS = {"/check": "check", "/low": "low", "/in": "in", "/out": "out", "/count": "count", "/sale": "sale"}

MAIN_MENU = {
    "keyboard": [
        [{"text": "📦 Check stock"}, {"text": "⚠️ Low stock"}],
        [{"text": "➕ Stock in"}, {"text": "➖ Stock out"}],
        [{"text": "🔢 Count"}, {"text": "🛒 Sale"}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
}

# Stock in / out / count share one flow: product → quantity → note → confirm.
STOCK_FLOWS = {
    "in": {
        "type": "STOCK_IN", "title": "➕ Stock in",
        "ask": "How many <b>{name}</b> did you receive?\nIn stock now: {stock}",
        "notes": ["Supplier delivery", "Returned by customer"],
    },
    "out": {
        "type": "STOCK_OUT", "title": "➖ Stock out",
        "ask": "How many <b>{name}</b> are going out?\nIn stock now: {stock}\n\n<i>For customer sales use 🛒 Sale instead.</i>",
        "notes": ["Damaged", "Expired", "Own use"],
    },
    "count": {
        "type": "ADJUSTMENT", "title": "🔢 Stock count",
        "ask": "Count <b>{name}</b> on the shelf. How many are there?\nThe system says: {stock}",
        "notes": ["Stock count"],
    },
}

HELP = (
    "Use the buttons below:\n"
    "📦 <b>Check stock</b> – see how many we have\n"
    "⚠️ <b>Low stock</b> – what needs restocking\n"
    "➕ <b>Stock in</b> – goods received\n"
    "➖ <b>Stock out</b> – damaged, expired or used items\n"
    "🔢 <b>Count</b> – correct stock after counting the shelf\n"
    "🛒 <b>Sale</b> – sell to a customer\n\n"
    "You can also just type a product name to check its stock.\n"
    "Send /cancel to stop what you're doing."
)

MAX_LIST_LINES = 40  # keeps lists well under Telegram's 4096-character message limit

SESSIONS = {}        # telegram user id → current conversation step
PENDING_ALERTS = []  # stock changes to check for low-stock alerts after commit
LAST_SAVED = {}      # telegram user id → confirmation text of their last saved action
                     # (re-sent if they tap Confirm again, e.g. when the first reply got lost)


# ---------- Helpers ----------

database = inv.connection  # one transaction per update: commit on success, roll back on error


def send(chat_id, text, markup=None):
    tg.send_message(chat_id, text, reply_markup=markup)


def buttons(rows):
    return tg.inline_keyboard(rows)


CANCEL_ROW = [("✖ Cancel", "cancel")]


def product_line(p):
    status = inv.stock_status(p)
    flag = " ❌" if status == "out" else " ⚠️" if status == "low" else ""
    return f"{p['name']} · {p['current_stock']}{flag}"


def product_card(p):
    status = {"out": "❌ Out of stock", "low": "⚠️ Low stock", "ok": "✅ In stock"}[inv.stock_status(p)]
    return (
        f"<b>{esc(p['name'])}</b> ({esc(p['sku'])})\n"
        f"In stock: <b>{p['current_stock']}</b> (reorder at {p['reorder_level']})\n"
        f"Price: {inv.money(p['unit_price'])}\n"
        f"{status}"
    )


def parse_whole_number(text):
    text = text.strip()
    return int(text) if text.isdigit() else None


def cart_text(session, cur):
    """The order summary, its total, and the unit prices it was built with."""
    lines, total, prices = [], 0, {}
    for pid, qty in session["cart"].items():
        p = inv.get_product(cur, pid)
        prices[pid] = str(p["unit_price"])
        line_total = p["unit_price"] * qty
        total += line_total
        lines.append(f"• {esc(p['name'])} × {qty} = {inv.money(line_total)}")
    return "🛒 <b>Sale</b>\n" + "\n".join(lines) + f"\n\n<b>Total: {inv.money(total)}</b>", total, prices


# ---------- Entry point for every update ----------

def handle_update(update):
    """
    Handle one Telegram update. Every change needs a conversation that only exists
    in this process (SESSIONS), so if Telegram re-sends an update after a restart,
    nothing can be saved twice.
    """
    PENDING_ALERTS.clear()
    query = update.get("callback_query")
    message = update.get("message")
    if not query and not message:
        return  # edited messages, channel posts, etc. are ignored
    user_id = (query or message).get("from", {}).get("id")
    chat_id = ((query or {}).get("message") or message or {}).get("chat", {}).get("id", user_id)
    try:
        with database() as conn:
            if query:
                on_button(query, conn)
            else:
                on_message(message, conn)
    except inv.InventoryError as error:
        # A problem the person can fix (e.g. the product was removed meanwhile): say so and start over.
        SESSIONS.pop(user_id, None)
        send(chat_id, f"⚠️ {esc(error)}\nPlease start again.", MAIN_MENU)
    if PENDING_ALERTS:
        inv.send_low_stock_alerts(list(PENDING_ALERTS))


def identify(conn, chat_id, telegram_user):
    """Return the active staff member for this Telegram user, or None (after replying)."""
    person = inv.staff_by_telegram(conn.cursor(), telegram_user["id"])
    if not person:
        send(chat_id, "👋 Hi! This bot is for our staff.\n\n"
                      "To get access, ask your admin to add you on the Users page and send you your invite link.",
             {"remove_keyboard": True})
        return None
    if not person["is_active"]:
        send(chat_id, "Your account is deactivated. Please contact your admin.", {"remove_keyboard": True})
        return None
    return person


def on_message(msg, conn):
    chat_id = msg["chat"]["id"]
    user = msg.get("from") or {}
    if msg["chat"].get("type") != "private":
        send(chat_id, "Please message me in a private chat.")
        return
    text = (msg.get("text") or "").strip()
    cur = conn.cursor()

    # /start <invite code> links this Telegram account to a staff member.
    if text.startswith("/start"):
        code = text[len("/start"):].strip()
        if code:
            try:
                person = inv.link_telegram(cur, code, user["id"], user.get("username"))
                conn.commit()
                SESSIONS.pop(user["id"], None)
                send(chat_id, f"✅ Welcome, <b>{esc(person['full_name'])}</b>! Your Telegram is now connected.\n\n{HELP}", MAIN_MENU)
                return
            except inv.InventoryError as error:
                conn.rollback()
                if not inv.staff_by_telegram(cur, user["id"]):
                    send(chat_id, f"⚠️ {esc(error)}")
                    return
        person = identify(conn, chat_id, user)
        if person:
            SESSIONS.pop(user["id"], None)
            send(chat_id, f"Hi {esc(person['full_name'].split()[0])} 👋\n\n{HELP}", MAIN_MENU)
        return

    person = identify(conn, chat_id, user)
    if not person:
        return

    if text.lower() in ("/cancel", "cancel"):
        SESSIONS.pop(user["id"], None)
        send(chat_id, "Cancelled.", MAIN_MENU)
        return
    if text.lower() in ("/help", "/menu", "help", "menu"):
        SESSIONS.pop(user["id"], None)
        send(chat_id, HELP, MAIN_MENU)
        return

    action = MENU_BUTTONS.get(text) or COMMANDS.get(text.split()[0].lower() if text else "")
    if action:
        start_action(action, chat_id, user["id"], cur)
        return

    session = SESSIONS.get(user["id"])
    if not text:
        send(chat_id, "Please send text or use the buttons below.", MAIN_MENU)
    elif session:
        continue_session(session, text, chat_id, user["id"], person, conn)
    else:
        # No action in progress: treat the text as a stock lookup.
        SESSIONS[user["id"]] = {"flow": "check", "step": "search"}
        continue_session(SESSIONS[user["id"]], text, chat_id, user["id"], person, conn)


def start_action(action, chat_id, user_id, cur):
    SESSIONS.pop(user_id, None)
    if action == "low":
        items = inv.low_stock_products(cur)
        if not items:
            send(chat_id, "✅ Nothing is low. Every product is above its reorder level.", MAIN_MENU)
            return
        shown = items[:MAX_LIST_LINES]  # Telegram messages are limited to 4096 characters
        lines = [f"• {esc(p['name'][:60])}: <b>{p['current_stock']}</b> (min {p['reorder_level']})"
                 + (" ❌" if p["current_stock"] <= 0 else "") for p in shown]
        if len(items) > len(shown):
            lines.append(f"…and {len(items) - len(shown)} more. See the full list on the website.")
        send(chat_id, "⚠️ <b>Low stock</b>\n" + "\n".join(lines), MAIN_MENU)
        return

    LAST_SAVED.pop(user_id, None)
    # "ref" is this action's one-time ID: the database saves an action with a given ID only once.
    SESSIONS[user_id] = {"flow": action, "step": "search", "cart": {}, "ref": str(uuid.uuid4())}
    title = {"check": "📦 Check stock", "sale": "🛒 New sale"}.get(action) or STOCK_FLOWS[action]["title"]
    send(chat_id, f"<b>{title}</b>\nType a product name or SKU.", buttons([CANCEL_ROW]))


# ---------- Typed replies ----------

def continue_session(session, text, chat_id, user_id, person, conn):
    cur = conn.cursor()
    flow, step = session["flow"], session["step"]

    if step == "search":
        in_stock_only = flow in ("out", "sale")
        matches = inv.find_products(cur, text, limit=8, in_stock_only=in_stock_only)
        if not matches:
            extra = " that is in stock" if in_stock_only else ""
            send(chat_id, f"No product{extra} matches “{esc(text)}”. Try another name or SKU.", buttons([CANCEL_ROW]))
        elif len(matches) == 1:
            choose_product(session, matches[0], chat_id, user_id, cur)
        else:
            rows = [[(product_line(p), f"pick:{p['id']}")] for p in matches] + [CANCEL_ROW]
            send(chat_id, "Which one?", buttons(rows))
        return

    if step == "qty":
        qty = parse_whole_number(text)
        product = inv.get_product(cur, session["product_id"])
        if flow == "sale":
            available = product["current_stock"] - session["cart"].get(session["product_id"], 0)
            if qty is None or qty < 1:
                send(chat_id, "Please send a whole number, like 2.")
            elif qty > available:
                send(chat_id, f"Only {available} available. Send a smaller number.")
            else:
                session["cart"][session["product_id"]] = session["cart"].get(session["product_id"], 0) + qty
                show_cart(session, chat_id, cur)
            return
        if qty is None or (qty < 1 and flow != "count"):
            send(chat_id, "Please send a whole number" + (", 0 or more." if flow == "count" else ", like 5."))
            return
        if flow == "out" and qty > product["current_stock"]:
            send(chat_id, f"Only {product['current_stock']} in stock. Send a smaller number.")
            return
        if flow == "count" and qty == product["current_stock"]:
            SESSIONS.pop(user_id, None)
            send(chat_id, f"👍 The count matches the system ({qty}). Nothing to change.", MAIN_MENU)
            return
        session["qty"] = qty
        session["step"] = "note"
        notes = STOCK_FLOWS[flow]["notes"]
        rows = [[(n, f"note:{i}") for i, n in enumerate(notes)], [("Skip", "note:skip")], CANCEL_ROW]
        send(chat_id, "Add a note (supplier, reason…) by typing it, or tap a button.", buttons(rows))
        return

    if step == "note":
        session["note"] = text[:255]
        confirm_stock_change(session, chat_id, cur)
        return

    if step == "txref":
        session["tx_ref"] = text[:128]
        confirm_sale(session, chat_id, cur)
        return

    send(chat_id, "Please tap one of the buttons above, or send /cancel.")


def choose_product(session, product, chat_id, user_id, cur):
    flow = session["flow"]
    if flow == "check":
        send(chat_id, product_card(product) + "\n\nType another product name, or use the menu.", MAIN_MENU)
        return
    if flow in ("out", "sale") and product["current_stock"] <= 0:
        send(chat_id, f"{esc(product['name'])} is out of stock. Choose another product.", buttons([CANCEL_ROW]))
        return
    session["product_id"] = str(product["id"])
    session["step"] = "qty"
    if flow == "sale":
        available = product["current_stock"] - session["cart"].get(session["product_id"], 0)
        if available <= 0:
            session["step"] = "cart"
            send(chat_id, f"All {product['current_stock']} of {esc(product['name'])} are already in this sale.")
            show_cart(session, chat_id, cur)
            return
        send(chat_id, f"How many <b>{esc(product['name'])}</b>?\nPrice {inv.money(product['unit_price'])} · {available} available",
             buttons([CANCEL_ROW]))
        return
    ask = STOCK_FLOWS[flow]["ask"].format(name=esc(product["name"]), stock=product["current_stock"])
    send(chat_id, ask, buttons([CANCEL_ROW]))


def confirm_stock_change(session, chat_id, cur):
    session["step"] = "confirm"
    product = inv.get_product(cur, session["product_id"])
    flow = STOCK_FLOWS[session["flow"]]
    before, qty = product["current_stock"], session["qty"]
    after = {"in": before + qty, "out": before - qty, "count": qty}[session["flow"]]
    change = after - before
    lines = [
        f"<b>{flow['title']}</b> – please check:",
        f"Product: <b>{esc(product['name'])}</b>",
        f"Change: <b>{'+' if change > 0 else ''}{change}</b>",
        f"Stock: {before} → <b>{after}</b>",
    ]
    if session.get("note"):
        lines.append(f"Note: {esc(session['note'])}")
    send(chat_id, "\n".join(lines), buttons([[("✅ Confirm", "ok"), ("✖ Cancel", "cancel")]]))


def show_cart(session, chat_id, cur):
    session["step"] = "cart"
    text, _, _ = cart_text(session, cur)
    send(chat_id, text, buttons([[("➕ Add product", "sale:add"), ("💳 Checkout", "sale:checkout")], CANCEL_ROW]))


def confirm_sale(session, chat_id, cur):
    session["step"] = "confirm"
    text, _, prices = cart_text(session, cur)
    session["quote"] = prices  # the sale will only be recorded at exactly these prices
    text += f"\nPayment: {inv.PAYMENT_METHODS[session['payment']]}"
    if session.get("tx_ref"):
        text += f" ({esc(session['tx_ref'])})"
    send(chat_id, text + "\n\nRecord this sale?", buttons([[("✅ Record sale", "ok"), ("✖ Cancel", "cancel")]]))


# ---------- Button taps ----------

def on_button(query, conn):
    user_id = query["from"]["id"]
    message = query.get("message") or {}
    chat_id = message.get("chat", {}).get("id", user_id)
    data = query.get("data") or ""
    cur = conn.cursor()

    try:
        tg.answer_callback(query["id"])
    except tg.TelegramError:
        pass

    person = identify(conn, chat_id, query["from"])
    if not person:
        return

    # Remove the buttons that were tapped, so they can't be used twice.
    if message.get("message_id"):
        try:
            tg.call("editMessageReplyMarkup", {"chat_id": chat_id, "message_id": message["message_id"]})
        except tg.TelegramError:
            pass

    session = SESSIONS.get(user_id)
    if data == "cancel":
        SESSIONS.pop(user_id, None)
        send(chat_id, "Cancelled.", MAIN_MENU)
        return
    if not session:
        if data == "ok" and user_id in LAST_SAVED:
            send(chat_id, "✅ This was already saved, nothing was recorded twice:\n\n" + LAST_SAVED[user_id], MAIN_MENU)
        else:
            send(chat_id, "That button has expired. Please start again from the menu.", MAIN_MENU)
        return

    flow, step = session["flow"], session["step"]

    if data.startswith("pick:") and step == "search":
        try:
            product = inv.get_product(cur, data[5:])
        except inv.InventoryError as error:
            send(chat_id, esc(error), MAIN_MENU)
            return
        choose_product(session, product, chat_id, user_id, cur)
        return

    if data.startswith("note:") and step == "note":
        choice = data[5:]
        session["note"] = "" if choice == "skip" else STOCK_FLOWS[flow]["notes"][int(choice)]
        confirm_stock_change(session, chat_id, cur)
        return

    if data == "sale:add" and flow == "sale" and step == "cart":
        session["step"] = "search"
        send(chat_id, "Type the next product name or SKU.", buttons([CANCEL_ROW]))
        return

    if data == "sale:checkout" and flow == "sale" and step == "cart":
        session["step"] = "payment"
        methods = list(inv.PAYMENT_METHODS.items())
        rows = [[(label, f"pay:{code}") for code, label in methods[i:i + 2]] for i in range(0, len(methods), 2)]
        send(chat_id, "How did the customer pay?", buttons(rows + [CANCEL_ROW]))
        return

    if data.startswith("pay:") and step == "payment":
        session["payment"] = data[4:]
        if session["payment"] == "CASH":
            confirm_sale(session, chat_id, cur)
        else:
            session["step"] = "txref"
            send(chat_id, "Send the transaction reference (from the receipt or SMS), or tap Skip.",
                 buttons([[("Skip", "txref:skip")], CANCEL_ROW]))
        return

    if data == "txref:skip" and step == "txref":
        session["tx_ref"] = ""
        confirm_sale(session, chat_id, cur)
        return

    if data == "ok" and step == "confirm":
        finish(session, chat_id, user_id, person, conn)
        return

    send(chat_id, "That button has expired. Please continue with the latest message, or send /cancel.")


def finish(session, chat_id, user_id, person, conn):
    cur = conn.cursor()
    try:
        if session["flow"] == "sale":
            sale = inv.record_sale(cur, [{"product_id": pid, "quantity": q} for pid, q in session["cart"].items()],
                                   payment_method=session["payment"], tx_ref=session.get("tx_ref"),
                                   staff_id=person["id"], source="telegram", client_ref=session["ref"],
                                   expected_prices=session.get("quote", {}))
        else:
            flow = STOCK_FLOWS[session["flow"]]
            result = inv.move_stock(cur, session["product_id"], flow["type"], session["qty"], reason=session.get("note"),
                                    staff_id=person["id"], source="telegram", client_ref=session["ref"])
        conn.commit()
    except inv.PriceChanged as error:
        # Nothing saved. Show the new prices and total, and ask again.
        conn.rollback()
        send(chat_id, f"⚠️ {esc(error)}. Nothing was recorded. Please check the new total.")
        confirm_sale(session, chat_id, cur)
        return
    except inv.AlreadyRecorded:
        conn.rollback()
        SESSIONS.pop(user_id, None)
        send(chat_id, "✅ This was already saved, nothing was recorded twice.", MAIN_MENU)
        return
    except inv.InventoryError as error:
        conn.rollback()
        SESSIONS.pop(user_id, None)
        send(chat_id, f"⚠️ Not saved: {esc(error)}\nPlease start again.", MAIN_MENU)
        return

    # Saved. From here on nothing may undo it, repeat it, or report it as failed:
    # close the conversation and queue the alerts BEFORE talking to Telegram.
    SESSIONS.pop(user_id, None)
    if session["flow"] == "sale":
        PENDING_ALERTS.extend(sale["lines"])
        lines = [f"• {esc(l['name'])} × {l['quantity']} = {inv.money(l['line_total'])}" for l in sale["lines"]]
        text = ("✅ <b>Sale recorded</b>\n" + "\n".join(lines)
                + f"\n\n<b>Total: {inv.money(sale['total'])}</b>\nReceipt: {esc(sale['receipt_number'])}")
    else:
        PENDING_ALERTS.append(result)
        warning = ""
        if result["after"] == 0:
            warning = "\n❌ Now out of stock."
        elif result["after"] <= result["reorder_level"]:
            warning = f"\n⚠️ Low stock (reorder at {result['reorder_level']})."
        text = f"✅ <b>Saved.</b> {esc(result['name'])}: {result['before']} → <b>{result['after']}</b>{warning}"
    LAST_SAVED[user_id] = text
    try:
        send(chat_id, text, MAIN_MENU)
    except tg.TelegramError as error:
        # The change IS saved; only the reply failed. If they tap Confirm again they're told it was saved.
        log.warning("Saved, but the confirmation to user %s could not be sent: %s", user_id, type(error).__name__)


# ---------- Run ----------

def database_problem():
    """Return a plain explanation if the database can't be used by the bot, else None."""
    try:
        with database() as conn:
            cur = conn.cursor()
            cur.execute("SELECT to_regclass('staff') IS NOT NULL AS has_staff, "
                        "EXISTS (SELECT 1 FROM information_schema.columns "
                        "        WHERE table_name = 'stock_movements' AND column_name = 'client_ref') AS has_client_ref, "
                        "EXISTS (SELECT 1 FROM information_schema.columns "
                        "        WHERE table_name = 'stock_movements' AND column_name = 'sale_id') AS has_sale_id")
            row = cur.fetchone()
    except Exception as error:  # noqa: BLE001
        return f"Can't connect to the database ({str(error).strip().splitlines()[0]}). Check DATABASE_URL in .env."
    if not (row["has_staff"] and row["has_client_ref"] and row["has_sale_id"]):
        return ("The database hasn't been updated for the bot yet: run the files in migrations/ on it, in order "
                "(see README, 'Apply the Database Schema'). To try the bot with practice data instead, "
                "run: python dev/run.py bot")
    return None


def connect_to_telegram():
    """Check the token and switch to polling, waiting out network drops instead of crashing."""
    while True:
        try:
            me = tg.call("getMe")
            tg.call("deleteWebhook")  # this bot uses polling
            return me
        except tg.TelegramError as error:
            if "Unauthorized" in str(error) or "Not Found" in str(error):
                print("Bot not started: Telegram rejected TELEGRAM_BOT_TOKEN. "
                      "Copy the token from @BotFather into .env again.")
                sys.exit(1)
            log.warning("Can't reach Telegram yet (%s). Check the internet connection; retrying in 5 seconds.", error)
            time.sleep(5)


def main():
    if not tg.is_configured():
        print("TELEGRAM_BOT_TOKEN is missing. Create a bot with @BotFather and add the token to .env.")
        sys.exit(1)
    problem = database_problem()
    if problem:
        print(f"Bot not started: {problem}")
        sys.exit(1)
    me = connect_to_telegram()
    print(f"Bot @{me['username']} is running. Press Ctrl+C to stop.")

    offset = None
    while True:
        try:
            updates = tg.get_updates(offset)
        except tg.TelegramError as error:
            if "Conflict" in str(error):
                log.warning("Another copy of this bot is running somewhere (only one can run at a time). "
                            "Stop the other copy; retrying in 5 seconds.")
            else:
                log.warning("Telegram unreachable (%s), retrying in 5 seconds", error)
            time.sleep(5)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            try:
                handle_update(update)
            except Exception:  # noqa: BLE001 – keep the bot running whatever happens
                log.exception("Handling update %s failed", update.get("update_id"))
                chat = (update.get("message") or (update.get("callback_query") or {}).get("message") or {}).get("chat")
                if chat:
                    try:
                        send(chat["id"], "Sorry, something went wrong. Please try again.", MAIN_MENU)
                    except tg.TelegramError:
                        pass


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nBot stopped.")
