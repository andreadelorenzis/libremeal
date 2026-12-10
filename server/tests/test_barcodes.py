"""Barcodes: typed in the bar (#16), read in meal photos (#19), product photos and saved barcodes in My foods (#21)."""
import io
import json

import httpx
import numpy as np
import pytest
import zxingcpp
from PIL import Image
from sqlmodel import Session

from app import config, prefs
from app.agent.types import ToolCall, Turn
from app.db import get_engine
from app.food import barcodes, images, llm, model, search

from .fooddb_helpers import FOODS, FakeEncoder, build_foods_db
from .test_food_model import Scripted, logged

PIZZA = {"id": "8002330009618", "name": "Pizza Margherita", "brand": "Esselunga", "kcal": 250, "p": 10, "c": 30, "f": 9,
         "scans": 20}
UPC = {"id": "0012345678905", "name": "Peanut butter", "brand": "Acme", "kcal": 590, "p": 25, "c": 20, "f": 50, "scans": 5}
UNKNOWN = "4006381333931"


@pytest.fixture()
def local_db(tmp_path, monkeypatch):
    path = build_foods_db(tmp_path / "foods.db", FOODS + [PIZZA, UPC])
    monkeypatch.setattr(config, "FOOD_DB_PATH", str(path))
    monkeypatch.setattr(search, "get_encoder", lambda model=None: FakeEncoder())
    search._meta_cache.clear()
    search._local.__dict__.clear()
    return path


def photo_with(*codes) -> bytes:
    """A JPEG with the EAN-13 codes side by side, as a phone photo of packages would be."""
    bars = [np.array(zxingcpp.create_barcode(c, zxingcpp.BarcodeFormat.EAN13).to_image(scale=3)) for c in codes]
    h = max(b.shape[0] for b in bars)
    row = np.hstack([np.pad(b, ((0, h - b.shape[0]), (40, 40)), constant_values=255) for b in bars])
    buf = io.BytesIO()
    Image.fromarray(np.pad(row, 30, constant_values=255)).save(buf, "JPEG")
    return buf.getvalue()


# ---------- #16: exact lookup ----------

def test_lookup_by_barcode(local_db):
    assert search.food_by_barcode("8002330009618")["name"] == "Pizza Margherita"
    row = search.food_by_barcode("012345678905")                         # UPC-A, stored with a leading 0
    assert row["id"] == "0012345678905" and row["source"] == "db" and row["calories_100g"] == 590.0
    assert set(row) == {"id", "name", "brand", "serving_size_g", "calories_100g", "protein_100g", "carbs_100g",
                        "fat_100g", "fiber_100g", "score", "source", "kind"}
    assert search.food_by_barcode(UNKNOWN) is None
    assert search.food_by_barcode("12345") is None and search.barcode_candidates("abc") == []


def test_endpoint_needs_no_ai_model(client, local_db, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "MODEL_ID", "")
    assert client.get("/api/config").json()["food_db_ready"] is True
    assert client.get("/api/food/foods/8002330009618").json()["brand"] == "Esselunga"
    assert client.get(f"/api/food/foods/{UNKNOWN}").status_code == 404
    assert client.get("/api/food/foods/12ab").status_code == 400


# ---------- #19: barcodes in meal photos ----------

def test_read_two_barcodes_in_a_photo():
    assert barcodes.read_barcodes(photo_with("8002330009618", UNKNOWN)) == ["8002330009618", UNKNOWN]
    assert barcodes.read_barcodes(b"\xff\xd8not a jpeg") == []
    assert barcodes.upce_to_upca("04252614") == "042100005264"


def test_photo_without_a_photo_model_returns_the_products(client, local_db, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "MODEL_ID", "")
    files = {"file": ("p.jpg", photo_with("8002330009618", UNKNOWN), "image/jpeg")}
    out = client.post("/api/food/photo", files=files).json()
    assert out["text"] == "" and [p["id"] for p in out["products"]] == ["8002330009618"]
    assert out["barcodes"] == [{"code": "8002330009618", "found": True, "name": "Pizza Margherita", "brand": "Esselunga"},
                               {"code": UNKNOWN, "found": False, "name": None, "brand": None}]
    # the meal photo becomes the product's picture until Open Food Facts gives one
    assert (config.DATA_DIR / "images" / "8002330009618.photo.jpg").exists()
    # no barcodes and no photo model: as before
    plain = {"file": ("p.jpg", photo_with(UNKNOWN), "image/jpeg")}
    assert client.post("/api/food/photo", files=plain).status_code == 503


def test_photo_model_gets_the_products_found(client, local_db, monkeypatch):
    monkeypatch.setattr(config, "MODEL_ID", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake")
    prompts = []
    monkeypatch.setattr(model, "_gemini_media", lambda data, mime, prompt, entry=None:
                        (prompts.append(prompt), "Esselunga Pizza Margherita [8002330009618] 300 g")[1])
    files = {"file": ("p.jpg", photo_with("8002330009618"), "image/jpeg")}
    out = client.post("/api/food/photo", files=files).json()
    assert out["text"] == "Esselunga Pizza Margherita [8002330009618] 300 g"
    assert "identified by barcode: Esselunga Pizza Margherita [8002330009618]" in prompts[0]


def test_analysis_searches_the_code_in_brackets(local_db, monkeypatch):
    monkeypatch.setattr("app.food.llm.search_catalog", lambda s, q: [])
    monkeypatch.setattr("app.food.llm._fill_fiber", lambda foods: 0)
    by_name = []
    monkeypatch.setattr("app.food.llm.search_foods", lambda q, top_k=3: (by_name.append(q), ([], []))[1])
    p = Scripted(Turn(tool_calls=[ToolCall(id="c1", name="search_food_db",
                                           args={"food_name": "pizza margherita", "barcode": "8002330009618"}),
                                  ToolCall(id="c2", name="search_food_db",
                                           args={"food_name": "pane", "barcode": UNKNOWN})]),
                 Turn(text=json.dumps({"foods": [logged(ref_id="8002330009618", name="Pizza Margherita",
                                                        brand="Esselunga", amount=300, unit="g", amount_g=300)]})))
    monkeypatch.setattr(model, "provider", lambda: p)
    steps = []
    foods = llm.analyze_meal("Pizza Margherita [8002330009618] 300 g, pane [4006381333931]",
                             lambda icon, text, level="info": steps.append(text))
    results = {m.tool_call_id: m.result["results"] for m in p.calls[1]["messages"] if m.role == "tool"}
    assert results["c1"][0]["id"] == "8002330009618" and len(results["c1"]) == 1
    assert by_name == ["pane"]                                       # unknown code: back to the name search
    assert foods[0]["ref_id"] == "8002330009618" and foods[0]["base_calories_100g"] == 250.0
    assert any("not in the food database" in s for s in steps)
    assert "barcode" in llm.SEARCH_TOOL.parameters["properties"]


# ---------- #21: barcodes of saved foods and product photos ----------

def test_saved_food_keeps_barcode_and_brand(client, local_db):
    meal = client.post("/api/meals", json={"eaten_at": "2026-12-01T13:00", "meal_type": "pranzo", "items": [
        {"source": "db", "ref_id": "8002330009618", "name": "Pizza Margherita", "brand": "Esselunga", "amount": 300,
         "unit": "g", "amount_g": 300, "base_calories_100g": 250}]}).json()
    item_id = meal["items"][0]["id"]
    saved = client.post(f"/api/meals/items/{item_id}/to-catalog", json={"name": "Pizza"}).json()
    assert saved["ref_id"] == "8002330009618" and saved["brand"] == "Esselunga"


def test_backfill_fills_old_catalog_foods(client, local_db):
    client.post("/api/meals", json={"eaten_at": "2026-12-01T13:00", "items": [
        {"source": "db", "ref_id": "8002330009618", "name": "Pizza Margherita", "brand": "Esselunga", "amount": 300,
         "unit": "g", "amount_g": 300}]})
    old = client.post("/api/food/catalog", json={"name": "pizza margherita", "kind": "food"}).json()
    assert old["ref_id"] is None
    from app.food.saved import backfill_catalog_refs
    with Session(get_engine()) as s:
        assert backfill_catalog_refs(s) == 1 and backfill_catalog_refs(s) == 0
    item = next(c for c in client.get("/api/food/catalog").json()["items"] if c["id"] == old["id"])
    assert item["ref_id"] == "8002330009618" and item["brand"] == "Esselunga"


class FakeOFF(httpx.BaseTransport):
    def __init__(self, image=True, down=False):
        self.image, self.down, self.requests = image, down, []

    def handle_request(self, request):
        self.requests.append(str(request.url))
        if self.down:
            raise httpx.ConnectError("offline")
        if "/api/v2/product/" in str(request.url):
            product = {"image_front_url": "https://images.openfoodfacts.org/x.jpg"} if self.image else {}
            return httpx.Response(200, json={"product": product})
        return httpx.Response(200, content=b"\xff\xd8jpeg", headers={"content-type": "image/jpeg"})


def test_image_fetched_once_then_served_from_disk(client, monkeypatch):
    off = FakeOFF()
    monkeypatch.setattr(images, "_transport", off)
    r = client.get("/api/food/images/8002330009618")
    assert r.status_code == 200 and r.content == b"\xff\xd8jpeg" and r.headers["x-image-source"] == "off"
    assert "8002330009618" in off.requests[0] and "LibreMeal" not in off.requests[0]
    assert client.get("/api/food/images/8002330009618").status_code == 200 and len(off.requests) == 2   # from disk
    assert (config.DATA_DIR / "images" / "8002330009618.jpg").exists()


def test_placeholder_when_off_has_none_or_is_down(client, monkeypatch):
    monkeypatch.setattr(images, "_transport", FakeOFF(image=False))
    assert client.get("/api/food/images/8002330009618").status_code == 404
    down = FakeOFF(down=True)
    monkeypatch.setattr(images, "_transport", down)
    assert client.get(f"/api/food/images/{UNKNOWN}").status_code == 404
    assert client.get("/api/food/images/8002330009618").status_code == 404 and len(down.requests) == 1  # not asked again
    assert client.get(f"/api/food/images/{UNKNOWN}").status_code == 404 and len(down.requests) == 2     # down: retried
    assert client.get("/api/food/images/notacode").status_code == 404


def test_setting_off_makes_no_request(client, monkeypatch):
    off = FakeOFF()
    monkeypatch.setattr(images, "_transport", off)
    assert client.get("/api/prefs").json()["product_images"] is True
    assert client.put("/api/prefs", json={"product_images": False}).json()["product_images"] is False
    assert client.get("/api/food/images/8002330009618").status_code == 404 and off.requests == []
    images.remember_photo("8002330009618", photo_with(UNKNOWN), "image/jpeg")         # the user's own photo
    r = client.get("/api/food/images/8002330009618")
    assert r.status_code == 200 and r.headers["x-image-source"] == "photo" and off.requests == []
    assert prefs.get("water_goal_ml") == 2000
