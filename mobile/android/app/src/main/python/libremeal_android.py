"""Starts the LibreMeal server inside the Android app, on 127.0.0.1 only. Called from MainActivity in a thread.

The user's data lives in <files>/data (libremeal.db, models.json, prefs...): Android Auto Backup saves that folder
except the food database, the image cache and the server's own backups (res/xml/backup_rules.xml and
data_extraction_rules.xml).
"""
import os
import time


def serve(files_dir: str, port: int, token: str, tz: str = "UTC", lang: str = "en", version: str = "dev"):
    t0 = time.monotonic()
    data = os.path.join(files_dir, "data")
    os.makedirs(data, exist_ok=True)
    os.environ.update({
        "DATA_DIR": data,
        "TZ": tz,                                 # the phone's timezone: days and meal times
        "APP_TOKEN": token,                       # new at every start, known only to MainActivity's WebView
        "TOKEN_FOR_READS": "true",                # other apps on the phone can reach 127.0.0.1: reads need it too
        "NO_TOKEN_ON_LAN": "false",
        "DEFAULT_LANGUAGE": lang if lang in ("en", "it") else "en",
        "APP_VERSION": version,
        "ON_DEVICE": "true",                      # food database tiers and AI keys are managed in Settings
        "FOOD_DB_DIR": os.path.join(files_dir, "fooddb"),     # outside data/: not in Android's backup
        "AUTO_DOWNLOAD": "false",
        "BACKUP_AUTO": "false",
        "WEEKLY_REPORT_AUTO": "false",
        "FOOD_GROUPS_AUTO": "false",
    })
    import web                                     # noqa: F401  extracts the web app to the filesystem
    t1 = time.monotonic()
    import app.main
    t2 = time.monotonic()
    print(f"[android] extract web {t1 - t0:.2f}s, import app {t2 - t1:.2f}s", flush=True)

    import uvicorn
    uvicorn.run(app.main.app, host="127.0.0.1", port=port, log_level="warning")
