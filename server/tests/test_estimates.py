"""AI estimates of missing nutrients: part of every meal analysis, apart from the declared values, never remembered."""
from sqlmodel import Session, select

from app import db
from app.food import estimates
from app.models import MealItem

from .test_food import fake_item
from .test_mcp import mcp, tool  # noqa: F401  (fixture)
from .test_nutrients import item, log, ndb, week  # noqa: F401  (fixture)

ALL = {k: 1 for k in estimates.NUTRIENTS}


def test_every_analysis_estimates_what_is_not_declared(client, ndb, monkeypatch):  # noqa: F811
    asked = []

    def ask(foods):
        asked.append(foods)
        return {f["i"]: {**ALL, "salt": 2, "vitamin_c": 10, "fiber_100g": 3} for f in foods}
    monkeypatch.setattr(estimates, "ask", ask)

    def analysis():
        foods = [fake_item(name="Pane", ref_id="8000000000017", base_fiber_100g=0), fake_item(name="Lasagne", source="ai", ref_id=None),
                 fake_item(name="Creatina", kind="supplement"), fake_item(name="Acqua", kind="water")]
        assert estimates.fill(foods) == 2
        return foods
    bread, lasagne, creatine, water = analysis()
    assert [f["name"] for f in asked[0]] == ["Pane", "Lasagne"] and "salt" in asked[0][0]["declared"]
    assert "salt" not in bread["est_nutrients"] and bread["est_nutrients"]["vitamin_c"] == 10
    assert bread["base_fiber_100g"] == 3 and lasagne["est_nutrients"]["salt"] == 2
    assert "est_nutrients" not in creatine and "est_nutrients" not in water
    analysis()
    assert len(asked) == 2                                            # asked again: nothing is remembered


def test_logged_estimates_stay_apart(client, ndb):  # noqa: F811
    log(client, item(est_nutrients={**ALL, "salt": 9}), item("Lasagne", None, source="ai", est_nutrients={**ALL, "salt": 2}),
        item("Lasagne", None, source="ai"))
    d, rows = week(client)
    salt = rows["salt"]
    assert (salt["total"], salt["known"]) == (2.5, 1)                 # the label of the bread wins over its estimate
    assert (salt["estimated"], salt["guessed"]) == (4, 1)
    assert salt["sources"][0] == {"name": "Lasagne", "amount": 0, "estimated": 4}
    assert d["to_estimate"] == 1                                      # logged by hand: no estimate, and none is made up


def test_the_label_replaces_an_estimate(client, ndb):  # noqa: F811
    it = log(client, item("Lasagne", None, est_nutrients=ALL))["items"][0]
    client.patch(f"/api/meal-items/{it['id']}", json={"base_nutrients": {"salt": 3}})
    salt = week(client)[1]["salt"]
    assert salt["total"] == 6 and salt["estimated"] is None


def test_an_assistant_estimates_the_foods_it_logs(client, ndb, mcp):  # noqa: F811
    c = client.post("/api/food/catalog", json={"name": "Lasagne", "kind": "food", "calories_100g": 150}).json()
    out, err = tool(mcp, "log_foods", items=[{"ref_id": f"catalog:{c['id']}", "grams": 200,
                                              "estimated_nutrients": {**ALL, "salt": 1.5}}], meal_type="lunch", when="2026-12-02T13:00")
    assert not err, out
    assert client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True}).json()["status"] == "approved"
    with Session(db.get_engine()) as s:
        assert s.exec(select(MealItem)).one().est_nutrients["salt"] == 1.5


def test_impossible_values_are_dropped():
    v = estimates.clean({"salt": 500, "sugars": 40, "vitamin_c": 0, "iron": -1, "gold": 3, "zinc": True}, carbs=10, fat=5)
    assert v == {"sugars": 10, "vitamin_c": 0}


def test_kitchen_salt_has_nothing_to_estimate(client, ndb):  # noqa: F811
    client.post("/api/food/kitchen-salt", json={"meal_type": "cena", "day": "2026-12-02", "amount": 2})
    assert week(client)[0]["to_estimate"] == 0


def test_estimates_from_an_mcp_client(client, ndb, mcp):  # noqa: F811
    log(client, item("Lasagne", None, source="ai", base_carbs_100g=15))
    out, err = tool(mcp, "foods_to_estimate", start="2026-12-01", end="2026-12-05")
    assert not err and out["foods"][0]["key"] == "lasagne|" and len(out["foods"][0]["missing"]) == 25
    assert tool(mcp, "save_nutrient_estimates", foods=[{"key": "x", "values": ALL}])[1]
    out, err = tool(mcp, "save_nutrient_estimates", foods=[{"key": "lasagne|", "values": ALL}])
    assert not err
    with Session(db.get_engine()) as s:
        assert s.exec(select(MealItem)).one().est_nutrients is None   # a proposal, until approved
    assert client.post(f"/api/proposals/{out['proposal_id']}", json={"approve": True}).json()["status"] == "approved"
    with Session(db.get_engine()) as s:
        assert s.exec(select(MealItem)).one().est_nutrients["salt"] == 1
