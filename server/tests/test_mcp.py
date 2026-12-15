"""MCP server (#23): read tools, write tools as proposals approved in the app, token."""
import json
from datetime import datetime

import pytest

from app import config, proposals
from app.mcp_tools import TOOLS

from .conftest import TOKEN
from .test_barcodes import local_db  # noqa: F401  (fixture)

HEADERS = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/json, text/event-stream"}
INIT = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}


@pytest.fixture()
def mcp(client):
    n = iter(range(1, 10000))

    def call(method, params=None, headers=HEADERS):
        body = {"jsonrpc": "2.0", "id": next(n), "method": method}
        if params is not None:
            body["params"] = params
        return client.post("/mcp", json=body, headers=headers)
    return call


def tool(mcp, name, /, **args):
    r = mcp("tools/call", {"name": name, "arguments": args}).json()["result"]
    text = r["content"][0]["text"]
    return (text if r.get("isError") else json.loads(text)), bool(r.get("isError"))


def today():
    return datetime.now(config.LOCAL_TZ).date().isoformat()


def test_initialize_and_list_tools(mcp):
    r = mcp("initialize", INIT)
    assert r.status_code == 200, r.text
    assert r.json()["result"]["serverInfo"]["name"] == "libremeal"
    assert "proposal" in r.json()["result"]["instructions"]
    tools = {t["name"]: t for t in mcp("tools/list").json()["result"]["tools"]}
    assert set(tools) == set(TOOLS)
    assert tools["list_meals"]["annotations"]["readOnlyHint"] is True
    assert tools["log_foods"]["annotations"]["readOnlyHint"] is False and "PROPOSAL" in tools["log_foods"]["description"]
    assert tools["log_foods"]["inputSchema"]["properties"]["meal_type"]["enum"][0] == "breakfast"


def test_token_always_required(client, mcp):
    assert mcp("initialize", INIT, headers={**HEADERS, "Authorization": ""}).status_code == 401
    bad = {**HEADERS, "Authorization": "Bearer wrong"}
    assert mcp("initialize", INIT, headers=bad).status_code == 401


def test_read_tools(client, mcp):
    client.post("/api/meals", json={"eaten_at": f"{today()}T13:00", "meal_type": "pranzo", "items": [
        {"name": "Pasta", "amount": 80, "unit": "g", "amount_g": 80, "base_calories_100g": 360}]})
    meals, err = tool(mcp, "list_meals")
    assert not err and meals["meals"][0]["meal_type"] == "lunch" and meals["meals"][0]["items"][0]["calories"] == 288
    totals, _ = tool(mcp, "daily_totals", days=2)
    assert totals["days"][-1]["calories"] == 288 and "targets" in totals
    assert tool(mcp, "now")[0]["timezone"] == "Europe/Rome"
    bad, err = tool(mcp, "daily_totals", days=999)
    assert err and "Invalid arguments" in bad
    assert tool(mcp, "nope")[1]


def test_proposal_logs_nothing_until_approved(client, mcp, local_db):  # noqa: F811
    found, _ = tool(mcp, "search_food", query="pizza margherita")
    pizza = next(r for r in found["results"] if r["id"] == "8002330009618")
    out, err = tool(mcp, "log_foods", meal_type="dinner", items=[{"ref_id": pizza["id"], "grams": 300}])
    assert not err and out["status"] == "pending" and "Pizza Margherita" in out["details"][0]
    assert client.get("/api/meals").json()["meals"] == []                       # nothing written
    pending = client.get("/api/proposals").json()["proposals"]
    assert [p["id"] for p in pending] == [out["proposal_id"]]
    done = client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True}).json()
    assert done["status"] == "approved"
    meal = client.get("/api/meals").json()["meals"][0]
    assert meal["meal_type"] == "cena" and meal["source"] == "mcp" and meal["items"][0]["calories"] == 750
    assert client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True}).status_code == 400


def test_reject_failed_and_limit(client, mcp, monkeypatch):
    out, _ = tool(mcp, "log_water", ml=500)
    assert client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": False}).json()["status"] == "rejected"
    assert client.get("/api/water").json()["total_ml"] == 0
    client.post("/api/meals", json={"eaten_at": f"{today()}T08:00", "items": [{"name": "Pane", "amount": 50, "amount_g": 50}]})
    meal = client.get("/api/meals").json()["meals"][0]
    out, _ = tool(mcp, "delete_meal", meal_id=meal["id"])
    client.delete(f"/api/meals/{meal['id']}")                                   # deleted meanwhile in the app
    failed = client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True}).json()
    assert failed["status"] == "failed" and failed["result"]["error"]
    assert tool(mcp, "delete_meal", meal_id=999)[1]                             # preview checks the id
    monkeypatch.setattr(proposals, "MAX_PENDING", 1)
    tool(mcp, "log_weight", kg=70)
    msg, err = tool(mcp, "log_weight", kg=71)
    assert err and "already waiting" in msg


def test_weight_and_saved_meal_proposals(client, mcp):
    out, _ = tool(mcp, "log_weight", kg=72.5)
    client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True})
    assert client.get("/api/weight").json()["latest"] == 72.5
    sm = client.post("/api/food/saved", json={"name": "Colazione solita", "items": [
        {"name": "Yogurt", "amount": 150, "unit": "g", "amount_g": 150, "base_calories_100g": 60}]}).json()
    out, err = tool(mcp, "log_saved_meal", saved_meal_id=sm["id"], meal_type="breakfast", factor=2)
    assert not err and "×2" in out["title"]
    client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True})
    item = client.get("/api/meals").json()["meals"][0]["items"][0]
    assert item["amount"] == 300 and item["calories"] == 180


def test_save_meal_proposal(client, mcp, local_db):  # noqa: F811
    out, err = tool(mcp, "save_meal", name="Pizza del venerdì", meal_type="dinner",
                    items=[{"ref_id": "8002330009618", "grams": 300}])
    assert not err and "Pizza Margherita" in out["details"][0]
    assert client.get("/api/food/saved").json()["meals"] == []                  # nothing written
    client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True})
    sm = client.get("/api/food/saved").json()["meals"][0]
    assert (sm["name"], sm["meal_type"], sm["totals"]["calories"]) == ("Pizza del venerdì", "cena", 750)
    assert client.get("/api/meals").json()["meals"] == []                       # saved, not logged
    assert tool(mcp, "save_meal", name="pizza del VENERDÌ", items=[{"ref_id": "8002330009618"}])[1]   # same name
    assert tool(mcp, "save_meal", name="Vuoto")[1]                              # neither items nor meal_id

    client.post("/api/meals", json={"eaten_at": f"{today()}T13:00", "meal_type": "pranzo", "items": [
        {"name": "Pasta", "amount": 80, "unit": "g", "amount_g": 80, "base_calories_100g": 360}]})
    meal = client.get("/api/meals").json()["meals"][0]
    out, err = tool(mcp, "save_meal", name="Pasta", meal_id=meal["id"])
    assert not err
    client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True})
    sm = next(m for m in client.get("/api/food/saved").json()["meals"] if m["name"] == "Pasta")
    assert sm["meal_type"] == "pranzo" and sm["totals"]["calories"] == 288


def test_meal_text_needs_the_analysis(client, mcp, monkeypatch):
    monkeypatch.setattr("app.food.enabled", lambda: False)
    msg, err = tool(mcp, "log_meal_text", text="pasta al pomodoro")
    assert err and "log_foods" in msg
    monkeypatch.setattr("app.food.enabled", lambda: True)
    foods = [{"kind": "food", "source": "db", "ref_id": "1", "name": "Banana", "brand": "", "amount": 1, "unit": "pz",
              "amount_g": 118, "estimated_amount": True, "food_group": "frutta", "base_calories_100g": 89,
              "base_protein_100g": 1, "base_carbs_100g": 23, "base_fat_100g": 0, "base_fiber_100g": 2.6},
             {"kind": "water", "name": "Acqua", "amount": 500, "unit": "ml", "amount_g": 500}]
    monkeypatch.setattr("app.food.day.plan_meals", lambda text, emit, now=None: [
        {"meal_type": "spuntino pomeriggio", "eaten_at": f"{today()}T16:30", "text": text, "foods": foods}])
    out, err = tool(mcp, "log_meal_text", text="una banana e mezzo litro d'acqua")
    assert not err and "Banana" in out["details"][0] and "500 ml" in out["details"][0]
    client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True})
    assert client.get("/api/meals").json()["meals"][0]["items"][0]["name"] == "Banana"
    assert client.get("/api/water").json()["total_ml"] == 500
