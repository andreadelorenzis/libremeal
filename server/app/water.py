"""Water: glasses and bottles drunk in a day, against a daily goal (prefs.water_goal_ml, 2000 ml by default).

Logged from the water card (+250 / +500 ml, undo) or from the meal text: the analysis returns water as kind "water"
and the app saves it here instead of as a food.
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from . import config, prefs
from .db import get_session
from .deps import require_dashboard
from .errors import NotFound
from .food.service import day_bounds
from .i18n import tr
from .models import WaterEntry
from .timeutil import local, to_utc_naive

router = APIRouter(prefix="/api/water")


class WaterIn(BaseModel):
    ml: int = Field(ge=10, le=5000)
    at: datetime | None = Field(None, description="Local time (default now)")


def _entry(e: WaterEntry) -> dict:
    return {"id": e.id, "ml": e.ml, "local_time": local(e.at).isoformat()}


def add(session: Session, w: WaterIn) -> dict:
    at = to_utc_naive(w.at) if w.at else to_utc_naive(datetime.now(config.LOCAL_TZ))
    e = WaterEntry(at=at, ml=w.ml)
    session.add(e)
    session.commit()
    session.refresh(e)
    return _entry(e)


def day(session: Session, d: date) -> dict:
    lo, hi = day_bounds(d, d)
    rows = session.exec(select(WaterEntry).where(WaterEntry.at >= lo, WaterEntry.at < hi).order_by(WaterEntry.at)).all()
    return {"date": d.isoformat(), "total_ml": sum(e.ml for e in rows), "goal_ml": prefs.get("water_goal_ml", session),
            "entries": [_entry(e) for e in rows]}


def daily(session: Session, days: int) -> dict:
    """ml per local day for the last days (today included), average of the days with water and days at goal."""
    today = datetime.now(config.LOCAL_TZ).date()
    first = today - timedelta(days=days - 1)
    lo, hi = day_bounds(first, today)
    per = {first + timedelta(days=n): 0 for n in range(days)}
    for e in session.exec(select(WaterEntry).where(WaterEntry.at >= lo, WaterEntry.at < hi)).all():
        d = local(e.at).date()
        if d in per:
            per[d] += e.ml
    goal = prefs.get("water_goal_ml", session)
    logged = [v for v in per.values() if v]
    return {"goal_ml": goal, "days": [{"date": d.isoformat(), "ml": v} for d, v in per.items()],
            "average_ml": round(sum(logged) / len(logged)) if logged else None,
            "days_logged": len(logged), "days_at_goal": sum(1 for v in logged if v >= goal)}


@router.get("")
def get_day(date_: date | None = Query(None, alias="date"), session: Session = Depends(get_session)):
    return day(session, date_ or datetime.now(config.LOCAL_TZ).date())


@router.get("/daily")
def get_daily(days: int = Query(30, ge=1, le=366), session: Session = Depends(get_session)):
    return daily(session, days)


@router.post("", dependencies=[Depends(require_dashboard)])
def post_water(payload: WaterIn, session: Session = Depends(get_session)):
    return add(session, payload)


@router.delete("/{entry_id}", dependencies=[Depends(require_dashboard)])
def delete_water(entry_id: int, session: Session = Depends(get_session)):
    e = session.get(WaterEntry, entry_id)
    if not e:
        raise NotFound(tr(f"Water entry {entry_id} not found", f"Voce d'acqua {entry_id} non trovata"))
    session.delete(e)
    session.commit()
    return {"ok": True}
