"""Meals model through the assistant's providers: tool loop, JSON answer, errors, voice. No network."""
import json

import httpx
import pytest

from app import config
from app.agent.providers.anthropic import AnthropicProvider
from app.agent.providers.openai_compat import OpenAICompatProvider
from app.agent.types import Msg, ProviderError, ToolCall, Turn
from app.food import llm, model

BANANA_ROW = {"id": "123", "source": "db", "kind": "food", "name": "Banana", "brand": "",
              "calories_100g": 89.0, "protein_100g": 1.1, "carbs_100g": 22.8, "fat_100g": 0.3, "fiber_100g": 2.6}


def logged(**kw):
    item = {"ref_id": "123", "source": "db", "kind": "food", "name": "Banana", "brand": "", "amount": 1, "unit": "pz",
            "amount_g": 118, "estimated_amount": True, "food_group": "frutta",
            **{f"base_{m}_100g": 1 for m in ("calories", "protein", "carbs", "fat", "fiber")},
            **{f"final_{m}": 1 for m in ("calories", "protein", "carbs", "fat", "fiber")}}
    item.update(kw)
    return item


class Scripted:
    """Provider that replies with the given turns and records the calls."""

    def __init__(self, *turns, schema_with_tools=True):
        self.turns, self.calls, self.schema_with_tools = list(turns), [], schema_with_tools

    def complete(self, system, messages, tools, schema=None):
        self.calls.append({"messages": list(messages), "tools": [t.name for t in tools], "schema": schema})
        return self.turns.pop(0)


@pytest.fixture()
def fake(monkeypatch):
    monkeypatch.setattr("app.food.llm.search_foods", lambda q, top_k=3: ([BANANA_ROW], []))
    monkeypatch.setattr("app.food.llm.search_catalog", lambda s, q: [])
    monkeypatch.setattr("app.food.estimates.fill", lambda foods: 0)

    def use(*turns, **kw):
        p = Scripted(*turns, **kw)
        monkeypatch.setattr(model, "provider", lambda: p)
        return p
    return use


def test_tool_call_then_json_answer(fake):
    p = fake(Turn(tool_calls=[ToolCall(id="c1", name="search_food_db", args={"food_name": "banana"})]),
             Turn(text="```json\n" + json.dumps({"foods": [logged(base_calories_100g=50)]}) + "\n```"))
    steps = []
    foods = llm.analyze_meal("una banana", lambda icon, text, level="info": steps.append(text))
    assert foods[0]["ref_id"] == "123" and foods[0]["base_calories_100g"] == 89.0     # values from the DB row
    assert foods[0]["final_calories"] == pytest.approx(105.02)
    tool_msg = p.calls[1]["messages"][-1]
    assert tool_msg.role == "tool" and tool_msg.result["results"][0]["id"] == "123"
    assert p.calls[0]["tools"] == ["search_food_db"] and p.calls[0]["schema"]["properties"]["foods"]
    assert any("Searching “banana”" in s for s in steps)


def test_text_without_json_forces_the_final_answer_without_tools(fake):
    p = fake(Turn(tool_calls=[ToolCall(id="c1", name="search_food_db", args={"food_name": "banana"})]),
             Turn(text="Ecco fatto, una banana."),
             Turn(text=json.dumps({"foods": [logged()]})), schema_with_tools=False)
    steps = []
    foods = llm.analyze_meal("una banana", lambda icon, text, level="info": steps.append(text))
    assert [f["name"] for f in foods] == ["Banana"]
    assert "Writing the result" in steps                      # the expected way to finish for this provider:
    assert not any("did not finish" in s for s in steps)      # no "did not finish" warning
    assert p.calls[0]["schema"] is None                       # with tools the schema goes only where it is handled
    assert p.calls[2]["tools"] == [] and p.calls[2]["schema"] and p.calls[2]["messages"][-1].text == llm.FINALIZE


def test_a_food_not_in_the_database_is_kept_as_an_estimate(fake):
    fake(Turn(tool_calls=[ToolCall(id="c1", name="search_food_db", args={"food_name": "merluzzo al vapore"})]),
         Turn(text="Fatto."),
         Turn(text=json.dumps({"foods": [logged(), logged(ref_id="", source="ai", name="Merluzzo al vapore", brand="",
                                                          base_calories_100g=90)]})), schema_with_tools=False)
    foods = llm.analyze_meal("una banana e merluzzo al vapore", lambda *a, **k: None)
    assert [(f["name"], f["source"]) for f in foods] == [("Banana", "db"), ("Merluzzo al vapore", "ai")]
    assert foods[1]["ref_id"] is None and foods[1]["base_calories_100g"] == 90
    # the last request must not forbid the foods that no result matches
    assert "EVERY food" in llm.FINALIZE and "ONLY" not in llm.FINALIZE and "NOT FOUND" in llm.SYSTEM_INSTRUCTION


def test_answer_in_words_before_searching_gets_one_reminder(fake):
    # e.g. Claude Code asking what an unclear word means instead of searching
    p = fake(Turn(text="What do you mean by “farro feta dopo”?"),
             Turn(tool_calls=[ToolCall(id="c1", name="search_food_db", args={"food_name": "banana"})]),
             Turn(text=json.dumps({"foods": [logged()]})), schema_with_tools=False)
    steps = []
    foods = llm.analyze_meal("a banana", lambda icon, text, level="info": steps.append(text))
    assert [f["name"] for f in foods] == ["Banana"]
    assert p.calls[1]["messages"][-1].text == llm.SEARCH_FIRST and p.calls[1]["tools"] == ["search_food_db"]
    assert any("without searching" in s for s in steps)


def test_no_foods_is_an_error_with_the_model_words(fake):
    fake(Turn(text="I don't understand what you ate."), Turn(text="Still unclear."),
         Turn(text=json.dumps({"foods": []})), schema_with_tools=False)
    with pytest.raises(RuntimeError, match="no foods: “Still unclear.”"):
        llm.analyze_meal("hmm", lambda *a, **k: None)


def test_unavailable_model_stops_the_analysis(fake, monkeypatch):
    class Down:
        schema_with_tools = False

        def complete(self, *a, **k):
            raise ProviderError("qwen: server non raggiungibile", status=None)
    monkeypatch.setattr(model, "provider", lambda: Down())
    with pytest.raises(llm.ModelUnavailable, match="cannot be reached"):
        llm.analyze_meal("una banana", lambda *a, **k: None)


def test_food_model_from_registry(tmp_path, monkeypatch):
    path = tmp_path / "models.json"
    path.write_text(json.dumps([{"id": "gemini", "label": "Gemini", "provider": "gemini", "model": "g"},
                                {"id": "qwen", "label": "Qwen locale", "provider": "openai_compat",
                                 "model": "qwen3-vl:8b", "base_url": "http://ollama:11434/v1"}]), encoding="utf-8")
    monkeypatch.setattr(config, "MODELS_FILE", path)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    assert model.entry().id == "qwen"                         # nothing chosen: the first available model
    monkeypatch.setattr(config, "MODEL_ID", "gemini")
    assert model.problem() is not None                        # Gemini without the key
    monkeypatch.setattr(config, "MODEL_ID", "qwen")
    assert model.problem() is None and model.label() == "qwen3-vl:8b"
    monkeypatch.setattr(config, "MODEL_ID", "nessuno")
    assert "models.json" in model.problem()


def test_providers_send_the_schema():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        if "anthropic" in str(request.url):
            return httpx.Response(200, json={"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
    schema = {"type": "object", "properties": {"items": {"type": "array", "items": {
        "type": "object", "properties": {"i": {"type": "integer"}}}}}}
    OpenAICompatProvider(model="qwen", base_url="http://ollama/v1", transport=httpx.MockTransport(handler)) \
        .complete("s", [Msg(role="user", text="x")], [], schema=schema)
    AnthropicProvider(model="claude-sonnet-5-5", api_key="k", transport=httpx.MockTransport(handler),
                      output_config={"effort": "low"}).complete("s", [Msg(role="user", text="x")], [], schema=schema)
    assert seen[0]["response_format"]["json_schema"]["schema"] == schema
    fmt = seen[1]["output_config"]
    assert fmt["effort"] == "low" and fmt["format"]["type"] == "json_schema"
    assert fmt["format"]["schema"]["additionalProperties"] is False
    assert fmt["format"]["schema"]["properties"]["items"]["items"]["additionalProperties"] is False


def test_transcription_on_openai_compatible_server(monkeypatch):
    monkeypatch.setattr(config, "TRANSCRIBE_BASE_URL", "http://whisper:8000/v1")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"text": " 100 g di pasta "})
    assert model._transcribe_openai(b"audio", "audio/webm", transport=httpx.MockTransport(handler)) == "100 g di pasta"
    assert str(seen[0].url) == "http://whisper:8000/v1/audio/transcriptions"
    assert b'name="model"' in seen[0].content and b"faster-whisper" in seen[0].content
    assert model.transcription_problem() is None
    monkeypatch.setattr(config, "TRANSCRIBE_BASE_URL", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    assert "TRANSCRIBE_BASE_URL" in model.transcription_problem()


def test_photo_is_described_by_gemini_with_the_note(client, monkeypatch):
    monkeypatch.setattr(config, "MODEL_ID", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr("app.food.db_ready", lambda: True)
    files = {"file": ("pasto.jpg", b"\xff\xd8jpeg", "image/jpeg")}
    assert client.post("/api/food/photo", files=files).status_code == 503        # no Gemini key
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake")
    seen = []

    def gemini(data, mime, prompt, entry=None):
        seen.append((data, mime, prompt))
        return "ieri sera 150 g di pizza margherita,\n 1 birra"
    monkeypatch.setattr(model, "_gemini_media", gemini)
    r = client.post("/api/food/photo", files=files, data={"note": "ieri sera"})
    assert r.json() == {"text": "ieri sera 150 g di pizza margherita, 1 birra", "barcodes": [], "products": []}
    assert seen[0][:2] == (b"\xff\xd8jpeg", "image/jpeg") and '"ieri sera"' in seen[0][2]
    client.post("/api/food/photo", files=files)
    assert "nota" not in seen[1][2]
    bad = client.post("/api/food/photo", files={"file": ("a.txt", b"ciao", "text/plain")})
    assert bad.status_code == 415
