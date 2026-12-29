"""RedditKey entry point with a private one-tap copy control.

The full bot source is loaded from RedditKey-updated.zip.
"""
import importlib
import pathlib
import sys
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
ARCHIVE_URL = "https://raw.githubusercontent.com/ZeninXcode/RedditKey/main/RedditKey-updated.zip"
RUNTIME_DIR = ROOT / "_redditkey_runtime"
SOURCE_FILE = RUNTIME_DIR / "redditkey_original.py"

RUNTIME_DIR.mkdir(exist_ok=True)
if not SOURCE_FILE.exists():
    archive_path = RUNTIME_DIR / "source.zip"
    with urllib.request.urlopen(ARCHIVE_URL, timeout=45) as response:
        archive_path.write_bytes(response.read())

    with zipfile.ZipFile(archive_path) as archive:
        member = "GhostKey-main/bot.py"
        if member not in archive.namelist():
            raise RuntimeError("bot.py was not found inside RedditKey-updated.zip")
        SOURCE_FILE.write_bytes(archive.read(member))

sys.path.insert(0, str(RUNTIME_DIR))
_original = importlib.import_module("redditkey_original")

# Keep the password in the message, but protect it with Telegram's spoiler.
# The Copy Password button copies it directly without revealing it in chat.
_previous_review_text = _original.review_message_text
_previous_review_keyboard = _original.review_keyboard

def review_message_text_with_spoiler(data):
    password = data["password"]
    return (
        "<b>👻 GHOST KEY — REVIEW RECORD</b>\\n\\n"
        "🔐 <b>Password (tap to reveal)</b>\\n"
        f"<tg-spoiler><code>{_original.html.escape(password)}</code></tg-spoiler>\\n\\n"
        "📧 <b>Email:</b>\\n"
        f"<code>{_original.html.escape(data['email'])}</code>\\n\\n"
        "📝 <b>User Code:</b>\\n"
        f"<code>{_original.html.escape(data['user_code'])}</code>\\n\\n"
        "Tap Save to Airtable to store this record."
    )

def review_keyboard_with_copy(data, user_id):
    keyboard = _previous_review_keyboard(data, user_id)
    rows = [
        row for row in keyboard["inline_keyboard"]
        if not any(button.get("callback_data") in ("show_password", "hide_password") for button in row)
    ]
    rows.insert(0, [{
        "text": "📋 Copy Password",
        "copy_text": {"text": data["password"]}
    }])
    keyboard["inline_keyboard"] = rows
    return keyboard

_original.review_message_text = review_message_text_with_spoiler
_original.review_keyboard = review_keyboard_with_copy
app = _original.app
