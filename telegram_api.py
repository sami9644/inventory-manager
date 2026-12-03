"""
Minimal Telegram Bot API client (standard library only).

Settings (in .env):
  TELEGRAM_BOT_TOKEN     from @BotFather
  TELEGRAM_BOT_USERNAME  the bot's @username, used to build invite links
"""
import html
import json
import os
import urllib.error
import urllib.request

from dotenv import load_dotenv

load_dotenv()


class TelegramError(Exception):
    pass


def is_configured():
    return bool(os.getenv("TELEGRAM_BOT_TOKEN"))


def escape(text):
    """Escape text for messages sent with parse_mode=HTML."""
    return html.escape(str(text if text is not None else ""), quote=False)


def call(method, params=None, network_timeout=15):
    """Call a Bot API method. Returns its "result" or raises TelegramError."""
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise TelegramError("TELEGRAM_BOT_TOKEN is not set in .env")
    api_url = os.getenv("TELEGRAM_API_URL", "https://api.telegram.org")
    body = json.dumps({k: v for k, v in (params or {}).items() if v is not None}).encode()
    request = urllib.request.Request(
        f"{api_url}/bot{token}/{method}", data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=network_timeout) as response:
            data = json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        try:
            data = json.loads(error.read().decode())
        except Exception:  # noqa: BLE001
            raise TelegramError(f"{method} failed: HTTP {error.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise TelegramError(f"{method} failed: {error}") from None
    if not data.get("ok"):
        raise TelegramError(f"{method} failed: {data.get('description', 'unknown error')}")
    return data["result"]


def send_message(chat_id, text, reply_markup=None):
    return call("sendMessage", {
        "chat_id": chat_id, "text": text, "parse_mode": "HTML",
        "reply_markup": reply_markup, "disable_web_page_preview": True,
    })


def edit_message(chat_id, message_id, text, reply_markup=None):
    return call("editMessageText", {
        "chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML",
        "reply_markup": reply_markup, "disable_web_page_preview": True,
    })


def answer_callback(callback_query_id, text=None):
    return call("answerCallbackQuery", {"callback_query_id": callback_query_id, "text": text})


def get_updates(offset=None, wait_seconds=30):
    """Long polling: Telegram holds the request open up to wait_seconds for new messages."""
    return call(
        "getUpdates",
        {"offset": offset, "timeout": wait_seconds, "allowed_updates": ["message", "callback_query"]},
        network_timeout=wait_seconds + 10,
    )


def inline_keyboard(rows):
    """rows: [[(label, callback_data), ...], ...]"""
    return {"inline_keyboard": [[{"text": label, "callback_data": data} for label, data in row] for row in rows]}
