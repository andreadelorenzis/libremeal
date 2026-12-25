"""The food database tiers of the Android app (ON_DEVICE), in FOOD_DB_DIR.

- base: inside the APK, copied there by the app at the first start. Never deleted.
- europe, world: downloaded from Settings (checksum pinned here), one at a time: each contains the smaller ones, so the
  biggest installed is the one in use and a new download replaces the previous one.

These databases have no embeddings (meta "embeddings": false): the search is full-text only.
Foods keep the same ids in every tier, so meals already saved do not change.
"""
import threading
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from .. import assets, config
from ..deps import require_dashboard
from ..i18n import tr

RELEASE = "https://github.com/andreadelorenzis/libremeal/releases/download/data-2026.11.25"
# from tiers.json of the release; smallest first
TIERS = {
    "base": {"foods": 278451, "db_bytes": 44601344, "gz_bytes": 20684350,
             "sha256": "bae5992436a60d2af0b2f6207c3fe94520fc8187a5e6b9f0496dd91e65a0f49e"},
    "europe": {"foods": 2029978, "db_bytes": 296140800, "gz_bytes": 130805150,
               "sha256": "db56b8708fa40e1b676626133f07bd666015a01f870ed7689d9342cd27da6d81"},
    "world": {"foods": 3158854, "db_bytes": 485134336, "gz_bytes": 211972061,
              "sha256": "c78d80a58e21f7af7241ddf83a7cd2677617a542939ee6cae3df8acc06975f5a"},
}
DOWNLOADABLE = ("europe", "world")


def path(tier: str) -> Path:
    return Path(config.FOOD_DB_DIR) / f"foods-{tier}.db"


def active() -> str | None:
    return next((t for t in reversed(TIERS) if path(t).exists()), None)


def active_path() -> Path:
    return path(active() or "base")


def _asset(tier: str) -> assets.Asset:
    info = TIERS[tier]

    def ready():
        for other in DOWNLOADABLE:
            if other != tier:
                path(other).unlink(missing_ok=True)
        _forget()

    return assets.Asset(f"foods_{tier}", f"Food database ({tier})", f"foods-{tier}.db.gz",
                        url=lambda: f"{RELEASE}/foods-{tier}.db.gz", sha256=lambda: TIERS[tier]["sha256"],
                        installed=lambda: path(tier).exists(),
                        install=lambda package: assets.install_foods(package, path(tier)),
                        # free space: the pack, the database next to it, and some room
                        space_factor=1.1 * (info["gz_bytes"] + info["db_bytes"]) / info["gz_bytes"],
                        workdir=lambda: Path(config.FOOD_DB_DIR), on_ready=ready,
                        remove=lambda: path(tier).unlink(missing_ok=True))


ASSETS = {t: _asset(t) for t in DOWNLOADABLE}
BUSY = ("waiting", "downloading", "verifying", "installing")
_lock = threading.Lock()


def _forget():
    from . import search
    search._meta_cache.clear()
    search._bits_cache.clear()


def _part(tier: str) -> Path:
    return Path(config.FOOD_DB_DIR) / f"{ASSETS[tier].filename}.part"


def state() -> dict:
    out = []
    for t, info in TIERS.items():
        row = {"tier": t, "foods": info["foods"], "db_bytes": info["db_bytes"], "download_bytes": info["gz_bytes"],
               "installed": path(t).exists(), "removable": t in DOWNLOADABLE}
        if t in ASSETS:
            st = ASSETS[t].state
            row |= {k: st.get(k) for k in ("status", "done", "total", "error")}
            # an interrupted download (Android closed the app) goes on from here
            row["partial_bytes"] = _part(t).stat().st_size if st["status"] not in BUSY and _part(t).exists() else 0
        out.append(row)
    return {"active": active(), "tiers": out}


def download(tier: str):
    with _lock:
        if any(a.state["status"] in BUSY for a in ASSETS.values()):
            raise HTTPException(409, tr("A download is already running", "C'è già un download in corso"))
        asset = ASSETS[tier]
        asset.cancel.clear()
        asset.state = {"status": "waiting"}
    threading.Thread(target=assets.fetch, args=(asset,), daemon=True, name=f"tier-{tier}").start()


def delete(tier: str):
    """Removes a downloaded tier, or stops its download. The search goes back to a smaller one."""
    asset = ASSETS[tier]
    if asset.state["status"] in BUSY:
        asset.cancel.set()                      # fetch() deletes the partial file when it stops
        return
    _part(tier).unlink(missing_ok=True)
    path(tier).unlink(missing_ok=True)
    asset.state = {"status": "idle"}
    _forget()


def _on_device():
    if not config.ON_DEVICE:
        raise HTTPException(404, "Only in the Android app")


router = APIRouter(prefix="/api/food/db", dependencies=[Depends(_on_device), Depends(require_dashboard)])


def _known(tier: str):
    if tier not in ASSETS:
        raise HTTPException(404, tr("Unknown food database", "DB alimenti sconosciuto"))


@router.get("")
def get_tiers():
    return state()


@router.post("/{tier}/download")
def download_tier(tier: str):
    _known(tier)
    if not path(tier).exists():
        download(tier)
    return state()


@router.delete("/{tier}")
def delete_tier(tier: str):
    _known(tier)
    delete(tier)
    return state()
