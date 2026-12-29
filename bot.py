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

# Telegram's copy_text button copies the real password directly to the
# user's clipboard without displaying the password in the chat message.
_previous_review_keyboard = _original.review_keyboard

def review_keyboard_with_copy(data, user_id):
    keyboard = _previous_review_keyboard(data, user_id)
    keyboard["inline_keyboard"].insert(0, [{
        "text": "📋 Copy Password",
        "copy_text": {"text": data["password"]}
    }])
    return keyboard

_original.review_keyboard = review_keyboard_with_copy
app = _original.app
