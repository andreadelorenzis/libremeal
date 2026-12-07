"""Weekly nutrition report: one call to the model with the week's data, no agent."""
import json
from datetime import datetime, timedelta

from app import config, report
from app.agent.types import Turn
from app.food import model

from .test_food import fake_item


def last_week():
    return report.monday(datetime.now(config.LOCAL_TZ).date()) - timedelta(days=7)


class FakeModel:
    schema_with_tools = True

    def __init__(self, *texts):
        self.texts, self.calls = list(texts), []

    def complete(self, system, messages, tools, schema=None):
        self.calls.append({"system": system, "prompt": messages[-1].text, "tools": tools})
        return Turn(text=self.texts.pop(0), usage={"input": 10, "output": 5})


def test_due_week_only_after_monday_6am():
    tz = config.LOCAL_TZ
    monday = report.monday(datetime.now(tz).date())
    assert report.due_week(datetime.combine(monday, datetime.min.time(), tz) + timedelta(hours=5)) is None
    assert report.due_week(datetime.combine(monday, datetime.min.time(), tz) + timedelta(hours=7)) == monday - timedelta(days=7)


def test_report_sends_the_week_data_in_one_call(client, monkeypatch):
    fake = FakeModel("## In short\nGood week.")
    monkeypatch.setattr(model, "provider", lambda: fake)
    monkeypatch.setattr(model, "problem", lambda: None)
    week = last_week()
    eaten = datetime.combine(week + timedelta(days=2), datetime.min.time()) + timedelta(hours=12)
    client.post("/api/meals", json={"eaten_at": eaten.isoformat(), "meal_type": "pranzo", "items": [
        fake_item(), fake_item(kind="supplement", name="Omega 3", source="catalog", ref_id="catalog:1", unit="capsule",
                               amount=2, amount_g=2)]})
    client.put("/api/profile", json={"weight_kg": 72.5})
    r = client.post(f"/api/nutrition/reports/generate?week_start={week}")
    assert r.status_code == 200, r.text
    assert r.json()["content"] == "## In short\nGood week." and r.json()["usage"] == {"input": 10, "output": 5}
    call = fake.calls[0]
    assert call["tools"] == [] and "in English" in call["system"]
    data = json.loads(call["prompt"].split("```json\n")[1].split("\n```")[0])
    assert data["week"]["from"] == week.isoformat() and len(data["days"]) == 7
    assert sum(d["meals"] for d in data["days"]) == 1 and data["goals"]["weight_kg"] == 72.5
    assert data["most_eaten_foods"][0]["name"] == "Banana"
    assert data["supplements"] == [{"name": "Omega 3", "days_taken": 1, "days": [(week + timedelta(days=2)).isoformat()]}]
    assert client.get("/api/nutrition/reports").json()["reports"][0]["week_start"] == week.isoformat()
    # the language of Settings is the language of the report
    client.put("/api/language", json={"language": "it"})
    fake.texts.append("## In breve\nBene.")
    client.post(f"/api/nutrition/reports/generate?week_start={week}&force=true")
    assert "in Italian" in fake.calls[-1]["system"]
    assert client.get("/api/nutrition/reports/latest").json()["report"]["content"] == "## In breve\nBene."


def test_report_only_with_meals_and_once(client, monkeypatch):
    fake = FakeModel("Report")
    monkeypatch.setattr(model, "provider", lambda: fake)
    monkeypatch.setattr(model, "problem", lambda: None)
    now = datetime.now(config.LOCAL_TZ)
    monday_noon = datetime.combine(report.monday(now.date()), datetime.min.time(), now.tzinfo) + timedelta(hours=12)
    assert report.maybe_generate(monday_noon) is None                               # no meals: no report
    eaten = datetime.combine(last_week() + timedelta(days=2), datetime.min.time()) + timedelta(hours=8)
    client.post("/api/meals", json={"eaten_at": eaten.isoformat(), "items": [fake_item()]})
    assert report.maybe_generate(monday_noon)["content"] == "Report"
    assert report.maybe_generate(monday_noon) is None and len(fake.calls) == 1


def test_week_not_over_is_refused(client):
    this_monday = report.monday(datetime.now(config.LOCAL_TZ).date())
    assert client.post(f"/api/nutrition/reports/generate?week_start={this_monday}").status_code == 400


def test_report_headings_are_written_in_the_user_language(client):
    """Small models did not always translate the headings: the prompt carries them already translated."""
    assert "## In short" in report.system_prompt() and "## Next week" in report.system_prompt()
    assert client.put("/api/language", json={"language": "it"}).status_code == 200
    it = report.system_prompt()
    assert "## In breve" in it and "## La prossima settimana" in it and "## In short" not in it
