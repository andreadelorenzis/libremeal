"""Tools of the MCP server (mcp_server.py): what an AI assistant (Claude Desktop, Claude Code, any MCP client) can
read and propose.

Read tools answer right away. Write tools never touch the diary: their preview computes what would happen (for a
meal described in words it runs the same analysis as the Log bar) and proposals.py saves it as a proposal, which the
user approves or rejects in the app. On approval exactly what the preview showed is applied.

Descriptions are in English; amounts in grams/ml/kcal, days and times local. Meal types are given in English and
stored in Italian as everywhere else in the app (food/day.py).
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session

from . import config, food, goals, water, weight
from .errors import ServiceError
from .food import day as meal_day
from .food import estimates, groups, saved, service
from .food.estimates import UNITS
from .i18n import tr
from .timeutil import local

MealType = Literal["breakfast", "morning snack", "lunch", "afternoon snack", "dinner", "evening snack"]
TO_IT = {en: it for it, en in meal_day.MEAL_EN.items()}
ITEM_KEYS = ("id", "name", "brand", "kind", "amount", "unit", "amount_g", "calories", "protein", "carbs", "fat", "fiber")


class ToolError(Exception):
    """Error returned to the client as text: it can correct the arguments and retry."""


@dataclass
class Preview:
    title: str
    details: list[str]
    frozen: dict                     # what apply() receives on approval


@dataclass
class Tool:
    name: str
    description: str
    input: type[BaseModel]
    kind: Literal["read", "write"]
    run: Callable | None = None      # read: (session, args) -> result
    preview: Callable | None = None  # write: (session, args) -> Preview
    apply: Callable | None = None    # write: (session, frozen) -> result

    def schema(self) -> dict:
        from .agent.schema import clean_schema
        return clean_schema(self.input.model_json_schema())

    def validate(self, args: dict) -> BaseModel:
        try:
            return self.input.model_validate(args or {})
        except ValidationError as e:
            errs = "; ".join(f"{'.'.join(map(str, x['loc'])) or 'args'}: {x['msg']}" for x in e.errors()[:5])
            raise ToolError(f"Invalid arguments: {errs}") from e


TOOLS: dict[str, Tool] = {}


def read(model: type[BaseModel]):
    def deco(fn):
        import inspect
        TOOLS[fn.__name__] = Tool(fn.__name__, inspect.cleandoc(fn.__doc__ or ""), model, "read", run=fn)
        return fn
    return deco


def write(model: type[BaseModel], apply: Callable):
    def deco(fn):
        import inspect
        TOOLS[fn.__name__] = Tool(fn.__name__, inspect.cleandoc(fn.__doc__ or ""), model, "write", preview=fn, apply=apply)
        return fn
    return deco


# ---------- helpers ----------

class NoArgs(BaseModel):
    pass


def _today() -> date:
    return datetime.now(config.LOCAL_TZ).date()


def _meal_out(m: dict) -> dict:
    return {"id": m["id"], "local_time": m.get("local_time"), "meal_type": meal_day.MEAL_EN.get(m.get("meal_type"), m.get("meal_type")),
            "items": [{k: i.get(k) for k in ITEM_KEYS if i.get(k) not in (None, "")} for i in m.get("items", [])],
            "totals": m.get("totals")}


def _kcal(i: dict) -> float:
    return (i.get("base_calories_100g") or 0) * (i.get("amount_g") or 0) / 100


def _item_line(i: dict) -> str:
    q = f"{i['amount']:g} {i['unit']}" + (f" (≈{i['amount_g']:.0f} g)" if i["unit"] not in ("g", "ml") and i.get("amount_g") else "")
    brand = f" · {i['brand']}" if i.get("brand") else ""
    return f"{i['name']}{brand}, {q}" + (f", {_kcal(i):.0f} kcal" if i.get("kind") != "supplement" else "")


def _where_line(meal_type_it: str, day_: date, time_: str | None) -> str:
    at = meal_day.meal_datetime(meal_type_it, day_, time_)
    return f"{meal_day.meal_name(meal_type_it)} {at:%d/%m %H:%M}"


class Where(BaseModel):
    meal_type: MealType
    day: date | None = Field(None, description="Local day, default today")
    time: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
                             description="HH:MM; default the typical time of the meal. If that day already has a "
                                         "meal of this type, the foods are added to it")

    def apply_in(self, **kw) -> saved.ApplyIn:
        return saved.ApplyIn(day=self.day or _today(), meal_type=TO_IT[self.meal_type], time=self.time, **kw)


# ---------- read ----------

@read(NoArgs)
def now(session: Session, a: NoArgs):
    """Current local date and time of the LibreMeal server, and its time zone."""
    t = datetime.now(config.LOCAL_TZ)
    return {"local_time": t.isoformat(timespec="minutes"), "weekday": t.strftime("%A"), "timezone": str(config.LOCAL_TZ)}


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=100, description="Food name and/or brand, no amounts")


@read(SearchIn)
def search_food(session: Session, a: SearchIn):
    """Search the user's own foods and supplements (source "catalog", preferred) and the food database (3 million
    products from Open Food Facts and USDA). Values per 100 g; "nutrients" has the declared salt, vitamins... Use the result's id as ref_id in log_foods."""
    from .food.catalog import search_catalog
    rows = search_catalog(session, a.query)
    if food.db_ready():
        from .food.search import search_foods
        from .food import nutrients
        rows += [{**r, "nutrients": nutrients.lookup(r["id"])} for r in search_foods(a.query, top_k=8)[0]]
    return {"results": [{k: v for k, v in r.items() if k not in ("score", "aliases")} for r in rows]}


class BarcodeIn(BaseModel):
    code: str = Field(description="EAN-13, EAN-8, UPC-A or UPC-E: 8 to 14 digits")


@read(BarcodeIn)
def lookup_barcode(session: Session, a: BarcodeIn):
    """The product with this barcode in the food database, or found=false."""
    if not food.db_ready():
        raise ToolError("The food database is not available yet")
    from .food.search import food_by_barcode
    row = food_by_barcode(a.code)
    return {"found": row is not None, "product": row}


class RangeIn(BaseModel):
    start: date | None = Field(None, description="First local day, default today")
    end: date | None = Field(None, description="Last local day included, default = start (at most 31 days)")


@read(RangeIn)
def list_meals(session: Session, a: RangeIn):
    """Meals logged in a range of days, with their foods (id, amount, grams, kcal, protein, carbs, fat, fiber) and
    totals. Item and meal ids are those to use in update_meal_item, delete_meal_item and delete_meal."""
    start = a.start or _today()
    end = min(a.end or start, start + timedelta(days=31))
    return {"meals": [_meal_out(m) for m in reversed(service.list_meals(session, start, end, 300))]}


class DaysIn(BaseModel):
    days: int = Field(7, ge=1, le=60, description="Days up to today")


@read(DaysIn)
def daily_totals(session: Session, a: DaysIn):
    """Each day's kcal, protein, carbs, fat and fiber against the daily targets (with %), plus the goals (goal:
    healthy, cut, maintain or bulk) and the latest weight. Days with meals=0 have nothing logged."""
    return goals.goal_progress(session, a.days)


class TrendsIn(BaseModel):
    period: Literal["week", "month"] = "week"
    n: int = Field(8, ge=2, le=36, description="How many periods; the last one is the current")


@read(TrendsIn)
def nutrition_trends(session: Session, a: TrendsIn):
    """Average kcal and macros per logged day, week by week or month by month, with kcal by meal type."""
    from .food import stats
    return stats.trends(session, a.period, a.n)


class NutrientsIn(BaseModel):
    period: Literal["day", "week", "month"] = "week"
    day: date | None = Field(None, description="A local day in the period, default today")


@read(NutrientsIn)
def nutrient_totals(session: Session, a: NutrientsIn):
    """Salt, sugars, saturated fat, vitamins and minerals of a day, week or month, with the daily reference (limit=true:
    not to be exceeded) and the foods that give the most. `total` is only what labels and USDA tables declare (`known` of
    `foods` logged foods); `estimated` is what an AI estimated for the others (`guessed` foods): always tell the user
    which part is an estimate. `to_estimate` foods have neither: see foods_to_estimate."""
    from .food import stats
    return stats.nutrient_totals(session, a.period, a.day)


class EstimableIn(RangeIn):
    limit: int = Field(40, ge=1, le=100)


@read(EstimableIn)
def foods_to_estimate(session: Session, a: EstimableIn):
    """Logged foods (default: the last 31 days) that do not declare some nutrients and have no estimate yet, with their
    values per 100 g and the `missing` ones. Estimate those from food composition tables and send them with
    save_nutrient_estimates. `units` has the unit of each nutrient."""
    from .food import nutrients
    end = a.end or _today()
    rows = estimates.todo(session, a.start or end - timedelta(days=30), end)
    return {"units": {k: n.unit for k, n in nutrients.NUTRIENTS.items()}, "total": len(rows),
            "foods": [{"key": estimates.key_of(i), **estimates.describe(i), "missing": estimates.missing_keys(i)}
                      for i in rows[:a.limit]]}


class WeeksIn(BaseModel):
    weeks: int = Field(4, ge=1, le=52)


@read(WeeksIn)
def diet_score(session: Session, a: WeeksIn):
    """Weekly diet score 0-100 (half healthy eating, half the user's goal) with its components. Weeks with too few
    logged days have no score."""
    from .food import score
    return score.weekly(session, a.weeks)


class TopIn(BaseModel):
    days: int = Field(30, ge=7, le=730)
    by: Literal["food", "meal"] = "food"


@read(TopIn)
def top_foods(session: Session, a: TopIn):
    """The foods (by="food") or whole meals (by="meal") eaten most often in the last days."""
    from .food import stats
    return stats.top(session, a.days, a.by, 15)


@read(NoArgs)
def my_foods(session: Session, a: NoArgs):
    """The user's own foods and supplements (My foods), with usual portion or fixed dose and values per 100 g, and
    the saved meals (My meals) with their foods. Ids for log_my_food and log_saved_meal."""
    return {"catalog": service.list_catalog(session),
            "saved_meals": [{"id": m["id"], "name": m["name"], "meal_type": meal_day.MEAL_EN.get(m.get("meal_type"), m.get("meal_type")),
                             "items": [_item_line(i) for i in m["items"]], "totals": m.get("totals")}
                            for m in saved.list_saved(session)]}


@read(DaysIn)
def water_intake(session: Session, a: DaysIn):
    """Water drunk per day (ml) against the daily goal, with the average and the days at goal."""
    return water.daily(session, a.days)


class WeightIn(BaseModel):
    days: int = Field(90, ge=7, le=3660)


@read(WeightIn)
def weight_history(session: Session, a: WeightIn):
    """Weigh-ins with the 7-day moving average, the weekly rate (kg and % per week over 4 weeks) and the rate range
    that fits the user's goal."""
    return weight.history(session, a.days)


# ---------- write (proposals) ----------

class MealTextIn(BaseModel):
    text: str = Field(min_length=3, max_length=2000,
                      description="What was eaten, as the user would type it in the Log bar, in their language: "
                                  "foods with amounts, and optionally when (e.g. 'yesterday dinner: pizza, a beer'). "
                                  "Several meals in one text are fine.")


def _apply_meals(session: Session, frozen: dict) -> dict:
    out = []
    for m in frozen["meals"]:
        for ml in m.get("water_ml", []):
            water.add(session, water.WaterIn(ml=ml, at=datetime.fromisoformat(m["eaten_at"]) if m.get("eaten_at") else None))
        if m["items"]:
            r = service.log_meal(session, service.MealIn(eaten_at=m.get("eaten_at"), meal_type=m["meal_type"],
                                                         raw_text=m.get("text", ""), source="mcp",
                                                         items=[service.MealItemIn(**i) for i in m["items"]]))
            out.append({"meal_id": r["meal"]["id"], "created": r["created"]})
    return {"meals": out}


_ITEM_FIELDS = ("kind", "source", "ref_id", "name", "brand", "amount", "unit", "amount_g", "estimated_amount",
                "food_group", *(f"base_{m}_100g" for m in service.MACROS), "base_nutrients", "est_nutrients")


@write(MealTextIn, _apply_meals)
def log_meal_text(session: Session, a: MealTextIn):
    """Analyze a meal description with LibreMeal's own analysis (food database search and nutrition values, as the
    Log bar does) and propose to log it. Prefer this to log_foods when the user describes a meal in words.
    The analysis can take up to a minute."""
    if not food.enabled():
        raise ToolError("Meal analysis is not set up in LibreMeal (no AI model or no food database): use search_food "
                        "and log_foods instead")
    meals = meal_day.plan_meals(a.text, lambda *_a, **_k: None)
    frozen, details = [], []
    for m in meals:
        water_ml = [round(f["amount"]) for f in m["foods"] if f.get("kind") == "water"]
        items = [{k: f.get(k) for k in _ITEM_FIELDS} for f in m["foods"] if f.get("kind") != "water"]
        frozen.append({"meal_type": m["meal_type"], "eaten_at": m["eaten_at"], "text": m.get("text", ""),
                       "items": items, "water_ml": water_ml})
        at = datetime.fromisoformat(m["eaten_at"])
        details.append(f"{meal_day.meal_name(m['meal_type'])} {at:%d/%m %H:%M}: "
                       + "; ".join([_item_line(i) for i in items] + [tr(f"water {ml} ml", f"acqua {ml} ml") for ml in water_ml]))
    if not any(m["items"] or m["water_ml"] for m in frozen):
        raise ToolError("No foods recognized in the text")
    title = tr(f"Log: «{a.text[:80]}»", f"Registra: «{a.text[:80]}»") if len(frozen) == 1 else \
        tr(f"Log {len(frozen)} meals: «{a.text[:60]}»", f"Registra {len(frozen)} pasti: «{a.text[:60]}»")
    return Preview(title, details, {"meals": frozen})


_ESTIMATES = ("Your estimate, per 100 g, of the nutrients that the search result does not have in `nutrients`, from food "
              "composition tables: give them all, 0 when the food has none. They are shown apart from the declared values. "
              f"Units: {UNITS}; salt is sodium x 2.5")


class FoodRef(BaseModel):
    ref_id: str = Field(description="The id of a search_food result: a barcode or FDC id, or 'catalog:<n>'")
    grams: float | None = Field(None, gt=0, le=5000, description="Grams (ml for drinks). For catalog items you can give "
                                                                 "`amount` in their unit instead")
    amount: float | None = Field(None, gt=0, le=100000, description="Catalog items: amount in their unit (e.g. 2 "
                                                                    "capsules); default the fixed dose")
    estimated_nutrients: dict[str, float] | None = Field(None, description=_ESTIMATES)


class LogFoodsIn(Where):
    items: list[FoodRef] = Field(min_length=1, max_length=30)


def _resolve(session: Session, ref: FoodRef) -> dict:
    item = _food_item(session, ref)
    if ref.estimated_nutrients and item["kind"] == "food":
        item["est_nutrients"] = estimates.clean(ref.estimated_nutrients, item["base_carbs_100g"], item["base_fat_100g"]) or None
    return item


def _food_item(session: Session, ref: FoodRef) -> dict:
    if ref.ref_id.startswith("catalog:"):
        c = service.get_catalog_item(session, int(ref.ref_id.split(":", 1)[1]))
        if ref.grams and (c.default_unit or "g") in ("g", "ml"):
            return saved.catalog_item_entry(c, ref.grams)
        return saved.catalog_item_entry(c, ref.amount)
    if not food.db_ready():
        raise ToolError("The food database is not available yet")
    from .food.search import food_by_id
    row = food_by_id(ref.ref_id)
    if row is None:
        raise ToolError(f"No food with id {ref.ref_id}: take ids from search_food")
    grams = ref.grams or row.get("serving_size_g") or 100
    return {"kind": "food", "source": "db", "ref_id": row["id"], "name": row["name"], "brand": row.get("brand"),
            "amount": grams, "unit": "g", "amount_g": grams, "estimated_amount": ref.grams is None, "food_group": "",
            **{f"base_{m}_100g": row.get(f"{m}_100g") or 0 for m in service.MACROS}}


def _apply_foods(session: Session, frozen: dict) -> dict:
    r = saved._log(session, frozen["items"], saved.ApplyIn(**frozen["where"]), frozen.get("text", ""), source="mcp")
    return {"meal_id": r["meal"]["id"], "created": r["created"]}


@write(LogFoodsIn, _apply_foods)
def log_foods(session: Session, a: LogFoodsIn):
    """Propose to log foods found with search_food, by id and grams, in a meal. No AI analysis: values come from
    the database or from My foods, so estimate the nutrients they do not have (estimated_nutrients)."""
    items = [_resolve(session, r) for r in a.items]
    where = a.apply_in()
    w = _where_line(where.meal_type, where.day, where.time)
    return Preview(tr(f"Log {len(items)} foods in {w}", f"Registra {len(items)} alimenti in {w}"),
                   [_item_line(i) for i in items], {"where": where.model_dump(mode="json"), "items": items})


class SavedIn(Where):
    saved_meal_id: int
    factor: float = Field(1.0, gt=0, le=10, description="Portion multiplier: 0.5 = half, 2 = double")


def _apply_saved(session: Session, frozen: dict) -> dict:
    r = saved.apply_saved(session, frozen["saved_meal_id"], saved.ApplyIn(**frozen["where"]))
    return {"meal_id": r["meal"]["id"], "created": r["created"]}


@write(SavedIn, _apply_saved)
def log_saved_meal(session: Session, a: SavedIn):
    """Propose to log one of the user's saved meals (ids from my_foods)."""
    sm = saved.get_saved(session, a.saved_meal_id)
    where = a.apply_in(factor=a.factor)
    items = saved.saved_items(session, a.saved_meal_id, a.factor)
    w, x = _where_line(where.meal_type, where.day, where.time), f" ×{a.factor:g}" if a.factor != 1 else ""
    return Preview(tr(f"Log «{sm['name']}»{x} in {w}", f"Registra «{sm['name']}»{x} in {w}"), [_item_line(i) for i in items],
                   {"saved_meal_id": a.saved_meal_id, "where": where.model_dump(mode="json")})


class SaveMealIn(BaseModel):
    name: str = Field(min_length=1, max_length=120, description="Name shown in My meals, in the user's language")
    meal_type: MealType | None = Field(None, description="Meal suggested when it is logged; with meal_id, default "
                                                         "that meal's type")
    items: list[FoodRef] | None = Field(None, min_length=1, max_length=30, description="The foods, as in log_foods. "
                                                                                       "Give items or meal_id")
    meal_id: int | None = Field(None, description="Copy the foods of this logged meal (id from list_meals)")


def _apply_save_meal(session: Session, frozen: dict) -> dict:
    return {"saved_meal_id": saved.create_saved(session, saved.SavedMealIn(**frozen))["id"]}


@write(SaveMealIn, _apply_save_meal)
def save_meal(session: Session, a: SaveMealIn):
    """Propose to add a meal to the saved meals (My meals), to log it again later with log_saved_meal or one tap.
    The foods come from search_food ids or from a meal already logged. It does not log the meal."""
    if (a.items is None) == (a.meal_id is None):
        raise ToolError("Give items or meal_id, one of the two")
    name = a.name.strip()
    if not name:
        raise ToolError("Give a name")
    if any(m["name"].strip().casefold() == name.casefold() for m in saved.list_saved(session)):
        raise ToolError(f"A saved meal named '{name}' already exists: choose another name")
    meal_type = TO_IT[a.meal_type] if a.meal_type else None
    if a.items is not None:
        items = [_resolve(session, r) for r in a.items]
    else:
        m = service.get_meal(session, a.meal_id)
        items = [{k: i.get(k) for k in _ITEM_FIELDS} for i in m["items"]]
        meal_type = meal_type or m.get("meal_type")
    return Preview(tr(f"Save «{name}» in My meals", f"Salva «{name}» ne I miei pasti"), [_item_line(i) for i in items],
                   {"name": name, "meal_type": meal_type, "items": items})


class MyFoodIn(Where):
    catalog_id: int
    amount: float | None = Field(None, gt=0, le=100000, description="In the item's unit; default its fixed dose or "
                                                                    "usual portion")


def _apply_my_food(session: Session, frozen: dict) -> dict:
    r = saved.apply_catalog(session, frozen["catalog_id"], saved.ApplyIn(**frozen["where"]))
    return {"meal_id": r["meal"]["id"], "created": r["created"]}


@write(MyFoodIn, _apply_my_food)
def log_my_food(session: Session, a: MyFoodIn):
    """Propose to log one of the user's own foods or supplements (ids from my_foods)."""
    c = service.get_catalog_item(session, a.catalog_id)
    entry = saved.catalog_item_entry(c, a.amount)
    where = a.apply_in(amount=entry["amount"])
    w = _where_line(where.meal_type, where.day, where.time)
    return Preview(tr(f"Log {c.name} in {w}", f"Registra {c.name} in {w}"), [_item_line(entry)],
                   {"catalog_id": a.catalog_id, "where": where.model_dump(mode="json")})


class UpdateItemIn(BaseModel):
    item_id: int
    amount: float | None = Field(None, gt=0, le=100000, description="New amount in the item's unit")
    grams: float | None = Field(None, gt=0, le=10000, description="New weight in grams")


def _apply_update(session: Session, frozen: dict) -> dict:
    m = service.update_meal_item(session, frozen["item_id"], amount_g=frozen.get("grams"), amount=frozen.get("amount"))
    return {"meal": _meal_out(m)}


@write(UpdateItemIn, _apply_update)
def update_meal_item(session: Session, a: UpdateItemIn):
    """Propose to change the amount of a logged food (ids from list_meals)."""
    if a.amount is None and a.grams is None:
        raise ToolError("Give amount or grams")
    it = service.get_meal_item(session, a.item_id)
    new = f"{a.amount:g} {it.unit}" if a.amount is not None else f"{a.grams:g} g"
    return Preview(tr(f"Change {it.name}: {it.amount:g} {it.unit} → {new}", f"Cambia {it.name}: {it.amount:g} {it.unit} → {new}"),
                   [tr(f"Meal {it.meal_id}", f"Pasto {it.meal_id}")],
                   {"item_id": a.item_id, "amount": a.amount, "grams": a.grams})


class ItemIdIn(BaseModel):
    item_id: int


def _apply_delete_item(session: Session, frozen: dict) -> dict:
    service.delete_meal_item(session, frozen["item_id"])
    return {"deleted_item": frozen["item_id"]}


@write(ItemIdIn, _apply_delete_item)
def delete_meal_item(session: Session, a: ItemIdIn):
    """Propose to remove a food from a meal (the meal goes too if it was its last food)."""
    it = service.get_meal_item(session, a.item_id)
    return Preview(tr(f"Remove {it.name} from meal {it.meal_id}", f"Togli {it.name} dal pasto {it.meal_id}"),
                   [_item_line(it.model_dump())], {"item_id": a.item_id})


class MealIdIn(BaseModel):
    meal_id: int


def _apply_delete_meal(session: Session, frozen: dict) -> dict:
    service.delete_meal(session, frozen["meal_id"])
    return {"deleted_meal": frozen["meal_id"]}


@write(MealIdIn, _apply_delete_meal)
def delete_meal(session: Session, a: MealIdIn):
    """Propose to delete a whole meal with its foods."""
    m = service.get_meal(session, a.meal_id)
    at = datetime.fromisoformat(m["local_time"])
    name = meal_day.meal_name(m.get("meal_type") or "")
    return Preview(tr(f"Delete {name} of {at:%d/%m %H:%M}", f"Elimina {name} del {at:%d/%m %H:%M}"),
                   [_item_line(i) for i in m["items"]], {"meal_id": a.meal_id})


class WaterIn(BaseModel):
    ml: int = Field(ge=10, le=5000)
    at: datetime | None = Field(None, description="Local time, default now")


def _apply_water(session: Session, frozen: dict) -> dict:
    return water.add(session, water.WaterIn(**frozen))


@write(WaterIn, _apply_water)
def log_water(session: Session, a: WaterIn):
    """Propose to log water drunk."""
    when = f" {a.at:%d/%m %H:%M}" if a.at else ""
    return Preview(tr(f"Log {a.ml} ml of water{when}", f"Registra {a.ml} ml d'acqua{when}"), [], a.model_dump(mode="json"))


class LogWeightIn(BaseModel):
    kg: float = Field(ge=25, le=400)
    day: date | None = Field(None, description="Local day, default today")


def _apply_weight(session: Session, frozen: dict) -> dict:
    return weight.put_day(date.fromisoformat(frozen["day"]), weight.WeightDayIn(value=frozen["kg"]), session)


@write(LogWeightIn, _apply_weight)
def log_weight(session: Session, a: LogWeightIn):
    """Propose to log the body weight of a day (it replaces that day's value, if any)."""
    d = a.day or _today()
    if d > _today():
        raise ToolError("The day cannot be in the future")
    return Preview(tr(f"Weight {a.kg:g} kg on {d:%d/%m/%Y}", f"Peso {a.kg:g} kg il {d:%d/%m/%Y}"), [], {"kg": a.kg, "day": d.isoformat()})


class FoodEstimate(BaseModel):
    key: str = Field(max_length=400, description="The key given by foods_to_estimate")
    values: dict[str, float] = Field(description="Per 100 g, in the units of foods_to_estimate; 0 when the food has none")


class EstimatesIn(BaseModel):
    foods: list[FoodEstimate] = Field(min_length=1, max_length=100)


def _apply_estimates(session: Session, frozen: dict) -> dict:
    estimates.store(session, {f["key"]: f["values"] for f in frozen["foods"]})
    return {"foods": len(frozen["foods"])}


@write(EstimatesIn, _apply_estimates)
def save_nutrient_estimates(session: Session, a: EstimatesIn):
    """For meals ALREADY logged: propose your estimates of the nutrients that their foods do not declare (keys from
    foods_to_estimate). The app shows them in another color, after the declared values, which are never replaced.
    Use typical values from food composition tables; salt is sodium x 2.5. Give every missing nutrient of a food,
    all the foods in one call."""
    foods = {estimates.key_of(i): i for i in estimates.todo(session)}
    out, lines = [], []
    for f in a.foods:
        i = foods.get(f.key)
        if i is None:
            raise ToolError(f"'{f.key}' is not a food to estimate: take keys from foods_to_estimate")
        values = estimates.clean(f.values, i.base_carbs_100g, i.base_fat_100g)
        if not values:
            raise ToolError(f"No valid value for '{f.key}'")
        out.append({"key": f.key, "values": values})
        lines.append(tr(f"{i.name}: {len(values)} values", f"{i.name}: {len(values)} valori"))
    return Preview(tr(f"Estimated nutrients of {len(out)} foods", f"Nutrienti stimati di {len(out)} alimenti"), lines, {"foods": out})


# ---------- meal plan ----------

class PlanFood(BaseModel):
    ref_id: str | None = Field(None, description="Id from search_food (preferred: exact values), or 'catalog:<n>'")
    name: str | None = Field(None, max_length=200, description="Short name for the shopping list, in the user's language. "
                                                               "Use the same name and ref_id for the same food everywhere")
    grams: float = Field(gt=0, le=5000, description="Edible grams as bought: raw meat, dry pasta, rice and legumes (ml for drinks)")
    pieces: float | None = Field(None, gt=0, le=100, description="If it is bought by the piece (eggs, cans): how many `grams` are")
    food_group: str = Field("", description="For the section of the shopping list, one of: " + ", ".join(
        g for g in groups.GROUPS if g != "integratore"))
    calories_100g: float | None = Field(None, ge=0, le=950, description="Only without ref_id: values per 100 g")
    protein_100g: float | None = Field(None, ge=0, le=100)
    carbs_100g: float | None = Field(None, ge=0, le=100)
    fat_100g: float | None = Field(None, ge=0, le=100)
    fiber_100g: float | None = Field(None, ge=0, le=100)
    estimated_nutrients: dict[str, float] | None = Field(None, description="As in log_foods, once per food is enough")
    price_per_kg: float | None = Field(None, gt=0, le=2000, description="Your estimate of the shop price per kg or litre; "
                                                                        "once per food is enough. The user's own prices win")


class PlanMealArg(BaseModel):
    day: date
    meal_type: MealType
    name: str = Field(min_length=1, max_length=120, description="Name of the dish, in the user's language")
    notes: str = Field("", max_length=1000, description="How to prepare it, in a line or two")
    foods: list[PlanFood] = Field(min_length=1, max_length=20)


class PlanIn(BaseModel):
    meals: list[PlanMealArg] = Field(min_length=1, max_length=60, description="All the meals of all the days, in one call")


def _plan(session: Session, a: PlanIn) -> tuple[list[dict], dict[str, dict], list[dict], dict]:
    """Checked meals with the values of the database, prices, and each day's totals against the goals."""
    from .food import plan
    seen, meals, prices, foods, guesses = set(), [], {}, {}, {}
    for m in a.meals:
        slot = (m.day, TO_IT[m.meal_type])
        if slot in seen:
            raise ToolError(f"Two meals for {m.meal_type} of {m.day}: put the foods in one")
        seen.add(slot)
        items = []
        for f in m.foods:
            if f.ref_id:
                if f.ref_id not in foods:
                    foods[f.ref_id] = _resolve(session, FoodRef(ref_id=f.ref_id, grams=None if f.ref_id.startswith("catalog:") else 100))
                i = {**foods[f.ref_id], "name": f.name or foods[f.ref_id]["name"]}
            elif f.name and f.calories_100g is not None:
                i = {"kind": "food", "source": "ai", "ref_id": None, "name": f.name,
                     **{f"base_{k}_100g": getattr(f, f"{k}_100g") or 0 for k in service.MACROS}}
            else:
                raise ToolError(f"{m.name}: every food needs a ref_id, or a name with its values per 100 g")
            i.update(amount=f.pieces or f.grams, unit="pz" if f.pieces else "g", amount_g=f.grams, estimated_amount=False,
                     food_group=f.food_group or i.get("food_group") or "")
            if f.estimated_nutrients:
                guesses[plan._key(i)] = estimates.clean(f.estimated_nutrients, i["base_carbs_100g"], i["base_fat_100g"])
            i = plan.complete(session, i)
            items.append(i)
            if f.price_per_kg:
                prices[plan._key(i)] = {"key": plan._key(i), "name": i["name"], "per_kg": f.price_per_kg}
        meals.append({"day": m.day.isoformat(), "meal_type": slot[1], "name": m.name.strip(), "notes": m.notes.strip(), "items": items})
    for i in (i for m in meals for i in m["items"]):
        i["est_nutrients"] = guesses.get(plan._key(i)) or i["est_nutrients"]
    known = plan.all_prices(session)
    cost = {**{k: p.per_kg for k, p in known.items()}, **{k: p["per_kg"] for k, p in prices.items()},
            **{k: p.per_kg for k, p in known.items() if p.source == "user"}}
    target, days = goals.get_goals(session)["targets"], []
    for d in sorted({m["day"] for m in meals}):
        t = plan.add_up([plan.item_totals(m["items"], cost) for m in meals if m["day"] == d])
        days.append({"day": d, **t, "percent_of_target": {k: round(t[k] / target[k] * 100) for k in service.MACROS if target.get(k)}})
    unpriced = sorted({i["name"] for m in meals for i in m["items"] if plan._key(i) not in cost})
    return meals, prices, days, {"targets": target, "cost": round(sum(d["cost"] for d in days), 2), "currency": config.CURRENCY, "foods_without_price": unpriced}


@read(PlanIn)
def check_meal_plan(session: Session, a: PlanIn):
    """Computes a meal plan without saving it: each day's kcal, macros, salt (g) and cost, with the % of the user's
    targets. Use it to adjust the grams until every day fits (kcal within 5%, protein at least 100%, salt preferably
    under 5 g), then send the same plan with save_meal_plan."""
    _, _, days, extra = _plan(session, a)
    return {"days": days, **extra}


class WeekArg(BaseModel):
    day: date | None = Field(None, description="A day of the week, default today")


@read(WeekArg)
def get_meal_plan(session: Session, a: WeekArg):
    """The meal plan of a week (Monday to Sunday), with each day's totals and what was already logged."""
    from .food import plan
    w = plan.week(session, a.day or _today())
    return {"week": w["week"], "targets": w["targets"], "waiting_for_approval": bool(w["proposal"]), "days": [
        {"date": d["date"], "totals": d["totals"], "meals": [
            {"meal_type": meal_day.MEAL_EN[m["meal_type"]], "name": m["name"], "logged": m["logged"], "foods": [_item_line(i) for i in m["items"]]}
            for m in d["meals"]]} for d in w["days"]]}


@read(NoArgs)
def food_prices(session: Session, a: NoArgs):
    """Known prices per kg. source "user" = what the user really pays: use those to choose the cheapest foods; "ai" =
    an earlier estimate."""
    from .food import plan
    return {"prices": [{"name": p.name, "ref_id": None if "|" in p.key else p.key, "price_per_kg": p.per_kg, "source": p.source}
                       for p in sorted(plan.all_prices(session).values(), key=lambda p: p.name.casefold())]}


def _apply_plan(session: Session, frozen: dict) -> dict:
    from .food import plan
    return plan.save_plan(session, frozen["meals"], frozen["prices"])


@write(PlanIn, _apply_plan)
def save_meal_plan(session: Session, a: PlanIn):
    """Propose a meal plan, usually a week, in ONE call with all the meals. The app shows it in its Plan page, where the
    user approves it, gets the shopping list and logs the meals with a tap. It replaces the meals planned in the same
    slots. Before: read the goals (daily_totals), the tastes (top_foods, my_foods) and the prices (food_prices); take the
    foods from search_food, plain and cheap ones that give the same nutrition for less, and reuse them across the week so
    packs get finished; check the numbers with check_meal_plan. Give a price_per_kg for every food."""
    from .food import plan
    meals, prices, days, extra = _plan(session, a)
    if min(m["day"] for m in meals) < _today().isoformat():
        raise ToolError("The plan starts in the past: start from today")
    lines = []
    for d in days:
        at = date.fromisoformat(d["day"])
        names = "; ".join(m["name"] for m in sorted((m for m in meals if m["day"] == d["day"]), key=lambda m: meal_day.MEAL_TYPES.index(m["meal_type"])))
        lines.append(f"{at:%d/%m}: {names} · {d['calories']:.0f} kcal, {d['protein']:.0f} g " + tr("protein", "prot.")
                     + (f", ~{d['cost']:.2f} {config.CURRENCY}" if d["cost"] else ""))
    first, last = date.fromisoformat(days[0]["day"]), date.fromisoformat(days[-1]["day"])
    return Preview(tr(f"Meal plan {first:%d/%m} – {last:%d/%m}", f"Piano alimentare {first:%d/%m} – {last:%d/%m}"), lines,
                   {"meals": meals, "prices": list(prices.values())})


def check(e: Exception) -> str:
    """Text of a service error for the client."""
    return getattr(e, "detail", None) or str(e)


__all__ = ["TOOLS", "Tool", "ToolError", "Preview", "ServiceError", "check", "local"]
