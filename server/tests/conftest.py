import pytest
from fastapi.testclient import TestClient

from zoneinfo import ZoneInfo

from app import config, db

TOKEN = "test-token"
config.LOCAL_TZ = ZoneInfo("Europe/Rome")      # the tests were written for Italian time


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """Every test gets its own data folder and empty database, so nothing is read from a local install (such as a
    language saved in Settings), and the cached language starts from the default (English)."""
    from app import i18n
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "NUTRIENTS_DB_URL", "")
    db.reset_engine(f"sqlite:///{tmp_path / 'isolated.db'}")
    i18n.reset_cache()
    yield
    i18n.reset_cache()
    db.reset_engine()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "APP_TOKEN", TOKEN)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "WEEKLY_REPORT_AUTO", False)
    monkeypatch.setattr(config, "BACKUP_AUTO", False)
    monkeypatch.setattr(config, "FOOD_GROUPS_AUTO", False)
    monkeypatch.setattr(config, "AUTO_DOWNLOAD", False)
    db.reset_engine(f"sqlite:///{tmp_path / 'test.db'}")
    from app.main import app
    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {TOKEN}"
        yield c
    db.reset_engine()
