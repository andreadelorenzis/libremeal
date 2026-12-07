"""Records the analysis that the landing page demo replays: the real pipeline (meal split, database searches,
grounding, nutrition math) with a scripted model in place of the AI. Runs inside a LibreMeal container that has the
food database:

    docker exec -i -w /srv libremeal-demo python - < scripts/demo/analysis.py > site/demo/analysis.json

The model's choices (which result, how many grams) are fixed below; every number comes from the database.
"""
import json
import sys
import time
from datetime import datetime

from app.agent.types import ToolCall, Turn
from app.food import day, llm, model

QUERY = "pizza margherita last night, oats with a banana and milk this morning"
NOW = datetime(2026, 12, 7, 13, 40)          # the demo's frozen clock (site/demo/mock.js)
LABEL = model.label()                        # the default model, as Settings shows it

SPLIT = {"meals": [
    {"meal_type": "cena", "day": "2026-12-06", "time": "", "text": "pizza margherita"},
    {"meal_type": "colazione", "day": "2026-12-07", "time": "", "text": "oats with a banana and milk"},
]}
# meal text -> [(search, chosen id, amount, unit, grams, estimated)]
PLAN = {
    "pizza margherita": [("pizza margherita", "8002330009618", 330, "g", 330, True)],
    "oats with a banana and milk": [("oat flakes", "8595564516316", 50, "g", 50, True),
                                    ("banana", "01129441", 1, "pz", 120, True),
                                    ("semi-skimmed milk", "5000436589457", 200, "ml", 200, True)],
}
GROUPS = {"pizza margherita": "cereali_raffinati", "oat flakes": "cereali_integrali", "banana": "frutta", "semi-skimmed milk": "latticini"}


def ask_json(prompt, out, system=""):
    time.sleep(0.9)
    if out.__name__ == "_Split":
        return SPLIT
    return {"items": []}                      # fiber estimate: the DB values stay as they are


def complete(system, messages, tools, out=None):
    time.sleep(1.1)
    text = messages[0].text
    plan = PLAN[text]
    if tools and not any(m.role == "tool" for m in messages):
        return Turn(tool_calls=[ToolCall(id=f"c{i}", name="search_food_db", args={"food_name": p[0]})
                                for i, p in enumerate(plan)])
    results = {m.tool_call_id: m.result.get("results", []) for m in messages if m.role == "tool"}
    foods = []
    for i, (search, ref, amount, unit, grams, est) in enumerate(plan):
        rows = results[f"c{i}"]
        row = next((r for r in rows if r["id"] == ref), rows[0])      # the search may rank differently over time
        print(f"{search}: {row['id']} {row['name']} · {row.get('brand')}", file=sys.stderr)
        foods.append({"ref_id": ref, "source": row["source"], "kind": "food", "name": row["name"], "brand": row.get("brand") or "",
                      "amount": amount, "unit": unit, "amount_g": grams, "estimated_amount": est,
                      "food_group": GROUPS[search],
                      **{f"base_{m}_100g": row.get(f"{m}_100g") or 0 for m in llm.MACROS},
                      **{f"final_{m}": round((row.get(f"{m}_100g") or 0) * grams / 100, 2) for m in llm.MACROS}})
    return Turn(text=json.dumps({"foods": foods}))


OUT, sys.stdout = sys.stdout, sys.stderr      # the app logs to stdout: keep it for the JSON only
model.ask_json = ask_json
model.complete = complete
model.label = lambda: LABEL

steps = []
t0 = time.monotonic()


def emit(icon, text, level="info"):
    steps.append({"icon": icon, "text": text, "level": level, "t": round(time.monotonic() - t0, 2)})


meals = day.plan_meals(QUERY, emit, now=NOW)
json.dump({"query": QUERY, "steps": steps, "result": {"meals": meals, "t": round(time.monotonic() - t0, 2)}},
          OUT, ensure_ascii=False, indent=1)
