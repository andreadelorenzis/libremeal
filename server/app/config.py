import os
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def _flag(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _tz() -> ZoneInfo:
    try:
        return ZoneInfo(os.environ.get("TZ", "").strip() or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
DB_URL = os.environ.get("DB_URL", f"sqlite:///{DATA_DIR / 'libremeal.db'}")
APP_TOKEN = os.environ.get("APP_TOKEN", "")
LOCAL_TZ = _tz()
WEB_DIR = Path(__file__).resolve().parents[1] / "web"
# true = from the home network the app does not ask for the token
NO_TOKEN_ON_LAN = _flag("NO_TOKEN_ON_LAN", "true")
# true = the server runs inside the Android app: food database tiers and AI keys are managed in Settings (food/tiers.py,
# ai_keys.py), and there is no .env file to mention
ON_DEVICE = _flag("ON_DEVICE", "false")
FOOD_DB_DIR = os.environ.get("FOOD_DB_DIR", "") or str(DATA_DIR / "fooddb")
# language until one is chosen in Settings: en | it
DEFAULT_LANGUAGE = os.environ.get("DEFAULT_LANGUAGE", "en").strip().lower() or "en"

# --- AI: Gemini by default; other models in data/models.json (see docs) ---
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite"
MODELS_FILE = Path(os.environ.get("MODELS_FILE", DATA_DIR / "models.json"))
# model until one is chosen in Settings: the id of an entry of models.json; empty = Gemini GEMINI_MODEL
MODEL_ID = os.environ.get("MODEL_ID", "").strip()
# voice notes: OpenAI-compatible transcription server (faster-whisper / Speaches, OpenAI...); empty = Gemini
TRANSCRIBE_BASE_URL = os.environ.get("TRANSCRIBE_BASE_URL", "").strip()
TRANSCRIBE_MODEL = os.environ.get("TRANSCRIBE_MODEL", "").strip() or "Systran/faster-whisper-small"
TRANSCRIBE_API_KEY = os.environ.get("TRANSCRIBE_API_KEY", "").strip()

# --- food database (foods.db), downloaded on first start into the data/ volume (assets.py) ---
FOOD_DB_PATH = os.environ.get("FOOD_DB_PATH", "")
AUTO_DOWNLOAD = _flag("AUTO_DOWNLOAD", "true")
# a .sha256 file must sit next to it (same URL + .sha256), or FOOD_DB_SHA256 pins the checksum
FOOD_DB_URL = (os.environ.get("FOOD_DB_URL", "").strip()
               or "https://github.com/andreadelorenzis/libremeal/releases/download/data-2026.11.25/foods.db.gz")
FOOD_DB_SHA256 = os.environ.get("FOOD_DB_SHA256", "").strip().lower()


# salt, sugars, vitamins... of the same foods (food/nutrients.py), downloaded like the food database
NUTRIENTS_DB_PATH = os.environ.get("NUTRIENTS_DB_PATH", "")
NUTRIENTS_DB_URL = (os.environ.get("NUTRIENTS_DB_URL", "").strip()
                    or "https://github.com/andreadelorenzis/libremeal/releases/download/nutrients-2026.12.26/nutrients.db.gz")
NUTRIENTS_DB_SHA256 = os.environ.get("NUTRIENTS_DB_SHA256", "").strip().lower()


CURRENCY = os.environ.get("CURRENCY", "").strip() or "€"            # of the prices in the meal plan


def nutrients_db_path() -> Path:
    if NUTRIENTS_DB_PATH:
        return Path(NUTRIENTS_DB_PATH)
    return Path(FOOD_DB_DIR) / "nutrients.db" if ON_DEVICE else DATA_DIR / "nutrients.db"


def food_db_path() -> Path:
    if ON_DEVICE:
        from .food.tiers import active_path
        return active_path()
    return Path(FOOD_DB_PATH) if FOOD_DB_PATH else DATA_DIR / "foods.db"


# weekly nutrition report, written by itself on Monday morning
WEEKLY_REPORT_AUTO = _flag("WEEKLY_REPORT_AUTO", "true")
# at startup assigns the food group (for score and analysis) to meal items that have none
FOOD_GROUPS_AUTO = _flag("FOOD_GROUPS_AUTO", "true")
# automatic database backup: every day at midnight in data/backups/ (7 daily + 4 weekly)
BACKUP_AUTO = _flag("BACKUP_AUTO", "true")
BACKUP_DIR = os.environ.get("BACKUP_DIR", "")
