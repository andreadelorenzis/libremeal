"""Water (#28) and the weight history with progress (#27)."""
import json
from datetime import date, datetime, timedelta

import pytest

from app import config, weight
from app.agent.types import ToolCall, Turn
from app.food import llm, model

from .test_food_model import Scripted


def today():
    return datetime.now(config.LOCAL_TZ).date()


# ---------- water ----------

def test_water_day_total_undo_and_goal(client):
    d = today().isoformat()
    a = client.post("/api/water", json={"ml": 250}).json()
    client.post("/api/water", json={"ml": 500})
    day = client.get(f"/api/water?date={d}").json()
    assert day["total_ml"] == 750 and day["goal_ml"] == 2000 and len(day["entries"]) == 2
    assert client.delete(f"/api/water/{a['id']}").json()["ok"]                      # undo
    assert client.get("/api/water").json()["total_ml"] == 500
    assert client.delete("/api/water/999").status_code == 404
    client.put("/api/prefs", json={"water_goal_ml": 500})
    stats = client.get("/api/water/daily?days=7").json()
    assert stats["goal_ml"] == 500 and stats["days_at_goal"] == 1 and stats["average_ml"] == 500
    assert client.post("/api/water", json={"ml": 0}).status_code == 422


def test_water_counts_in_the_local_day_across_midnight(client):
    y = today() - timedelta(days=1)
    client.post("/api/water", json={"ml": 300, "at": f"{y}T23:50"})                  # local time, 22:50 UTC
    client.post("/api/water", json={"ml": 200, "at": f"{today()}T00:10"})
    assert client.get(f"/api/water?date={y}").json()["total_ml"] == 300
    assert client.get(f"/api/water?date={today()}").json()["total_ml"] == 200


def test_water_in_the_csv_export(client):
    client.post("/api/water", json={"ml": 330, "at": f"{today()}T10:00"})
    csv = client.get("/api/meals/export.csv").text
    assert any(line.split(",")[4] == "water" and line.split(",")[6] == "330" for line in csv.splitlines())


def test_analysis_returns_water_as_water(monkeypatch):
    monkeypatch.setattr("app.food.llm.search_catalog", lambda s, q: [])
    monkeypatch.setattr("app.food.llm._fill_fiber", lambda foods: 0)
    monkeypatch.setattr("app.food.llm.search_foods", lambda q, top_k=3: ([], []))
    water = {"ref_id": "", "source": "water", "kind": "water", "name": "Acqua", "brand": "", "amount": 1.5,
             "unit": "l", "amount_g": 1500, "estimated_amount": False, "food_group": "",
             **{f"base_{m}_100g": 1 for m in ("calories", "protein", "carbs", "fat", "fiber")},
             **{f"final_{m}": 1 for m in ("calories", "protein", "carbs", "fat", "fiber")}}
    p = Scripted(Turn(text=json.dumps({"foods": [{**water, "amount": 1500, "unit": "ml"}]})))
    monkeypatch.setattr(model, "provider", lambda: p)
    foods = llm.analyze_meal("1,5 litri d'acqua oggi", lambda *a, **k: None)
    assert foods[0]["kind"] == "water" and foods[0]["amount"] == 1500 and foods[0]["unit"] == "ml"
    assert foods[0]["source"] == "water" and foods[0]["base_calories_100g"] == 0 and foods[0]["final_calories"] == 0
    assert "WATER" in llm.SYSTEM_INSTRUCTION


# ---------- weight ----------

def test_moving_average_and_weekly_rate_on_a_known_series():
    start = date(2026, 1, 1)
    series = [(start + timedelta(days=i), 80 - 0.1 * i) for i in range(28)]           # −0.7 kg a week
    avg = weight.moving_average(series)
    assert avg[0] == 80 and avg[6] == pytest.approx(79.7)                            # mean of days 0-6
    rate = weight.weekly_rate(series)
    assert rate["kg_per_week"] == pytest.approx(-0.7) and rate["pct_per_week"] == pytest.approx(-0.7 / 77.3 * 100, abs=0.01)
    assert weight.weekly_rate(series[:3]) is None


def test_log_edit_delete_one_entry_per_day(client):
    d1, d2 = (today() - timedelta(days=10)).isoformat(), (today() - timedelta(days=3)).isoformat()
    client.put(f"/api/weight/{d1}", json={"value": 80})
    client.put(f"/api/weight/{d2}", json={"value": 79, "waist_cm": 84})
    client.put(f"/api/weight/{d2}", json={"value": 78.6, "waist_cm": 83.5})        # same day: replaced
    h = client.get("/api/weight").json()
    assert [(e["day"], e["value"]) for e in h["entries"]] == [(d1, 80), (d2, 78.6)]
    assert h["entries"][1]["waist_cm"] == 83.5 and h["latest"] == 78.6 and h["rate"]["kg_per_week"] < 0
    assert client.get("/api/weight?days=5").json()["entries"][0]["day"] == d2
    assert client.get("/api/profile").json()["weight_kg"] == 78.6                    # the Settings shortcut sees it
    assert client.delete(f"/api/weight/{d2}").json()["ok"]
    assert client.delete(f"/api/weight/{d2}").status_code == 404
    future = (today() + timedelta(days=1)).isoformat()
    assert client.put(f"/api/weight/{future}", json={"value": 70}).status_code == 400
    assert h["target_range_pct"] == [-0.25, 0.25]                                    # healthy diet


def test_progress_weeks_with_kcal_and_weight(client):
    client.put("/api/food/goals", json={"goal": "cut", "calories": 1800})
    client.post("/api/meals", json={"eaten_at": f"{today()}T13:00", "items": [
        {"name": "Pasta", "amount": 100, "unit": "g", "amount_g": 100, "base_calories_100g": 360}]})
    client.put(f"/api/weight/{today()}", json={"value": 70})
    p = client.get("/api/weight/progress?weeks=4").json()
    cur = p["weeks"][-1]
    assert len(p["weeks"]) == 4 and cur["current"] and cur["kcal"] == 360 and cur["target_kcal"] == 1800
    assert cur["weight"] == 70 and p["weeks"][0]["kcal"] is None
