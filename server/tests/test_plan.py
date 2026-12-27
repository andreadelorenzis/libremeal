"""Meal plan: one MCP proposal for the week, totals, shopping list with prices, log as planned."""
from datetime import timedelta

import pytest

from app import config
from app.food import plan
from app.food.day import now_local

from .test_barcodes import local_db  # noqa: F401  (fixture)
from .test_mcp import mcp, tool  # noqa: F401  (fixture)

MON = plan.monday(now_local().date()) + timedelta(days=7)          # next week: every day is in the future
RICE = {"name": "Riso", "calories_100g": 350, "protein_100g": 7, "carbs_100g": 78, "food_group": "cereali_raffinati"}
EGGS = {"name": "Uova", "calories_100g": 140, "protein_100g": 12, "fat_100g": 10, "food_group": "uova", "grams": 110, "pieces": 2}


def day(n):
    return (MON + timedelta(days=n)).isoformat()


def meals():
    return [{"day": day(0), "meal_type": "lunch", "name": "Riso e uova", "notes": "Bolli il riso.", "foods": [
                {**RICE, "grams": 100, "price_per_kg": 2}, {**EGGS, "price_per_kg": 5}]},
            {"day": day(2), "meal_type": "dinner", "name": "Riso", "foods": [{**RICE, "grams": 200}]}]


@pytest.fixture()
def planned(client, mcp):  # noqa: F811
    out, err = tool(mcp, "save_meal_plan", meals=meals())
    assert not err, out
    return client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True}).json()


def week(client, d=MON):
    return client.get(f"/api/plan?date={d}").json()


def shop(client, **kw):
    s = client.get("/api/plan/shopping", params={"date": day(0), **kw}).json()
    return s, {x["name"]: x for x in s["items"]}


def test_check_saves_nothing(client, mcp):  # noqa: F811
    out, err = tool(mcp, "check_meal_plan", meals=meals())
    assert not err and [d["calories"] for d in out["days"]] == [504, 700]
    assert out["days"][0]["cost"] == 0.75 and out["days"][0]["percent_of_target"]["calories"] == 25
    assert out["foods_without_price"] == []
    assert client.get("/api/proposals").json()["proposals"] == []


def test_proposal_is_seen_whole_then_approved(client, mcp):  # noqa: F811
    out, _ = tool(mcp, "save_meal_plan", meals=meals())
    w = week(client)
    assert not any(d["meals"] for d in w["days"])
    p = w["proposal"]
    assert p["id"] == out["proposal_id"] and p["days"][0]["meals"][0]["name"] == "Riso e uova"
    assert p["days"][0]["totals"]["cost"] == 0.75                     # with the proposed prices
    assert week(client, MON - timedelta(days=7))["proposal"] is None
    client.post(f"/api/proposals/{p['id']}", json={"approve": True})
    w = week(client)
    assert w["proposal"] is None and w["days"][2]["totals"]["calories"] == 700
    assert client.get("/api/meals").json()["meals"] == []             # planned, not logged


def test_a_new_plan_keeps_the_other_meals(client, mcp, planned):  # noqa: F811
    out, _ = tool(mcp, "save_meal_plan", meals=[{"day": day(0), "meal_type": "lunch", "name": "Altro", "foods": [{**RICE, "grams": 50}]}])
    p = week(client)["proposal"]
    assert [m["name"] for d in p["days"] for m in d["meals"]] == ["Altro", "Riso"]
    client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True})
    assert [m["name"] for d in week(client)["days"] for m in d["meals"]] == ["Altro", "Riso"]


def test_wrong_plans_are_explained(client, mcp):  # noqa: F811
    m = meals()
    assert "ref_id" in tool(mcp, "save_meal_plan", meals=[{**m[0], "foods": [{"name": "Boh", "grams": 10}]}])[0]
    assert "Two meals" in tool(mcp, "save_meal_plan", meals=[m[0], m[0]])[0]
    assert "past" in tool(mcp, "save_meal_plan", meals=[{**m[0], "day": "2020-01-01"}])[0]


def test_foods_of_the_database_have_their_values(client, mcp, local_db):  # noqa: F811
    m = {"day": day(0), "meal_type": "dinner", "name": "Pizza", "foods": [{"ref_id": "8002330009618", "name": "Pizza", "grams": 300}]}
    out, err = tool(mcp, "check_meal_plan", meals=[m])
    assert not err and out["days"][0]["calories"] > 300 and out["foods_without_price"] == ["Pizza"]


def test_shopping_list(client, planned):
    s, x = shop(client)
    assert (x["Riso"]["grams"], x["Riso"]["cost"], x["Riso"]["section"]) == (300, 0.6, "grains")
    assert x["Riso"]["pieces"] is None and x["Uova"]["pieces"] == 2 and x["Uova"]["section"] == "dairy_eggs"
    assert s["cost"] == 1.15 and s["unpriced"] == 0
    assert shop(client, first=day(1))[1].keys() == {"Riso"}
    client.put("/api/plan/shopping", json={"week": day(3), "key": x["Riso"]["key"], "checked": True})
    assert shop(client)[1]["Riso"]["checked"] and not shop(client)[1]["Uova"]["checked"]


def test_corrected_price_wins_over_later_plans(client, mcp, planned):  # noqa: F811
    key = shop(client)[1]["Riso"]["key"]
    assert client.put("/api/plan/prices", json={"key": key, "per_kg": 3}).status_code == 200
    out, _ = tool(mcp, "save_meal_plan", meals=meals())               # still says 2 per kg
    client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True})
    assert shop(client)[1]["Riso"]["per_kg"] == 3
    rice = next(p for p in tool(mcp, "food_prices")[0]["prices"] if p["name"] == "Riso")
    assert rice["source"] == "user" and rice["price_per_kg"] == 3
    client.put("/api/plan/prices", json={"key": key, "per_kg": None})
    assert shop(client)[1]["Riso"]["cost"] is None and shop(client)[0]["unpriced"] == 1


def test_log_as_planned(client):
    today = now_local().date().isoformat()
    item = {"name": "Riso", "amount": 100, "unit": "g", "amount_g": 100, "base_calories_100g": 350}
    pid = client.put("/api/plan/meals", json={"day": today, "meal_type": "pranzo", "name": "Riso", "items": [item]}).json()["id"]
    r = client.post(f"/api/plan/meals/{pid}/log", json={}).json()
    assert r["meal"]["totals"]["calories"] == 350 and r["meal"]["meal_type"] == "pranzo"
    m = next(m for d in week(client, today)["days"] for m in d["meals"])
    assert m["logged"] is True and client.post(f"/api/plan/meals/{pid}/log", json={}).status_code == 400
    client.delete(f"/api/meals/{r['meal']['id']}")                    # deleted from the diary: can be logged again
    assert client.post(f"/api/plan/meals/{pid}/log", json={}).status_code == 200


def test_future_meals_cannot_be_logged(client, planned):
    pid = week(client)["days"][0]["meals"][0]["id"]
    assert client.post(f"/api/plan/meals/{pid}/log", json={}).status_code == 400
    assert client.delete(f"/api/plan/meals/{pid}").status_code == 200 and not week(client)["days"][0]["meals"]


def test_copy_to_the_next_week(client, planned):
    item = {"name": "Mela", "amount": 100, "unit": "g", "amount_g": 100}
    client.put("/api/plan/meals", json={"day": day(7), "meal_type": "pranzo", "name": "Già qui", "items": [item]})
    assert client.post("/api/plan/copy", json={"week": day(4)}).json() == {"copied": 1, "week": day(7)}
    names = [m["name"] for d in week(client, MON + timedelta(days=7))["days"] for m in d["meals"]]
    assert names == ["Già qui", "Riso"]


def test_writing_needs_the_token(client, monkeypatch):
    monkeypatch.setattr(config, "NO_TOKEN_ON_LAN", False)
    client.headers.pop("Authorization")
    assert client.put("/api/plan/prices", json={"key": "x", "per_kg": 1}).status_code == 401
