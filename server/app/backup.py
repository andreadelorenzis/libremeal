"""Automatic backup of the SQLite database.

Every day at midnight (or as soon as the server comes back on, if it was off at midnight) a consistent copy
with the SQLite backup API in data/backups/. If that day already has a manual backup, that one counts (rotation
still keeps a single backup per day); the "before restore" one does not count. The last 7 daily ones and one per week for 4 weeks are kept.
A restore first backs up the current state, then copies the chosen backup into the database.
"""
import json
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from .i18n import tr
from . import config
from .deps import require_dashboard
from .errors import NotFound, ServiceError

router = APIRouter(prefix="/api/backups", dependencies=[Depends(require_dashboard)])
# name: libremeal-YYYYMMDD-HHMMSS[-label].db; the label can contain dashes ("before-restore")
NAME = re.compile(r"^libremeal-(\d{8})-(\d{6})(?:-([a-z]+(?:-[a-z]+)*))?\.db$")
SAFETY = "before-restore"          # state before the last restore: only one is kept
_lock = threading.Lock()


MARKER = "LIBREMEAL_BACKUPS"


def backup_dir() -> Path:
    """Backup folder. If BACKUP_DIR is set it must contain the LIBREMEAL_BACKUPS file, created once
    on the backup disk: if missing, the disk is probably not mounted (Docker would have created an empty folder
    on the main disk), so it falls back to data/backups and reports it."""
    if config.BACKUP_DIR:
        d = Path(config.BACKUP_DIR)
        if (d / MARKER).exists():
            return d
    d = config.DATA_DIR / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backup_warning() -> str | None:
    if config.BACKUP_DIR and not (Path(config.BACKUP_DIR) / MARKER).exists():
        return tr(f"The backup folder {config.BACKUP_DIR} does not contain the file {MARKER}: the disk is not mounted or "
                  "was not prepared. Backups go to data/backups, on the same disk as the database.",
                  f"La cartella dei backup {config.BACKUP_DIR} non contiene il file {MARKER}: il disco non è montato o "
                  "non è stato preparato. I backup vanno in data/backups, sullo stesso disco del database.")
    return None


def _db_path() -> Path:
    if not config.DB_URL.startswith("sqlite:///"):
        raise ServiceError(tr("Backups work only with SQLite", "Il backup funziona solo con SQLite"))
    return Path(config.DB_URL.removeprefix("sqlite:///"))


def make_backup(tag: str = "", rotate_after: bool = True) -> dict:
    with _lock:
        now = datetime.now(config.LOCAL_TZ)
        while True:                              # two backups in the same second do not overwrite each other
            target = backup_dir() / f"libremeal-{now:%Y%m%d-%H%M%S}{'-' + tag if tag else ''}.db"
            if not target.exists():
                break
            now += timedelta(seconds=1)
        try:
            src = sqlite3.connect(_db_path())
            dst = sqlite3.connect(target)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
        except Exception:
            target.unlink(missing_ok=True)       # a failed backup must not remain as an empty file (it would count as done)
            raise
        if rotate_after:
            rotate()
        return info(target)


def _meta(p: Path) -> Path:
    """File next to the "before restore" backup: when the restore was done and from which backup."""
    return p.with_name(p.name + ".json")


def info(p: Path) -> dict:
    m = NAME.match(p.name)
    when = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S") if m else None
    out = {"name": p.name, "size": p.stat().st_size, "created": when.isoformat() if when else None}
    if _meta(p).exists():
        try:
            out["restore"] = json.loads(_meta(p).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return out


def _remove(p: Path):
    p.unlink(missing_ok=True)
    _meta(p).unlink(missing_ok=True)


def list_backups() -> list[dict]:
    return [info(p) for p in sorted(backup_dir().glob("libremeal-*.db"), reverse=True) if NAME.match(p.name)]


def rotate(keep_daily: int = 7, keep_weekly: int = 4):
    """Keeps the last backup of each of the last 7 days, the last one of each of the 4 previous weeks
    and only the last "before restore" (the state before the last restore: counted separately, so a
    backup of the same day does not delete it). Manual backups count as daily ones."""
    def newest_first(p: Path):
        m = NAME.match(p.name)
        return (m.group(1), m.group(2), bool(m.group(3)))   # same second: the one with a label (manual) wins
    every = sorted((p for p in backup_dir().glob("libremeal-*.db") if NAME.match(p.name)), key=newest_first, reverse=True)
    safety = [p for p in every if NAME.match(p.name).group(3) == SAFETY]
    for p in safety[1:]:
        _remove(p)
    files = [p for p in every if NAME.match(p.name).group(3) != SAFETY]
    keep, days, weeks = set(), [], []
    for p in files:
        d = datetime.strptime(NAME.match(p.name).group(1), "%Y%m%d").date()
        if d not in days and len(days) < keep_daily:
            days.append(d); keep.add(p)
        elif d not in days:
            wk = d.isocalendar()[:2]
            if wk not in weeks and len(weeks) < keep_weekly:
                weeks.append(wk); keep.add(p)
    for p in files:
        if p not in keep:
            _remove(p)


def restore(name: str) -> dict:
    if not NAME.match(name):
        raise NotFound(tr("Backup not found", "Backup non trovato"))
    src_path = backup_dir() / name
    if not src_path.exists():
        raise NotFound(tr("Backup not found", "Backup non trovato"))
    # rotation must happen afterwards: if the old "before restore" is the very one being restored,
    # deleting it now would remove the file to copy
    safety = make_backup(SAFETY, rotate_after=False)
    with _lock:
        src = sqlite3.connect(src_path)
        dst = sqlite3.connect(_db_path())
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    from .db import get_engine
    get_engine().dispose()                       # open connections re-read the restored database
    src_info = info(src_path)
    _meta(backup_dir() / safety["name"]).write_text(json.dumps({
        "restored_at": datetime.now(config.LOCAL_TZ).replace(tzinfo=None).isoformat(timespec="seconds"),
        "restored_from": name, "restored_from_created": src_info["created"],
    }), encoding="utf-8")
    rotate()
    return {"restored": name, "safety_backup": safety["name"]}


def has_daily_backup(day: str) -> bool:
    """Is there already a backup for day `day` (YYYYMMDD), automatic or manual? The "before restore" does not count."""
    for p in backup_dir().glob(f"libremeal-{day}-*.db"):
        m = NAME.match(p.name)
        if m and m.group(3) != SAFETY:
            return True
    return False


def maybe_backup(now: datetime | None = None) -> dict | None:
    """The day's backup, if missing: from midnight on, at the first useful check."""
    now = now or datetime.now(config.LOCAL_TZ)
    if has_daily_backup(now.strftime("%Y%m%d")):
        return None
    return make_backup()


# ---------- one file to keep, or to move to another phone or server ----------

def export_file() -> Path:
    """A consistent copy of the database in a temporary file (the caller deletes it). AI keys are not in it."""
    import os
    import tempfile
    fd, name = tempfile.mkstemp(suffix=".tmp", dir=backup_dir())
    os.close(fd)
    try:
        with _lock:
            src, dst = sqlite3.connect(_db_path()), sqlite3.connect(name)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
    except Exception:
        Path(name).unlink(missing_ok=True)
        raise
    return Path(name)


def check_database(path: Path):
    """Raises if the file is not a whole LibreMeal database."""
    try:
        conn = sqlite3.connect(path)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            whole = conn.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        tables, whole = set(), False
    if not whole or not {"meal", "mealitem", "catalogitem"} <= tables:
        raise ServiceError(tr("This file is not a LibreMeal export", "Questo file non è un export di LibreMeal"))


def import_file(source) -> dict:
    """Replaces the data with those of an exported file; the state before goes in a "before restore" backup."""
    import shutil
    now = datetime.now(config.LOCAL_TZ)
    while (target := backup_dir() / f"libremeal-{now:%Y%m%d-%H%M%S}-imported.db").exists():
        now += timedelta(seconds=1)
    try:
        with target.open("wb") as f:
            shutil.copyfileobj(source, f)
        check_database(target)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    out = restore(target.name)
    from .db import get_engine, reset_engine
    reset_engine()                               # an export of an older version gets the missing tables and columns
    get_engine()
    return out


_started = False


def start_scheduler():
    global _started
    if _started or not config.BACKUP_AUTO:
        return
    _started = True

    def worker():
        time.sleep(30)                         # let startup finish
        while True:
            # check every minute: the backup starts within a minute of midnight, even after a
            # PC standby (a single sleep until midnight would skip the day if the clock jumps ahead)
            wait = 60
            try:
                if b := maybe_backup():
                    print(f"[backup] created {b['name']}", flush=True)
            except Exception as e:
                print(f"[backup] failed, retrying in 10 minutes: {e}", flush=True)
                wait = 600
            time.sleep(wait)

    threading.Thread(target=worker, daemon=True, name="backup").start()


@router.get("")
def backups():
    return {"backups": list_backups(), "dir": str(backup_dir()), "warning": backup_warning()}


@router.post("")
def backup_now():
    return make_backup("manuale")


@router.get("/export")
def export_api():
    path = export_file()
    name = f"libremeal-export-{datetime.now(config.LOCAL_TZ):%Y%m%d}.db"
    return FileResponse(path, media_type="application/octet-stream", filename=name,
                        background=BackgroundTask(path.unlink, missing_ok=True))


@router.post("/import")
def import_api(file: UploadFile):
    return import_file(file.file)


@router.post("/{name}/restore")
def restore_api(name: str):
    return restore(name)
