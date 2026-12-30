"""RedditKey entry point with a two-message password review flow."""
import importlib
import os
import pathlib
import sys
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
ARCHIVE_URL = "https://raw.githubusercontent.com/ZeninXcode/RedditKey/main/RedditKey-updated.zip"
RUNTIME_DIR = ROOT / "_redditkey_runtime"
SOURCE_FILE = RUNTIME_DIR / "redditkey_original.py"
RUNTIME_DIR.mkdir(exist_ok=True)

# Always refresh the bundled bot source on each startup so deployments use
# the current repository ZIP rather than a stale extracted copy.
archive_path = RUNTIME_DIR / "source.zip"
with urllib.request.urlopen(ARCHIVE_URL, timeout=45) as response:
    archive_path.write_bytes(response.read())

with zipfile.ZipFile(archive_path) as archive:
    member = "GhostKey-main/bot.py"
    if member not in archive.namelist():
        raise RuntimeError("bot.py was not found inside RedditKey-updated.zip")
    SOURCE_FILE.write_bytes(archive.read(member))

# The bundled source reads ADMIN_IDS at import time. Render uses ADMIN_ID as the
# canonical setting, so bridge it before importing the legacy module.
os.environ["ADMIN_IDS"] = str(os.environ.get("ADMIN_ID") or "").strip()

sys.path.insert(0, str(RUNTIME_DIR))
_original = importlib.import_module("redditkey_original")

# Normalize the bot's legacy field spelling to the exact Airtable column name.
_previous_airtable_create_record = _original.airtable_create_record


# Per-Telegram-user Airtable tables, keyed by immutable numeric Telegram ID.
import os
import threading as _threading
_airtable_table_lock = _threading.RLock()
_user_table_cache = {}

def _get_or_create_user_table(user):
    import urllib.request, json
    uid = str(user.get("id") or "").strip()
    if not uid:
        raise RuntimeError("Telegram user ID is missing.")
    with _airtable_table_lock:
        if uid in _user_table_cache:
            return _user_table_cache[uid]
        base_id = os.environ.get("AIRTABLE_BASE_ID")
        token = os.environ.get("AIRTABLE_TOKEN")
        if not base_id or not token:
            raise RuntimeError("Airtable credentials are missing.")
        url = f"https://api.airtable.com/v0/meta/bases/{base_id}/tables"
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=25) as response:
                tables = json.loads(response.read().decode("utf-8")).get("tables", [])
        except Exception as exc:
            raise RuntimeError(f"Cannot list Airtable tables; token needs schema.bases:read: {exc}") from exc
        table_name = f"Telegram User {uid}"
        for table in tables:
            if table.get("name") == table_name:
                _user_table_cache[uid] = table["id"]
                return table["id"]
        payload = {"name": table_name, "fields": [
            {"name": "Name", "type": "singleLineText"},
            {"name": "Email", "type": "email"},
            {"name": "Password", "type": "singleLineText"},
            {"name": "User Code", "type": "singleLineText"},
            {"name": "Created At", "type": "dateTime", "options": {
                "dateFormat": {"name": "iso"}, "timeFormat": {"name": "24hour"}, "timeZone": "Asia/Kolkata"}},
            {"name": "Record ID", "type": "singleLineText"},
            {"name": "Batch", "type": "singleLineText"},
            {"name": "Telegram Name", "type": "singleLineText"},
            {"name": "Telegram Username", "type": "singleLineText"},
            {"name": "Telegram User ID", "type": "singleLineText"}
        ]}
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=25) as response:
                created = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise RuntimeError(f"Cannot create Airtable table; token needs schema.bases:write and base must have capacity: {exc}") from exc
        _user_table_cache[uid] = created["id"]
        return created["id"]

def _email_exists_in_airtable(email):
    import os, json, urllib.parse, urllib.request
    token = os.environ.get("AIRTABLE_TOKEN")
    base_id = os.environ.get("AIRTABLE_BASE_ID")
    table_id = None
    try:
        from flask import g, has_request_context
        if has_request_context():
            table_id = getattr(g, "airtable_table_id", None)
    except Exception:
        pass
    # Never fall back to the shared/default table: every authorized Telegram
    # account must be checked only against its own isolated Airtable table.
    if not (token and base_id and table_id):
        raise RuntimeError("Duplicate-email check cannot run: Airtable credentials or table settings are missing.")
    formula = "LOWER(TRIM({Email})) = " + json.dumps(str(email).strip().casefold())
    params = urllib.parse.urlencode({"filterByFormula": formula, "maxRecords": "1", "fields[]": "Email"})
    url = f"https://api.airtable.com/v0/{base_id}/{urllib.parse.quote(table_id, safe='')}?{params}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Could not verify duplicate email with Airtable: {exc}") from exc
    return bool(result.get("records"))

def airtable_create_record_with_exact_field_names(fields):
    fields = dict(fields)
    # Attach the Telegram identity of the person who submitted/saved this record.
    try:
        from flask import g, has_request_context
        if has_request_context():
            telegram_user = getattr(g, "telegram_submitter", None) or {}
            first_name = str(telegram_user.get("first_name") or "").strip()
            last_name = str(telegram_user.get("last_name") or "").strip()
            display_name = " ".join(part for part in (first_name, last_name) if part).strip()
            username = str(telegram_user.get("username") or "").strip()
            user_id = telegram_user.get("id")
            fields["Telegram Name"] = display_name or (f"@{username}" if username else "Telegram user")
            fields["Telegram Username"] = f"@{username}" if username else ""
            fields["Telegram User ID"] = str(user_id) if user_id is not None else ""
    except Exception:
        _original.logger.exception("Could not attach Telegram submitter details to Airtable record.")
    if "User code" in fields:
        fields["User Code"] = fields.pop("User code")
    # Airtable singleLineText fields accept strings only. The upstream bot
    # may provide Batch as a list/dict/number, so normalize it safely.
    if "Batch" in fields and fields["Batch"] is not None:
        batch = fields["Batch"]
        if isinstance(batch, (list, dict)):
            import json
            fields["Batch"] = json.dumps(batch, ensure_ascii=False)
        else:
            fields["Batch"] = str(batch)
    # Reject duplicate email addresses already stored in this Reddit VA Management Bot Airtable table.
    email = str(fields.get("Email") or fields.get("email") or "").strip().casefold()
    if email:
        if _email_exists_in_airtable(email):
            global _duplicate_email_error_pending
            _duplicate_email_error_pending = True
            raise ValueError("DUPLICATE_EMAIL: This email already exists in Airtable. No record was saved.")
    # Always populate Airtable's Created At dateTime column at save time.
    if not fields.get("Created At"):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        fields["Created At"] = datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()
    # The original writer reads AIRTABLE_TABLE_ID from the environment.
    # Serialize the write so concurrent Telegram users cannot cross tables.
    with _airtable_table_lock:
        previous_table_id = os.environ.get("AIRTABLE_TABLE_ID")
        try:
            from flask import g, has_request_context
            selected_table_id = getattr(g, "airtable_table_id", None) if has_request_context() else None
        except Exception:
            selected_table_id = None
        if not selected_table_id:
            raise RuntimeError("No Airtable table assigned to this Telegram user.")
        os.environ["AIRTABLE_TABLE_ID"] = selected_table_id
        try:
            return _previous_airtable_create_record(fields)
        finally:
            if previous_table_id is None:
                os.environ.pop("AIRTABLE_TABLE_ID", None)
            else:
                os.environ["AIRTABLE_TABLE_ID"] = previous_table_id

_original.airtable_create_record = airtable_create_record_with_exact_field_names

# Translate the duplicate-email rejection into a clear Telegram message.
# The upstream save_record handler catches the exception and sends a generic
# Airtable failure message; intercept that specific message only.
_duplicate_email_error_pending = False
_previous_send_message = _original.send_message

def _reddit_va_brand(text):
    if isinstance(text, str):
        return (text.replace("Ghost Key", "Reddit VA Management Bot")
                    .replace("GHOST KEY", "REDDIT VA MANAGEMENT BOT")
                    .replace("GhostKey", "Reddit_VA_Management_Bot"))
    return text

def send_message_with_duplicate_email_error(*args, **kwargs):
    global _duplicate_email_error_pending
    if _duplicate_email_error_pending:
        updated_args = list(args)
        if len(updated_args) > 1 and isinstance(updated_args[1], str) and "Could not save to Airtable" in updated_args[1]:
            updated_args[1] = (
                "⚠️ <b>Email already exists!</b>\n\n"
                "This email is already saved in Airtable. No duplicate record was created.\n"
                "Please use a different email address."
            )
            _duplicate_email_error_pending = False
            args = tuple(updated_args)
        elif isinstance(kwargs.get("text"), str) and "Could not save to Airtable" in kwargs["text"]:
            kwargs = dict(kwargs)
            kwargs["text"] = (
                "⚠️ <b>Email already exists!</b>\n\n"
                "This email is already saved in Airtable. No duplicate record was created.\n"
                "Please use a different email address."
            )
            _duplicate_email_error_pending = False
    updated_args = list(args)
    if len(updated_args) > 1:
        updated_args[1] = _reddit_va_brand(updated_args[1])
        args = tuple(updated_args)
    if isinstance(kwargs.get("text"), str):
        kwargs = dict(kwargs)
        kwargs["text"] = _reddit_va_brand(kwargs["text"])
    return _previous_send_message(*args, **kwargs)

_original.send_message = send_message_with_duplicate_email_error

# Apply the product name consistently to all Telegram output, including file captions.
_previous_send_document = _original.send_document
def send_document_with_reddit_va_brand(chat_id, filename, content, caption):
    return _previous_send_document(chat_id, filename, content, _reddit_va_brand(caption))
_original.send_document = send_document_with_reddit_va_brand

# Check standalone email submissions at webhook entry, before the original
# conversation handler can ask for a password or collect more information.
from flask import request as _flask_request, jsonify as _flask_jsonify
import re as _re

@_original.app.before_request
def reject_duplicate_email_before_collection():
    if _flask_request.path != "/webhook" or _flask_request.method != "POST":
        return None
    update = _flask_request.get_json(silent=True) or {}
    message = update.get("message") or update.get("edited_message") or {}
    callback_query = update.get("callback_query") or {}
    sender = message.get("from") or callback_query.get("from") or {}
    chat_id = (message.get("chat") or {}).get("id") or (callback_query.get("message") or {}).get("chat", {}).get("id")
    # Access is restricted to OWNER_ID and ADMIN_ID only. ADMIN_ID accepts
    # one numeric Telegram ID or a comma-separated list of IDs.
    owner_id = str(os.environ.get("OWNER_ID") or "").strip()
    admin_ids = {
        item.strip() for item in str(os.environ.get("ADMIN_ID") or "").split(",")
        if item.strip()
    }
    sender_id = str(sender.get("id") or "").strip()
    if not sender_id or not (sender_id == owner_id or sender_id in admin_ids):
        if chat_id:
            _original.send_message(
                chat_id,
                "⛔ <b>Access Denied</b>\n\n"
                "You are not authorized to use Reddit VA Management Bot. "
                "Contact the bot owner for access."
            )
        return _flask_jsonify({"ok": True}), 200
    try:
        from flask import g
        g.telegram_submitter = sender
        # Each authorized Telegram ID gets its own Airtable table, including
        # the owner and every admin; never share one user's table with another.
        g.airtable_table_id = _get_or_create_user_table(sender)
    except Exception:
        _original.logger.exception("Could not prepare the user's Airtable table.")
        if chat_id := ((message.get("chat") or {}).get("id") or (callback_query.get("message") or {}).get("chat", {}).get("id")):
            _original.send_message(chat_id, "❌ Could not prepare your private Airtable table. The bot owner must check Airtable token permissions (schema.bases:read and schema.bases:write) and the base table limit.")
        return _flask_jsonify({"ok": True}), 200
    submitted = str(message.get("text") or "").strip()
    chat_id = (message.get("chat") or {}).get("id")
    if not chat_id or not _re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", submitted):
        return None
    try:
        duplicate = _email_exists_in_airtable(submitted)
    except Exception:
        _original.logger.exception("Could not check email at submission time.")
        _original.send_message(chat_id, "❌ Could not verify this email with Airtable. Please try again.")
        return _flask_jsonify({"ok": True}), 200
    if duplicate:
        _original.send_message(
            chat_id,
            "⚠️ <b>Email already exists!</b>\n\n"
            "This email is already saved in Airtable. Please submit a different email address."
        )
        return _flask_jsonify({"ok": True}), 200
    return None

# Run this access gate before any authorization hook registered by the
# bundled upstream bot. Otherwise its legacy allow-list rejects admins first.
_before_request_hooks = _original.app.before_request_funcs.setdefault(None, [])
if reject_duplicate_email_before_collection in _before_request_hooks:
    _before_request_hooks.remove(reject_duplicate_email_before_collection)
_before_request_hooks.insert(0, reject_duplicate_email_before_collection)

# Message 1: password only, hidden by Telegram spoiler. Long-pressing the
# message lets the user copy its text without revealing the spoiler.
# Message 2: full review card, with the password hidden again.
def review_message_text_with_spoiler(data):
    return (
        "<b>📋 REDDIT VA MANAGEMENT BOT — REVIEW RECORD</b>\n\n"
        "🔐 <b>Password:</b>\n"
        f"<tg-spoiler>{_original.html.escape(data['password'])}</tg-spoiler>\n\n"
        "📧 <b>Email:</b>\n"
        f"<code>{_original.html.escape(data['email'])}</code>\n\n"
        "📝 <b>User Code:</b>\n"
        f"<code>{_original.html.escape(data['user_code'])}</code>\n\n"
        "Tap Save to Airtable to store this record."
    )

_previous_review_keyboard = _original.review_keyboard

def review_keyboard_without_show_hide(data, user_id):
    keyboard = _previous_review_keyboard(data, user_id)
    keyboard["inline_keyboard"] = [
        row for row in keyboard.get("inline_keyboard", [])
        if not any(
            button.get("callback_data") in ("show_password", "hide_password")
            for button in row
        )
    ]
    # Telegram's native CopyTextButton copies the password to the clipboard.
    keyboard["inline_keyboard"].insert(0, [{
        "text": "📋 Copy Password",
        "copy_text": {"text": data["password"]}
    }])
    return keyboard

def show_record_review_two_messages(chat_id, data, user_id):
    # For newly generated records, create the real password immediately before
    # sending both messages. Forwarded records retain their existing password.
    if data.get("source") != "forwarded":
        data["password"] = _original.generate_password()
    data["password_visible"] = False
    password = data["password"]
    _original.send_message(
        chat_id,
        f"<tg-spoiler>{_original.html.escape(password)}</tg-spoiler>"
    )
    _original.send_message(
        chat_id,
        review_message_text_with_spoiler(data),
        review_keyboard_without_show_hide(data, user_id)
    )

_original.review_message_text = review_message_text_with_spoiler
_original.review_keyboard = review_keyboard_without_show_hide
_original.show_record_review = show_record_review_two_messages
app = _original.app
