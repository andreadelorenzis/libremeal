"""Meal plan of a week and its shopping list.

A planned meal is a name and foods with their values per 100 g, like a saved meal, on a day and a meal type. An
assistant writes the whole plan with one MCP call (save_meal_plan) and the user approves it; it can also be filled by
hand from My meals. No AI model is called from here. Planned meals are not in the diary: "log as planned" copies one
there through the same path as saved meals.

Prices are per kg, estimated by the assistant; the ones the user corrects win over every later plan. The cost of a
meal is that of the grams used, not of the packs to buy.
"""
import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, select

from .. import config, goals
from ..db import get_session
from ..deps import require_dashboard
from ..errors import NotFound, ServiceError
from ..i18n import tr
from ..models import FoodPrice, Meal, PlanMeal, Proposal, Setting, utcnow
from . import day as meal_day
from . import nutrients, saved, service
from .estimates import food_key
from .service import MACROS, MealItemIn

router = APIRouter(prefix="/api/plan")

SECTIONS = {"produce": ("frutta", "verdura"), "meat_fish": ("carne_bianca", "carne_rossa", "carne_lavorata", "pesce"),
            "dairy_eggs": ("latticini", "uova"), "legumes": ("legumi",), "grains": ("cereali_integrali", "cereali_raffinati"),
            "other": ()}
_SECTION = {g: s for s, gs in SECTIONS.items() for g in gs}


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _key(item: dict) -> str:
    return food_key(item.get("ref_id"), item["name"], item.get("brand"))


# ---------- items and totals ----------

def complete(session: Session, item: dict) -> dict:
    """A validated item with its declared nutrients (or the estimate, for salt), as it will be logged."""
    it = MealItemIn(**item).model_dump()
    if it["base_nutrients"] is None:
        it["base_nutrients"] = nutrients.resolve(session, it["ref_id"])
    return it


def item_totals(items: list[dict], prices: dict[str, FoodPrice | float]) -> dict:
    """kcal, macros, salt and cost. `salt_known` / `priced`: how many foods have the value."""
    out = {m: 0.0 for m in MACROS} | {"salt": 0.0, "cost": 0.0}
    salt_known = priced = 0
    for i in items:
        g = i.get("amount_g") or 0
        for m in MACROS:
            out[m] += (i.get(f"base_{m}_100g") or 0) * g / 100
        salt = (i.get("base_nutrients") or {}).get("salt")
        if salt is None:
            salt = (i.get("est_nutrients") or {}).get("salt")
        if salt is not None:
            out["salt"] += salt * g / 100
            salt_known += 1
        p = prices.get(_key(i))
        if p is not None:
            out["cost"] += (p.per_kg if isinstance(p, FoodPrice) else p) * g / 1000
            priced += 1
    return {**{k: round(v, 2 if k in ("salt", "cost") else 1) for k, v in out.items()},
            "foods": len(items), "salt_known": salt_known, "priced": priced}


def add_up(totals: list[dict]) -> dict:
    keys = (*MACROS, "salt", "cost", "foods", "salt_known", "priced")
    return {k: round(sum(t[k] for t in totals), 2) for k in keys}


def all_prices(session: Session) -> dict[str, FoodPrice]:
    return {p.key: p for p in session.exec(select(FoodPrice)).all()}


# ---------- the plan ----------

def rows(session: Session, start: date, end: date) -> list[PlanMeal]:
    found = session.exec(select(PlanMeal).where(PlanMeal.day >= start.isoformat(), PlanMeal.day <= end.isoformat())).all()
    return sorted(found, key=lambda m: (m.day, meal_day.MEAL_TYPES.index(m.meal_type)))


def _out(m: dict, prices: dict) -> dict:
    return {**m, "totals": item_totals(m["items"], prices),
            "items": [{**i, "key": _key(i)} for i in m["items"]]}


def _days(start: date, meals: list[dict], prices: dict) -> list[dict]:
    out = []
    for n in range(7):
        d = (start + timedelta(days=n)).isoformat()
        ms = [_out(m, prices) for m in meals if m["day"] == d]
        out.append({"date": d, "meals": ms, "totals": add_up([m["totals"] for m in ms])})
    return out


def _logged(session: Session, m: PlanMeal) -> bool:
    return m.logged_meal_id is not None and session.get(Meal, m.logged_meal_id) is not None


def pending(session: Session, start: date) -> tuple[Proposal, dict] | None:
    """The newest plan waiting for approval that has days of this week."""
    end = start + timedelta(days=6)
    for p in session.exec(select(Proposal).where(Proposal.status == "pending", Proposal.tool == "save_meal_plan")
                          .order_by(Proposal.id.desc())).all():
        frozen = json.loads(p.args)
        if any(start.isoformat() <= m["day"] <= end.isoformat() for m in frozen["meals"]):
            return p, frozen
    return None


def week(session: Session, day: date) -> dict:
    """The seven days from Monday, with totals against the goals, and the proposed plan if one is waiting."""
    start, prices = monday(day), all_prices(session)
    meals = [{**m.model_dump(exclude={"logged_meal_id"}), "logged": _logged(session, m)}
             for m in rows(session, start, start + timedelta(days=6))]
    out = {"week": start.isoformat(), "targets": goals.get_goals(session)["targets"], "currency": config.CURRENCY,
           "days": _days(start, meals, prices), "proposal": None}
    if found := pending(session, start):
        p, frozen = found
        known = {**{x["key"]: x["per_kg"] for x in frozen["prices"]},
                 **{k: x.per_kg for k, x in prices.items() if x.source == "user"}}
        new = {(m["day"], m["meal_type"]) for m in frozen["meals"]}
        keep = [m for m in meals if (m["day"], m["meal_type"]) not in new]       # what approving leaves as it is
        shown = [*keep, *({**m, "id": None, "logged": False} for m in frozen["meals"])]
        shown.sort(key=lambda m: meal_day.MEAL_TYPES.index(m["meal_type"]))
        out["proposal"] = {"id": p.id, "title": p.title, "days": _days(start, shown, {**prices, **known})}
    return out


def put(session: Session, day: str, meal_type: str, name: str, items: list[dict], notes: str = "") -> PlanMeal:
    """Writes a planned meal, in place of the one already there."""
    m = session.exec(select(PlanMeal).where(PlanMeal.day == day, PlanMeal.meal_type == meal_type)).first() \
        or PlanMeal(day=day, meal_type=meal_type, name=name)
    m.name, m.notes, m.items, m.logged_meal_id = name, notes, items, None
    session.add(m)
    return m


def save_plan(session: Session, meals: list[dict], prices: list[dict]) -> dict:
    for m in meals:
        put(session, m["day"], m["meal_type"], m["name"], m["items"], m.get("notes", ""))
    for p in prices:
        row = session.get(FoodPrice, p["key"])
        if row and row.source == "user":
            continue
        row = row or FoodPrice(key=p["key"], per_kg=p["per_kg"])
        row.name, row.per_kg, row.updated_at = p["name"], p["per_kg"], utcnow()
        session.add(row)
    session.commit()
    return {"meals": len(meals)}


def get(session: Session, plan_id: int) -> PlanMeal:
    m = session.get(PlanMeal, plan_id)
    if m is None:
        raise NotFound(tr("Planned meal not found", "Pasto del piano non trovato"))
    return m


def log(session: Session, plan_id: int, day: date | None = None) -> dict:
    """"Log as planned": the foods go in the diary, in the meal of that type on that day."""
    m = get(session, plan_id)
    if _logged(session, m):
        raise ServiceError(tr("Already logged", "Già registrato"))
    day = day or date.fromisoformat(m.day)
    if day > meal_day.now_local().date():
        raise ServiceError(tr("That day has not come yet", "Quel giorno deve ancora arrivare"))
    out = saved._log(session, m.items, saved.ApplyIn(day=day, meal_type=m.meal_type), m.name, source="plan")
    m = get(session, plan_id)
    m.logged_meal_id = out["meal"]["id"]
    session.add(m)
    session.commit()
    return out


def copy_week(session: Session, day: date) -> dict:
    """Copies the week to the next one. Meals already planned there stay."""
    start = monday(day)
    nxt = start + timedelta(days=7)
    taken = {(m.day, m.meal_type) for m in rows(session, nxt, nxt + timedelta(days=6))}
    n = 0
    for m in rows(session, start, start + timedelta(days=6)):
        d = (date.fromisoformat(m.day) + timedelta(days=7)).isoformat()
        if (d, m.meal_type) not in taken:
            put(session, d, m.meal_type, m.name, m.items, m.notes)
            n += 1
    session.commit()
    return {"copied": n, "week": nxt.isoformat()}


# ---------- shopping list ----------

def _checks(session: Session, start: date) -> tuple[str, set[str]]:
    key = f"plan_shopping:{start.isoformat()}"
    row = session.get(Setting, key)
    return key, set(json.loads(row.value)) if row else set()


def shopping(session: Session, day: date, first: date | None = None) -> dict:
    """The foods of the week summed up, by section of the shop. `first`: only the days from this one on."""
    start = monday(day)
    prices, (_, checked) = all_prices(session), _checks(session, start)
    found: dict[str, dict] = {}
    for m in rows(session, max(start, first or start), start + timedelta(days=6)):
        for i in m.items:
            if i["kind"] != "food" or not i["amount_g"]:
                continue
            x = found.setdefault(_key(i), {"key": _key(i), "name": i["name"], "brand": i.get("brand"), "grams": 0.0, "pieces": 0.0,
                                           "section": _SECTION.get(i["food_group"], "other"), "meals": 0})
            x["grams"] += i["amount_g"]
            x["meals"] += 1
            # "3 eggs" only if every meal counts them in pieces
            x["pieces"] = x["pieces"] + i["amount"] if i["unit"] == "pz" and x["pieces"] is not None else None
    items = []
    for x in found.values():
        p = prices.get(x["key"])
        items.append({**x, "grams": round(x["grams"], 1), "checked": x["key"] in checked, "per_kg": p and p.per_kg,
                      "price_source": p and p.source, "cost": round(p.per_kg * x["grams"] / 1000, 2) if p else None})
    items.sort(key=lambda x: (list(SECTIONS).index(x["section"]), x["name"].casefold()))
    return {"week": start.isoformat(), "items": items, "sections": list(SECTIONS), "currency": config.CURRENCY,
            "cost": round(sum(x["cost"] or 0 for x in items), 2), "unpriced": sum(x["cost"] is None for x in items)}


# ---------- API ----------

def _meal_type(v: str) -> str:
    v = meal_day.normalize_meal_type(v)
    if v not in meal_day.MEAL_TYPES:
        raise ValueError(f"one of: {', '.join(meal_day.MEAL_TYPES)}")
    return v


class PlanMealIn(BaseModel):
    day: date
    meal_type: str
    name: str = Field(min_length=1, max_length=120)
    notes: str = Field("", max_length=1000)
    items: list[MealItemIn] = Field(min_length=1, max_length=30)
    _type = field_validator("meal_type")(_meal_type)


@router.get("")
def get_week(date: date | None = Query(None, description="A day of the week, default today"), session: Session = Depends(get_session)):
    """The plan of a week (from Monday), each day's totals against the goals, and the plan an assistant proposed, if
    one is waiting (approve it with POST /api/proposals/{id})."""
    return week(session, date or meal_day.now_local().date())


@router.put("/meals", dependencies=[Depends(require_dashboard)])
def put_meal(payload: PlanMealIn, session: Session = Depends(get_session)):
    """Plans a meal, in place of the one of that day and type."""
    m = put(session, payload.day.isoformat(), payload.meal_type, payload.name.strip(),
            [complete(session, i.model_dump()) for i in payload.items], payload.notes)
    session.commit()
    return {"id": m.id}


@router.delete("/meals/{plan_id}", dependencies=[Depends(require_dashboard)])
def delete_meal(plan_id: int, session: Session = Depends(get_session)):
    session.delete(get(session, plan_id))
    session.commit()
    return {"deleted": plan_id}


class LogIn(BaseModel):
    day: date | None = Field(None, description="Local day, default the planned one")


@router.post("/meals/{plan_id}/log", dependencies=[Depends(require_dashboard)])
def log_meal(plan_id: int, payload: LogIn, session: Session = Depends(get_session)):
    """Logs a planned meal in the diary as it is."""
    out = log(session, plan_id, payload.day)
    return {"meal": out["meal"], "created": out["created"]}


class WeekIn(BaseModel):
    week: date = Field(description="A day of the week")


@router.post("/copy", dependencies=[Depends(require_dashboard)])
def copy(payload: WeekIn, session: Session = Depends(get_session)):
    """Copies the plan of a week to the next one, without touching the meals already planned there."""
    return copy_week(session, payload.week)


@router.get("/shopping")
def get_shopping(date: date | None = Query(None, description="A day of the week, default today"),
                 first: date | None = Query(None, description="Leave out the days before this one"),
                 session: Session = Depends(get_session)):
    """The shopping list of a week's plan: grams of each food, estimated cost, what is already taken."""
    return shopping(session, date or meal_day.now_local().date(), first)


class CheckIn(WeekIn):
    key: str = Field(max_length=400)
    checked: bool


@router.put("/shopping", dependencies=[Depends(require_dashboard)])
def put_check(payload: CheckIn, session: Session = Depends(get_session)):
    key, checked = _checks(session, monday(payload.week))
    checked = checked | {payload.key} if payload.checked else checked - {payload.key}
    row = session.get(Setting, key) or Setting(key=key)
    row.value, row.updated_at = json.dumps(sorted(checked), ensure_ascii=False), utcnow()
    session.add(row)
    session.commit()
    return {"checked": sorted(checked)}


class PriceIn(BaseModel):
    key: str = Field(max_length=400, description="Key of the food in the shopping list")
    name: str = Field("", max_length=200)
    per_kg: float | None = Field(gt=0, le=2000, description="Price per kg or litre; null forgets it")


@router.put("/prices", dependencies=[Depends(require_dashboard)])
def put_price(payload: PriceIn, session: Session = Depends(get_session)):
    """The price you pay: it wins over the assistant's estimates, in later plans too."""
    row = session.get(FoodPrice, payload.key)
    if payload.per_kg is None:
        if row:
            session.delete(row)
    else:
        row = row or FoodPrice(key=payload.key, per_kg=payload.per_kg)
        row.name, row.per_kg, row.source, row.updated_at = payload.name or row.name, payload.per_kg, "user", utcnow()
        session.add(row)
    session.commit()
    return {"key": payload.key, "per_kg": payload.per_kg}
