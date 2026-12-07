"""Nutrition goals and body weight.

Goals: the values the user sets; every value left empty is filled in from the healthy-diet references.
Weight: a single field in Settings. Each change is saved with the day, so protein in g/kg uses the latest value
and the goal score can follow the weight trend.
"""
import json
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from . import config
from .db import get_session
from .deps import require_dashboard
from .errors import ServiceError
from .i18n import tr
from .models import Setting, WeightEntry, utcnow

router = APIRouter()

GOALS_KEY = "nutrition_goals"

# Healthy-diet goals for an average adult, used for every value the user does not set: EU reference
# intakes (Reg. 1169/2011, Annex XIII) for 2000 kcal, plus the fiber recommended by EFSA (25 g).
DEFAULT_TARGETS = {"calories": 2000, "protein": 50, "carbs": 260, "fat": 70, "fiber": 25}


class Goals(BaseModel):
    goal: Literal["healthy", "cut", "maintain", "bulk"] = Field(
        "healthy", description="healthy (the default), cut (lose weight), maintain or bulk (gain mass)")
    target_rate_pct: float | None = Field(None, ge=-1.5, le=1.0, description="Wanted weight change in % of body "
                                          "weight per week (e.g. -0.5 to cut, 0.3 to bulk); empty = typical value")
    calories: float | None = Field(None, ge=500, le=8000)
    protein_g: float | None = Field(None, ge=10, le=500, description="Protein per day in grams")
    protein_g_per_kg: float | None = Field(None, ge=0.3, le=4, description="Or: grams per kg of body weight")
    carbs_g: float | None = Field(None, ge=0, le=1500)
    fat_g: float | None = Field(None, ge=0, le=500)
    fiber_g: float | None = Field(None, ge=0, le=150)


# ---------- weight ----------

def latest_weight(session: Session) -> float | None:
    row = session.exec(select(WeightEntry).order_by(WeightEntry.day.desc())).first()
    return row.value if row else None


def set_weight(session: Session, kg: float | None, day: date | None = None) -> float | None:
    """The weight of a day (default today, local date); None removes that day's value. Returns the latest weight."""
    today = datetime.now(config.LOCAL_TZ).date()
    if day is not None and day > today:
        raise ServiceError(tr("The day cannot be in the future", "Il giorno non può essere nel futuro"))
    key = (day or today).isoformat()
    row = session.exec(select(WeightEntry).where(WeightEntry.day == key)).first()
    if kg is None:
        if row:
            session.delete(row)
    else:
        row = row or WeightEntry(day=key, value=kg)
        row.value = kg
        session.add(row)
    session.commit()
    return latest_weight(session)


class WeightIn(BaseModel):
    weight_kg: float | None = Field(None, ge=25, le=400)
    day: date | None = Field(None, description="Day of the weighing (default today); for importing a history")


@router.get("/api/profile")
def get_profile(session: Session = Depends(get_session)):
    return {"weight_kg": latest_weight(session)}


@router.put("/api/profile", dependencies=[Depends(require_dashboard)])
def put_profile(payload: WeightIn, session: Session = Depends(get_session)):
    return {"weight_kg": set_weight(session, payload.weight_kg, payload.day)}


# ---------- goals ----------

KCAL_PER_G = {"protein": 4, "carbs": 4, "fat": 9}


def fill_targets(own: dict) -> dict:
    """Full goals from the values set by the user (None = not set).

    Set macros stay fixed; the kcal left over are split among the protein, carbs and fat not set
    in the healthy-diet proportion (in kcal: protein 200, carbs 1040, fat 630), so the sum of the macros
    always matches the calories. Fiber scales with calories. With nothing set, the EU references apply
    as they are (50/260/70 g, which add up to 1870 kcal: the rest of the 2000 is fiber and rounding).
    """
    if not any(own.get(k) for k in ("calories", *KCAL_PER_G)):
        return {k: own.get(k) or v for k, v in DEFAULT_TARGETS.items()}
    kcal = own.get("calories") or DEFAULT_TARGETS["calories"]
    out = {"calories": kcal}
    free = [k for k in KCAL_PER_G if not own.get(k)]
    left = max(kcal - sum(own[k] * KCAL_PER_G[k] for k in KCAL_PER_G if own.get(k)), 0)
    weight = sum(DEFAULT_TARGETS[k] * KCAL_PER_G[k] for k in free)
    for k in KCAL_PER_G:
        out[k] = own[k] if own.get(k) else round(left * DEFAULT_TARGETS[k] * KCAL_PER_G[k] / weight / KCAL_PER_G[k])
    out["fiber"] = own.get("fiber") or round(DEFAULT_TARGETS["fiber"] * kcal / DEFAULT_TARGETS["calories"])
    return out


def get_goals(session: Session) -> dict:
    row = session.get(Setting, GOALS_KEY)
    goals = Goals.model_validate(json.loads(row.value)) if row else Goals()
    weight = latest_weight(session)
    protein = goals.protein_g
    if goals.protein_g_per_kg and weight:
        protein = round(goals.protein_g_per_kg * weight)
    own = {"calories": goals.calories, "protein": protein, "carbs": goals.carbs_g, "fat": goals.fat_g, "fiber": goals.fiber_g}
    return {"goals": goals.model_dump(), "weight_kg": weight, "targets": fill_targets(own),
            "defaults": {k: not v for k, v in own.items()}, "default_targets": DEFAULT_TARGETS}


def save_goals(session: Session, goals: Goals) -> dict:
    row = session.get(Setting, GOALS_KEY) or Setting(key=GOALS_KEY)
    row.value, row.updated_at = goals.model_dump_json(), utcnow()
    session.add(row)
    session.commit()
    return get_goals(session)


def goal_progress(session: Session, days: int = 7) -> dict:
    """Recent days against the goals."""
    from .food.service import meals_daily
    g = get_goals(session)
    t = g["targets"]
    out = []
    for d in meals_daily(session, days):
        pct = {k: round(d[k] / t[k] * 100) if t.get(k) else None for k in ("calories", "protein", "carbs", "fat", "fiber")}
        out.append({"date": d["date"], "meals": d["meals"], "percent": pct,
                    **{k: d[k] for k in ("calories", "protein", "carbs", "fat", "fiber")}})
    return {**g, "days": out}


@router.get("/api/food/goals")
def goals_api(days: int = Query(7, ge=1, le=60), session: Session = Depends(get_session)):
    return goal_progress(session, days)


@router.put("/api/food/goals", dependencies=[Depends(require_dashboard)])
def put_goals(payload: Goals, session: Session = Depends(get_session)):
    save_goals(session, payload)
    return goal_progress(session)
