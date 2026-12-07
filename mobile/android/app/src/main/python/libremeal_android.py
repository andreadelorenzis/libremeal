"""Starts the LibreMeal server inside the Android app, on 127.0.0.1 only. Called from MainActivity in a thread."""
import os
import secrets
import time


def serve(files_dir: str, port: int, tz: str = "UTC"):
    t0 = time.monotonic()
    os.environ.update({
        "DATA_DIR": files_dir,
        "TZ": tz,                                 # the phone's timezone: days and meal times
        "APP_TOKEN": secrets.token_hex(16),       # nothing outside the phone can reach the server...
        "NO_TOKEN_ON_LAN": "true",                # ...and from loopback the web app needs no token (see report)
        "AUTO_DOWNLOAD": "false",
        "BACKUP_AUTO": "false",
        "WEEKLY_REPORT_AUTO": "false",
        "FOOD_GROUPS_AUTO": "false",
    })
    import web                                     # noqa: F401  extracts the web app to the filesystem
    t1 = time.monotonic()
    import app.main
    t2 = time.monotonic()
    print(f"[proto] extract web {t1 - t0:.2f}s, import app {t2 - t1:.2f}s", flush=True)

    import uvicorn
    uvicorn.run(app.main.app, host="127.0.0.1", port=port, log_level="warning")
