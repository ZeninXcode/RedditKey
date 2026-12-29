"""RedditKey entry point.

The complete application source is stored in RedditKey-updated.zip.
This loader extracts its bot.py and exposes its Flask app to Gunicorn.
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
app = _original.app
