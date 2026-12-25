"""The Android app's server (ON_DEVICE, #2): food database tiers, full-text search, AI keys, export and import."""
import gzip
import hashlib
import io
import json
import os
import sqlite3
import stat
import time

import pytest

from app import ai_keys, config
from app.agent import registry
from app.food import search, tiers

from .fooddb_helpers import FOODS, build_foods_db
from .test_assets import Server


def tier_db(path, tier, foods=FOODS):
    """A database as the release's tiers: no vectors, "embeddings": false."""
    build_foods_db(path, foods)
    c = sqlite3.connect(path)
    c.execute("UPDATE foods SET embedding = x''")
    c.execute("DELETE FROM foods_bits")
    c.execute("DELETE FROM meta WHERE key = 'embedding_model'")
    c.executemany("INSERT INTO meta VALUES (?, ?)", [("embeddings", "false"), ("tier", json.dumps(tier))])
    c.commit()
    c.close()
    return path


@pytest.fixture()
def device(client, tmp_path, monkeypatch):
    folder = tmp_path / "fooddb"
    folder.mkdir()
    monkeypatch.setattr(config, "ON_DEVICE", True)
    monkeypatch.setattr(config, "FOOD_DB_DIR", str(folder))
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    for a in tiers.ASSETS.values():
        a.state = {"status": "idle"}
        a.cancel.clear()
    monkeypatch.setattr(search, "get_encoder", lambda model=None: pytest.fail("no embeddings on the phone"))
    tiers._forget()
    search._local.__dict__.clear()
    tier_db(folder / "foods-base.db", "base")
    yield client
    tiers._forget()
    search._local.__dict__.clear()


@pytest.fixture()
def release(tmp_path, monkeypatch):
    """The release's packs of europe and world, with their checksums, on a local server."""
    s = Server()
    monkeypatch.setattr(tiers, "RELEASE", s.url)
    for t in tiers.DOWNLOADABLE:
        extra = {"id": f"80000000000{len(t)}", "name": f"Prodotto {t}", "brand": None, "kcal": 1, "p": 0, "c": 0, "f": 0, "scans": 1}
        pack = gzip.compress(tier_db(tmp_path / f"src-{t}.db", t, FOODS + [extra]).read_bytes())
        s.publish(f"foods-{t}.db.gz", pack)
        monkeypatch.setitem(tiers.TIERS[t], "sha256", hashlib.sha256(pack).hexdigest())
    yield s
    s.httpd.shutdown()


def wait(client, tier, *status):
    for _ in range(200):
        row = next(x for x in client.get("/api/food/db").json()["tiers"] if x["tier"] == tier)
        if row["status"] in status:
            return row
        time.sleep(0.02)
    raise AssertionError(row)


def names(q):
    rows, errors = search.search_foods(q)
    assert errors == []
    return [r["name"] for r in rows]


def test_only_on_the_device(client):
    assert client.get("/api/food/db").status_code == 404 and client.get("/api/ai-keys").status_code == 404
    assert client.get("/api/config").json()["on_device"] is False


def test_base_works_offline_without_embeddings(device):
    cfg = device.get("/api/config").json()
    assert cfg["on_device"] is True and cfg["food_db_ready"] is True and cfg["food_enabled"] is False
    assert names("spaghetti barilla")[0] == "Spaghetti n.5"
    search.warmup()                                                      # does not load the embedding model


def test_download_switch_and_delete(device, release):
    assert device.get("/api/food/db").json()["active"] == "base" and names("prodotto europe") == []
    device.post("/api/food/db/europe/download")
    wait(device, "europe", "ready")
    assert device.get("/api/food/db").json()["active"] == "europe"
    assert names("prodotto europe") == ["Prodotto europe"]
    device.post("/api/food/db/world/download")                            # replaces europe
    wait(device, "world", "ready")
    got = {x["tier"]: x["installed"] for x in device.get("/api/food/db").json()["tiers"]}
    assert got == {"base": True, "europe": False, "world": True} and names("prodotto world") == ["Prodotto world"]
    assert device.delete("/api/food/db/world").json()["active"] == "base" and names("banana") == ["Banana"]
    assert sorted(p.name for p in tiers.path("base").parent.iterdir()) == ["foods-base.db"]
    assert device.delete("/api/food/db/base").status_code == 404


def test_wrong_checksum_keeps_the_current_tier(device, release, monkeypatch):
    monkeypatch.setitem(tiers.TIERS["europe"], "sha256", "0" * 64)
    device.post("/api/food/db/europe/download")
    assert "checksum" in wait(device, "europe", "error")["error"]
    assert device.get("/api/food/db").json()["active"] == "base"


def test_interrupted_download_resumes_and_can_be_dropped(device, release):
    release.cut = 100
    device.post("/api/food/db/europe/download")
    assert wait(device, "europe", "error")["partial_bytes"] == 100
    release.cut = None
    device.post("/api/food/db/europe/download")
    wait(device, "europe", "ready")
    assert release.requests[-1][1] == "bytes=100-"
    device.delete("/api/food/db/europe")
    tiers._part("world").write_bytes(b"half")
    device.delete("/api/food/db/world")
    assert not tiers._part("world").exists()


def test_cancel_while_downloading(device, release):
    asset = tiers.ASSETS["europe"]
    asset.state = {"status": "downloading"}
    assert device.post("/api/food/db/world/download").status_code == 409    # one at a time
    device.delete("/api/food/db/europe")
    assert asset.cancel.is_set()
    from app import assets
    assert assets.fetch(asset) is False
    assert asset.state == {"status": "idle"} and not tiers._part("europe").exists() and tiers.active() == "base"


# ---------- AI keys ----------

def test_keys_enable_the_models_and_never_come_back(device):
    models = lambda: {m["id"]: m["available"] for m in device.get("/api/ai-models").json()["models"]}
    assert models() == {"gemini": False, "claude-sonnet": False, "claude-haiku": False}
    out = device.put("/api/ai-keys", json={"gemini": " secret-gemini-1234 "})
    assert out.json()["gemini"] == "••••1234" and "secret" not in out.text
    assert models()["gemini"] is True and device.get("/api/config").json()["food_enabled"] is True
    device.put("/api/ai-keys", json={"anthropic": "secret-claude-5678"})
    assert models()["claude-sonnet"] is True and models()["gemini"] is True          # the other key stays
    mode = stat.S_IMODE(os.stat(config.DATA_DIR / "ai_keys.json").st_mode)
    assert os.name == "nt" or mode == 0o600
    device.put("/api/ai-keys", json={"gemini": ""})
    assert models()["gemini"] is False


def test_own_server(device):
    assert device.put("/api/ai-keys", json={"custom_url": "192.168.1.20:11434", "custom_model": "x"}).status_code == 400
    device.put("/api/ai-keys", json={"custom_url": "http://192.168.1.20:11434/v1/", "custom_model": "qwen3:8b",
                                     "custom_key": "k-123456789"})
    e = next(m for m in registry.load_models() if m.id == "custom")
    assert (e.base_url, e.model, e.api_key(), e.problem()) == ("http://192.168.1.20:11434/v1", "qwen3:8b", "k-123456789", None)


# ---------- export / import ----------

def test_export_then_import_brings_the_data_back(device):
    device.put("/api/ai-keys", json={"gemini": "secret-gemini-1234"})
    device.post("/api/water", json={"ml": 250})
    r = device.get("/api/backups/export")
    assert r.status_code == 200 and 'filename="libremeal-export-' in r.headers["content-disposition"]
    assert r.content.startswith(b"SQLite format 3") and b"secret-gemini" not in r.content
    assert not list((config.DATA_DIR / "backups").glob("*.tmp"))
    before = device.get("/api/water").json()
    device.post("/api/water", json={"ml": 500})
    assert device.get("/api/water").json() != before
    up = device.post("/api/backups/import", files={"file": ("x.db", io.BytesIO(r.content))})
    assert up.status_code == 200 and device.get("/api/water").json() == before
    assert "before-restore" in up.json()["safety_backup"]


def test_import_of_an_older_version_gets_the_missing_columns(device):
    device.post("/api/water", json={"ml": 250})
    old = config.DATA_DIR / "old.db"
    old.write_bytes(device.get("/api/backups/export").content)
    c = sqlite3.connect(old)
    c.execute("DROP TABLE waterentry")
    c.execute("ALTER TABLE mealitem DROP COLUMN food_group")
    c.commit()
    c.close()
    assert device.post("/api/backups/import", files={"file": ("old.db", old.read_bytes())}).status_code == 200
    assert device.post("/api/water", json={"ml": 250}).status_code in (200, 201)
    assert device.get("/api/meals").status_code == 200


def test_import_refuses_other_files(device):
    device.post("/api/water", json={"ml": 250})
    before = device.get("/api/water").json()
    other = sqlite3.connect(config.DATA_DIR / "other.db")
    other.execute("CREATE TABLE x (y)")
    other.commit()
    other.close()
    for content in (b"not a database", b"", (config.DATA_DIR / "other.db").read_bytes()):
        assert device.post("/api/backups/import", files={"file": ("x.db", content)}).status_code == 400
    assert device.get("/api/water").json() == before
    assert not list((config.DATA_DIR / "backups").glob("*imported*"))


def test_export_needs_the_token(client, monkeypatch):
    monkeypatch.setattr(config, "NO_TOKEN_ON_LAN", False)
    assert client.get("/api/backups/export", headers={"Authorization": ""}).status_code == 401


def test_voice_goes_to_the_model_only_with_a_key(device):
    assert device.get("/api/config").json()["transcribe"] is False           # the browser's recognition
    device.put("/api/ai-keys", json={"gemini": "secret-gemini-1234"})
    assert device.get("/api/config").json()["transcribe"] is True


# ---------- other apps on the phone ----------

def test_only_the_webview_gets_in(device, monkeypatch):
    from fastapi.testclient import TestClient

    from app import deps
    from app.main import app
    monkeypatch.setattr(config, "NO_TOKEN_ON_LAN", False)
    deps._wrong.clear()
    def phone(**cookies):
        return TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 1), cookies=cookies)
    webview, other = phone(lm_token=config.APP_TOKEN), phone()
    for i in range(deps.MAX_WRONG + 5):                                   # guessing must not lock the app itself out
        assert other.get("/api/meals", headers={"Authorization": f"Bearer guess-{i}"}).status_code == 401
    assert "on_device" not in other.get("/api/config").json()
    assert webview.get("/api/meals/export.csv").status_code == 200
    assert webview.post("/api/water", json={"ml": 250}).status_code == 200
    assert webview.get("/api/config").json()["token_required"] is False
    monkeypatch.setattr(config, "ON_DEVICE", False)
    assert webview.get("/api/meals").status_code != 200                   # the plain token is no cookie on a server
    deps._wrong.clear()
