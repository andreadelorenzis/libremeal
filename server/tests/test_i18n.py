"""Language of the app: English by default, Italian from Settings; server messages and labels follow it."""
from datetime import date

from app.food import stats
from app.food.day import meal_name


def test_language_defaults_to_english_and_switches(client):
    assert client.get("/api/language").json()["language"] == "en"
    assert stats._label(date(2026, 10, 5), "week") == "5 Oct"
    assert meal_name("spuntino pomeriggio") == "afternoon snack"
    assert client.get("/api/food/groups").json()["groups"]["frutta"] == "Fruit"

    assert client.put("/api/language", json={"language": "it"}).json()["language"] == "it"
    assert client.get("/api/config").json()["language"] == "it"
    assert stats._label(date(2026, 10, 5), "week") == "5 ott"
    assert meal_name("spuntino pomeriggio") == "spuntino pomeriggio"
    assert client.get("/api/food/groups").json()["groups"]["frutta"] == "Frutta"
    assert "non trovato" in client.get("/api/food/saved/999").json()["detail"]


def test_unknown_language_is_refused(client):
    assert client.put("/api/language", json={"language": "fr"}).status_code == 400
    assert client.get("/api/language").json()["language"] == "en"
