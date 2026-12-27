"""AI estimates of what a food does not declare: fiber, salt, vitamins and minerals (food/nutrients.py).

They are part of the meal analysis, like the calories of a food that is not in the database: every analysis ends with
one call that fills in what is missing for its foods. Nothing is estimated outside of a request to the AI: a food logged
by hand or by barcode keeps only its declared values. An MCP client gives its own estimates with the foods it logs, or
later for the meals already there (save_nutrient_estimates).

Declared values always win and estimates never mix with them: an item keeps its estimates apart (est_nutrients) and
every total gives the two separately.
"""
import json
from datetime import date

from pydantic import BaseModel, Field, create_model
from sqlmodel import Session, select

from ..models import MealItem
from .nutrients import NUTRIENTS

UNITS = ", ".join(f"{k} ({n.unit})" for k, n in NUTRIENTS.items())


def food_key(ref_id: str | None, name: str, brand: str | None = None) -> str:
    """The same food in every meal: its id in the database or in My foods, else name and brand."""
    return str(ref_id) if ref_id else f"{' '.join(name.split()).casefold()}|{(brand or '').strip().casefold()}"


def key_of(item) -> str:
    return food_key(item.ref_id, item.name, item.brand)


def clean(values: dict | None, carbs: float | None = None, fat: float | None = None) -> dict:
    """Known keys with a plausible value. Unlike in the sources, 0 is an answer: oil has no vitamin C."""
    out = {}
    for k, n in NUTRIENTS.items():
        v = (values or {}).get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= n.cap:
            out[k] = float(f"{v:.3g}")
    for part, whole in (("sugars", carbs), ("saturated_fat", fat)):       # a part cannot be more than the whole
        if part in out and whole is not None:
            out[part] = min(out[part], round(whole, 2))
    return out


def of_item(item) -> dict:
    """The estimates that count: only for what is not declared."""
    declared = item.base_nutrients or {}
    return {k: v for k, v in (item.est_nutrients or {}).items() if k in NUTRIENTS and k not in declared}


def missing_keys(item) -> list[str]:
    have = {**(item.base_nutrients or {}), **(item.est_nutrients or {})}
    return [k for k in NUTRIENTS if k not in have]


# ---------- in the meal analysis ----------

_Food = create_model("_Food", i=(int, ...),
                     fiber_100g=(float | None, Field(None, description="Dietary fiber in g; 0 if the food has none")),
                     **{k: (float | None, None) for k in NUTRIENTS})


class _Foods(BaseModel):
    foods: list[_Food]


_PROMPT = """Estimate the nutrients of each food per 100 g of the food as described, the way a dietitian would from food
composition tables (USDA, CREA) of the closest plain food or dish. Foods can be in any language; use the name, the brand,
the macros and the declared values to understand what each food is.

Units: fiber_100g (g), {units}. salt is sodium x 2.5, added salt included when the product normally has it.
Give every value except the declared ones, 0 when the food has none (meat, fish, eggs, milk, cheese and oils have no
fiber). Count vitamins and minerals added to a product only when such products are normally fortified. Do not round up to
be generous: use the typical value.

Foods (JSON):
{foods}"""


def ask(foods: list[dict]) -> dict[int, dict]:
    """{index: values per 100 g} from the model, in one call without tools."""
    from . import model
    out = model.ask_json(_PROMPT.format(units=UNITS, foods=json.dumps(foods, ensure_ascii=False)), _Foods)
    return {x["i"]: x for x in out.get("foods", []) if isinstance(x, dict) and "i" in x}


def fill(foods: list[dict]) -> int:
    """Adds est_nutrients to the foods of an analysis, and the fiber where the database has 0 (there it can mean "not on
    the label"). If the model fails the meal keeps its declared values. Returns how many foods got something."""
    from ..db import get_engine
    from . import nutrients
    todo = []
    with Session(get_engine()) as s:
        for n, f in enumerate(foods):
            if f.get("kind") in ("supplement", "water") or not (f.get("amount_g") or 0) > 0:
                continue
            declared = nutrients.resolve(s, f.get("ref_id")) or {}
            fiber = f.get("source") == "db" and not f.get("base_fiber_100g")
            if fiber or len(declared) < len(NUTRIENTS):
                todo.append((n, f, declared, fiber))
    if not todo:
        return 0
    try:
        got = ask([{"i": n, "name": f.get("name"), "brand": f.get("brand") or "",
                    **{f"{m}_100g": f.get(f"base_{m}_100g") or 0 for m in ("calories", "protein", "carbs", "fat")},
                    "declared": {**declared, **({} if fiber else {"fiber_100g": f.get("base_fiber_100g") or 0})}}
                   for n, f, declared, fiber in todo])
    except Exception as e:
        print(f"[food] nutrient estimate failed: {e}", flush=True)
        return 0
    done = 0
    for n, f, declared, fiber in todo:
        x = got.get(n) or {}
        est = {k: v for k, v in clean(x, f.get("base_carbs_100g"), f.get("base_fat_100g")).items() if k not in declared}
        f["est_nutrients"] = est or None
        done += bool(est) | (fiber and _fiber(f, x.get("fiber_100g")))
    return done


def _fiber(f: dict, v) -> bool:
    if not isinstance(v, (int, float)) or v <= 0:
        return False
    # physical cap: protein + carbs + fat + fiber do not exceed 100 g, and never above 50 g
    room = 100 - sum(f.get(f"base_{m}_100g") or 0 for m in ("protein", "carbs", "fat"))
    v = round(min(float(v), 50.0, max(room, 0.0)), 1)
    if v <= 0:
        return False
    f["base_fiber_100g"] = v
    f["final_fiber"] = round(v * f["amount_g"] / 100, 2)
    return True


# ---------- meals already logged, from an MCP client ----------

def todo(session: Session, start: date | None = None, end: date | None = None) -> list[MealItem]:
    """One logged item for each food with neither a declared value nor an estimate for some nutrient."""
    from .service import load_meals
    _, by_meal = load_meals(session, start, end)
    out: dict[str, MealItem] = {}
    for items in by_meal.values():
        for i in items:
            if i.kind == "food" and missing_keys(i):
                out.setdefault(key_of(i), i)
    return list(out.values())


def store(session: Session, foods: dict[str, dict]) -> None:
    """Writes the estimates ({key: values}) on the logged meals that have those foods and lack the values."""
    for it in session.exec(select(MealItem).where(MealItem.kind == "food")).all():
        if (values := foods.get(key_of(it))) and missing_keys(it):
            it.est_nutrients = {**values, **(it.est_nutrients or {})}
            session.add(it)
    session.commit()


def describe(item: MealItem) -> dict:
    return {"name": item.name, "brand": item.brand or "", "kcal_100g": item.base_calories_100g,
            "protein_100g": item.base_protein_100g, "carbs_100g": item.base_carbs_100g, "fat_100g": item.base_fat_100g,
            "fiber_100g": item.base_fiber_100g, "declared": item.base_nutrients or {}}
