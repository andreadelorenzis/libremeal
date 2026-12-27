"""Large resources downloaded on first start into the data/ volume: the food DB.

They are neither in the repository nor in the Docker image. If missing and the URL is configured, at startup a thread:
  1. reads the checksum (URL + ".sha256", or *_SHA256 in .env, which takes precedence);
  2. downloads the pack into data/<name>.part computing the sha256 (resumes with Range if the server supports it);
  3. on a checksum mismatch deletes the .part and stops (retries at the next restart);
  4. installs into a temporary place and only at the end moves it with an atomic rename.
An interrupted download never leaves a half foods.db, nor the .complete marker of the images.
"""
import gzip
import hashlib
import os
import re
import shutil
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import config
from .food import nutrients

CHUNK = 1 << 20
TIMEOUT = 30


@dataclass
class Asset:
    name: str
    label: str
    filename: str                                   # name of the downloaded pack (for the .part)
    url: Callable[[], str]
    sha256: Callable[[], str]
    installed: Callable[[], bool]
    install: Callable[[Path], None]                 # pack verified -> installed
    space_factor: float                             # free space required, in multiples of the pack
    workdir: Callable[[], Path]                     # where to download the .part (same disk as the destination)
    on_ready: Callable[[], None] | None = None
    remove: Callable[[], None] = lambda: None       # undoes install, if cancelled meanwhile
    state: dict = field(default_factory=lambda: {"status": "idle"})
    cancel: threading.Event = field(default_factory=threading.Event)     # set: the download stops and is deleted


class AssetError(RuntimeError):
    pass


class Cancelled(Exception):
    pass


# ---------- food DB ----------

def install_foods(package: Path, target: Path | None = None):
    target = target or config.food_db_path()
    tmp = target.with_name(target.name + ".tmp")
    tmp.unlink(missing_ok=True)
    try:
        with gzip.open(package, "rb") as src, tmp.open("wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK * 4)
        from .food import localdb
        conn = localdb.connect(tmp, readonly=True)
        try:
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            n = conn.execute("SELECT max(rowid) FROM foods").fetchone()[0] or 0
        finally:
            conn.close()
        # the tiers of the Android app have no embeddings, and say so
        if ("embedding_model" not in meta and meta.get("embeddings") != "false") or n <= 0:
            raise AssetError("foods.db not valid: meta or foods table missing")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def _foods_ready():
    from .food import search
    search._meta_cache.clear()
    search._bits_cache.clear()
    try:
        search.warmup()                              # model and index in memory before the first search
    except Exception as e:
        print(f"[assets] food search not ready: {e}")


ASSETS = [
    Asset("foods_db", "Food database", "foods.db.gz",
          url=lambda: config.FOOD_DB_URL, sha256=lambda: config.FOOD_DB_SHA256,
          installed=lambda: config.food_db_path().exists(), install=install_foods, space_factor=2.8,
          workdir=lambda: config.food_db_path().parent, on_ready=_foods_ready),
    Asset("nutrients_db", "Nutrients (salt, vitamins...)", "nutrients.db.gz",
          url=lambda: config.NUTRIENTS_DB_URL, sha256=lambda: config.NUTRIENTS_DB_SHA256,
          installed=nutrients.ready, install=nutrients.install, space_factor=4,
          workdir=lambda: config.nutrients_db_path().parent, on_ready=nutrients.on_ready),
]
_lock = threading.Lock()


# ---------- download ----------

def _open(url: str, headers: dict | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": "libremeal", **(headers or {})})
    return urllib.request.urlopen(req, timeout=TIMEOUT)


def _expected_sha256(asset: Asset) -> str:
    digest = asset.sha256()
    if not digest:
        with _open(asset.url() + ".sha256") as r:
            digest = r.read(4096).decode("utf-8", "replace").split()[0].lower() if r else ""
    if not re.fullmatch(r"[0-9a-f]{64}", digest or ""):
        raise AssetError(f"invalid checksum for {asset.label}: {digest!r}")
    return digest


def _set(asset: Asset, **kw):
    asset.state = {**asset.state, **kw}


def _download(asset: Asset, part: Path) -> str:
    """Downloads (or resumes) the pack into the .part and returns its sha256."""
    import urllib.error
    h = hashlib.sha256()
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    try:
        r = _open(asset.url(), headers)
    except urllib.error.HTTPError as e:
        if have and e.code == 416:                         # .part already as long as (or longer than) the file: start over
            part.unlink()
            return _download(asset, part)
        raise
    with r:
        if have and r.status == 206:                      # resume: the hash starts from the bytes already downloaded
            with part.open("rb") as f:
                while chunk := f.read(CHUNK):
                    h.update(chunk)
            mode = "ab"
            total = have + int(r.headers.get("Content-Length") or 0)
        else:
            have, mode = 0, "wb"
            total = int(r.headers.get("Content-Length") or 0)
        if total:
            free = shutil.disk_usage(part.parent).free + have
            if free < total * asset.space_factor:
                raise AssetError(f"spazio insufficiente: servono {total * asset.space_factor / 1e9:.1f} GB, "
                                 f"liberi {free / 1e9:.1f} GB")
        _set(asset, status="downloading", total=total, done=have)
        last = 0.0
        with part.open(mode) as f:
            while chunk := r.read(CHUNK):
                if asset.cancel.is_set():
                    raise Cancelled
                f.write(chunk)
                h.update(chunk)
                have += len(chunk)
                if time.monotonic() - last > 0.5:
                    _set(asset, done=have)
                    last = time.monotonic()
        _set(asset, done=have)
        if total and have != total:
            raise AssetError(f"download interrupted ({have} of {total} bytes)")
    return h.hexdigest()


def fetch(asset: Asset) -> bool:
    """Downloads and installs a resource. True if installed; errors end up in the status and the logs."""
    part = asset.workdir() / f"{asset.filename}.part"
    try:
        part.parent.mkdir(parents=True, exist_ok=True)
        expected = _expected_sha256(asset)
        print(f"[assets] {asset.label}: downloading from {asset.url()}")
        digest = _download(asset, part)
        _set(asset, status="verifying")
        if digest != expected:
            part.unlink(missing_ok=True)
            raise AssetError(f"checksum mismatch (expected {expected[:12]}…, got {digest[:12]}…): file discarded")
        print(f"[assets] {asset.label}: checksum verified, installing")
        _set(asset, status="installing")
        asset.install(part)
        if asset.cancel.is_set():
            asset.remove()
            raise Cancelled
        part.unlink(missing_ok=True)
        _set(asset, status="ready", error=None)
        print(f"[assets] {asset.label}: ready")
        if asset.on_ready:
            asset.on_ready()
        return True
    except Cancelled:
        part.unlink(missing_ok=True)
        asset.state = {"status": "idle"}
        return False
    except Exception as e:
        _set(asset, status="error", error=str(e))
        print(f"[assets] {asset.label}: error: {e}")
        return False


def pending() -> list[Asset]:
    return [a for a in ASSETS if a.url() and not a.installed()]


def run_pending():
    with _lock:
        for asset in pending():
            fetch(asset)


def start() -> bool:
    """At startup: downloads the missing resources in the background. False if there is nothing to do."""
    if not config.AUTO_DOWNLOAD or not pending():
        return False
    for a in pending():
        _set(a, status="waiting")
    threading.Thread(target=run_pending, daemon=True, name="assets").start()
    return True


def status() -> list[dict]:
    out = []
    for a in ASSETS:
        if a.installed():
            st = {"status": "ready"}
        elif not a.url():
            st = {"status": "not_configured"}
        else:
            st = dict(a.state)
        out.append({"name": a.name, "label": a.label, **st})
    return out
