"""Salt, sugars, vitamins...: only declared values, copied from nutrients.db to the logged foods."""
import gzip
import sqlite3
from datetime import date

import pytest
from sqlmodel import Session, select

from app import config, db
from app.food import nutrients, stats
from app.models import MealItem

FOODS = {"8000000000017": {"salt": 1.25, "sugars": 3, "saturated_fat": 0.5, "calcium": 120},
         "0071": {"salt": 0.1}, "71": {"salt": 9}, "173944": {"salt": 0.0025, "vitamin_c": 8.7}}


def build(path, foods=FOODS):
    con = sqlite3.connect(path)
    con.executescript(nutrients.SCHEMA)
    con.executemany("INSERT INTO nutrients VALUES (?, ?)", [(nutrients.db_key(k), nutrients.pack(v)) for k, v in foods.items()])
    con.commit()
    con.close()
    return path


@pytest.fixture()
def ndb(client):
    return build(config.nutrients_db_path())


def item(name="Pane", ref_id="8000000000017", g=200, **kw):
    return {"name": name, "ref_id": ref_id, "amount": g, "unit": "g", "amount_g": g, "base_calories_100g": 250,
            "food_group": "altro", **kw}


def log(client, *items, at="2026-12-02T13:00", meal="pranzo"):
    r = client.post("/api/meals", json={"eaten_at": at, "meal_type": meal, "items": list(items)})
    assert r.status_code == 200, r.text
    return r.json()


def week(client, day="2026-12-02", period="week"):
    d = client.get(f"/api/food/stats/nutrients?period={period}&date={day}").json()
    return d, {r["key"]: r for r in d["rows"]}


def test_pack_roundtrip():
    v = {"salt": 0.75, "sugars": 0, "calcium": 120, "vitamin_b12": 0.38, "potassium": 1234}
    assert nutrients.unpack(nutrients.pack(v)) == v
    assert nutrients.pack({"salt": 0.75, "calcium": 120}) == "S.75a120"
    assert nutrients.unpack(nutrients.pack({"vitamin_b1": 0.00004}))["vitamin_b1"] == pytest.approx(0.00004)
    assert len({n.code for n in nutrients.NUTRIENTS.values()}) == len(nutrients.NUTRIENTS)


def test_zero_is_a_value_only_on_every_label():
    assert nutrients.plausible("salt", 0) == 0
    assert nutrients.plausible("vitamin_c", 0) is None              # "not on the label" in the source
    assert nutrients.plausible("vitamin_c", 60000) is None          # 60 g instead of 60 mg
    assert nutrients.plausible("salt", None) is None


def test_ids_keep_their_zeros(ndb):
    assert nutrients.lookup("0071") == {"salt": 0.1}
    assert nutrients.lookup("71") == {"salt": 9}
    assert nutrients.lookup("nope") == {} and nutrients.lookup(None) == {}


def test_logged_food_gets_declared_values_only(client, ndb):
    m = log(client, item(), item("Piatto stimato", None, source="ai"))
    assert m["items"][0]["base_nutrients"] == FOODS["8000000000017"]
    assert m["items"][1]["base_nutrients"] == {}                    # nothing is guessed
    d, rows = week(client)
    assert d["foods"] == 2 and d["logged_days"] == 1 and len(rows["salt"]["days"]) == 7
    assert rows["salt"]["total"] == 2.5 and rows["salt"]["known"] == 1
    assert rows["calcium"]["total"] == 240
    assert rows["vitamin_c"]["total"] is None and rows["vitamin_c"]["known"] == 0


def test_averages_limits_and_sources(client, ndb):
    log(client, item(g=600))                                          # 7.5 g of salt
    log(client, item(g=100), item("Mela", "173944", 100), at="2026-12-03T13:00")
    d, rows = week(client)
    salt = rows["salt"]
    assert d["from"] == "2026-11-30" and d["to"] == "2026-12-06"
    assert salt["average"] == pytest.approx(8.75 / 2, abs=0.01) and salt["days_over"] == 1
    assert salt["days"][:4] == [None, None, 7.5, 1.25]
    assert salt["sources"][0] == {"name": "Pane", "amount": 8.75, "estimated": 0}
    assert rows["vitamin_c"]["days_over"] is None
    assert week(client, period="day")[1]["salt"]["total"] == 7.5
    assert len(week(client, period="month")[1]["salt"]["days"]) == 31


def test_other_foods_are_grouped(client, ndb):
    log(client, *[item(f"Pane {i}", g=100 + i) for i in range(8)])
    salt = week(client)[1]["salt"]
    assert len(salt["sources"]) == 5 and salt["others"]["foods"] == 3
    assert sum(s["amount"] for s in salt["sources"]) + salt["others"]["amount"] == pytest.approx(salt["total"], abs=0.05)


def test_kitchen_salt(client, ndb):
    r = client.post("/api/food/kitchen-salt", json={"meal_type": "cena", "day": "2026-12-02", "amount": 2})
    assert r.status_code == 200 and r.json()["meal"]["items"][0]["calories"] == 0
    assert week(client)[1]["salt"]["total"] == 2
    assert client.post("/api/food/kitchen-salt", json={"meal_type": "cena", "amount": 500}).status_code == 400


def test_correct_from_the_label(client, ndb):
    it = log(client, item())["items"][0]
    r = client.patch(f"/api/meal-items/{it['id']}", json={"base_nutrients": {"salt": 2, "calcium": None}})
    assert r.json()["items"][0]["base_nutrients"] == {"salt": 2}
    r = client.patch(f"/api/meal-items/{it['id']}", json={"amount": 100})       # other changes leave them alone
    assert r.json()["items"][0]["base_nutrients"] == {"salt": 2}
    for bad in ({"salt": 200}, {"salt": -1}, {"gold": 1}):
        assert client.patch(f"/api/meal-items/{it['id']}", json={"base_nutrients": bad}).status_code == 422


def test_my_foods_and_saved_meals_keep_them(client, ndb):
    it = log(client, item())["items"][0]
    client.patch(f"/api/meal-items/{it['id']}", json={"base_nutrients": {"salt": 2}})
    c = client.post(f"/api/meals/items/{it['id']}/to-catalog", json={"name": "Il mio pane"}).json()
    assert c["nutrients_100g"] == {"salt": 2}
    m = client.post(f"/api/food/catalog/{c['id']}/apply", json={"meal_type": "cena", "day": "2026-12-04"}).json()["meal"]
    assert m["items"][0]["base_nutrients"] == {"salt": 2}
    s = client.post(f"/api/meals/{it['meal_id'] if 'meal_id' in it else 1}/save-as", json={"name": "Pranzo"}).json()
    m = client.post(f"/api/food/saved/{s['id']}/apply", json={"meal_type": "cena", "day": "2026-12-05"}).json()["meal"]
    assert m["items"][0]["base_nutrients"] == {"salt": 2}


def test_my_food_without_values_uses_its_product(client, ndb):
    c = client.post("/api/food/catalog", json={"name": "Pane", "kind": "food", "ref_id": "8000000000017"}).json()
    m = client.post(f"/api/food/catalog/{c['id']}/apply", json={"meal_type": "cena", "amount": 100}).json()["meal"]
    assert m["items"][0]["base_nutrients"]["salt"] == 1.25


def test_meals_logged_before_the_database(client):
    log(client, item())
    log(client, item(base_nutrients={"salt": 3}), at="2026-12-03T13:00")
    with Session(db.get_engine()) as s:
        assert s.exec(select(MealItem)).first().base_nutrients is None         # not looked up yet
        d = stats.nutrient_totals(s, "week", date(2026, 12, 2))
        assert d["ready"] is False
        build(config.nutrients_db_path())
        assert nutrients.backfill(s) == 1 and nutrients.backfill(s) == 0
        assert [i.base_nutrients["salt"] for i in s.exec(select(MealItem).order_by(MealItem.id))] == [1.25, 3]


def test_old_database_gets_the_column(tmp_path):
    con = sqlite3.connect(tmp_path / "old.db")
    con.execute("CREATE TABLE mealitem (id INTEGER PRIMARY KEY, meal_id INTEGER, name TEXT, amount FLOAT, ref_id TEXT)")
    con.execute("INSERT INTO mealitem VALUES (1, 1, 'Pane', 100, '1')")
    con.commit()
    con.close()
    db.reset_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with Session(db.get_engine()) as s:
        assert s.get(MealItem, 1).base_nutrients is None


def test_install_checks_the_pack(client, tmp_path):
    good, bad = tmp_path / "g.gz", tmp_path / "b.gz"
    good.write_bytes(gzip.compress(build(tmp_path / "n.db").read_bytes()))
    bad.write_bytes(gzip.compress(build(tmp_path / "e.db", {}).read_bytes()))
    with pytest.raises(RuntimeError):
        nutrients.install(bad)
    assert not nutrients.ready()
    nutrients.install(good)
    assert nutrients.lookup("0071") == {"salt": 0.1}


def test_csv_has_a_column_each(client, ndb):
    log(client, item(), item("Stimato", None))
    head, a, b = client.get("/api/meals/export.csv").text.strip().splitlines()
    cols = head.lstrip("\ufeff").split(",")
    i = cols.index("salt (g)")
    assert a.split(",")[i] == "2.5" and b.split(",")[i] == ""
    assert len(cols) == len(a.split(",")) == len(b.split(","))


def test_mcp_tool(client, ndb):
    from app.mcp_tools import TOOLS
    log(client, item())
    t = TOOLS["nutrient_totals"]
    with Session(db.get_engine()) as s:
        out = t.run(s, t.validate({"period": "week", "day": "2026-12-02"}))
    assert next(r for r in out["rows"] if r["key"] == "salt")["total"] == 2.5
