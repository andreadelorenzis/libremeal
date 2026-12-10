"""Weight history and progress (Insights → Progress): log, edit and delete the weight of any day, a 7-day moving
average so daily water swings do not hide the trend, the weekly rate against the goal, and calories eaten against the
target week by week next to the weight. The Settings field stays as a shortcut for today's weight (goals.set_weight).
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from . import config
from .db import get_session
from .deps import require_dashboard
from .errors import NotFound, ServiceError
from .food.score import RATE_RANGES
from .i18n import tr
from .models import WeightEntry

router = APIRouter(prefix="/api/weight")
AVG_DAYS = 7
RATE_DAYS = 28                    # the weekly rate is the slope of the moving average over the last 4 weeks


class WeightDayIn(BaseModel):
    value: float = Field(ge=25, le=400)
    waist_cm: float | None = Field(None, ge=30, le=250)
    body_fat_pct: float | None = Field(None, ge=2, le=70)


def _today() -> date:
    return datetime.now(config.LOCAL_TZ).date()


def moving_average(entries: list[tuple[date, float]], days: int = AVG_DAYS) -> list[float]:
    """For each entry, the mean of the entries in the `days` days ending on it (trailing, by calendar day)."""
    out = []
    for i, (d, _v) in enumerate(entries):
        win = [v for dd, v in entries[: i + 1] if (d - dd).days < days]
        out.append(round(sum(win) / len(win), 2))
    return out


def weekly_rate(points: list[tuple[date, float]]) -> dict | None:
    """Least-squares slope of (day, kg) in kg per week, and as % of the latest value. None with too few points."""
    if len(points) < 2 or (points[-1][0] - points[0][0]).days < 7:
        return None
    xs = [(d - points[0][0]).days for d, _ in points]
    ys = [v for _, v in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if not den:
        return None
    per_day = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    kg = per_day * 7
    return {"kg_per_week": round(kg, 2), "pct_per_week": round(kg / ys[-1] * 100, 2)}


def history(session: Session, days: int | None = None) -> dict:
    """Entries (all, or the last `days` days) with the moving average, the weekly rate and the goal's range."""
    from .goals import get_goals
    rows = session.exec(select(WeightEntry).order_by(WeightEntry.day)).all()
    entries = [(date.fromisoformat(r.day), r.value) for r in rows]
    avg = moving_average(entries)                       # computed on everything, so the first days shown are right
    first = _today() - timedelta(days=days - 1) if days else date.min
    shown = [{"day": r.day, "value": r.value, "avg": a, "waist_cm": r.waist_cm, "body_fat_pct": r.body_fat_pct}
             for r, a in zip(rows, avg) if date.fromisoformat(r.day) >= first]
    recent = [(d, a) for (d, _), a in zip(entries, avg) if entries and (entries[-1][0] - d).days < RATE_DAYS]
    g = get_goals(session)["goals"]
    kind, target = g.get("goal") or "healthy", g.get("target_rate_pct")
    lo, hi = (target - 0.25, target + 0.25) if target is not None else RATE_RANGES.get(kind, RATE_RANGES["healthy"])
    return {"entries": shown, "rate": weekly_rate(recent), "goal": kind, "target_rate_pct": target,
            "target_range_pct": [lo, hi], "latest": rows[-1].value if rows else None}


def progress(session: Session, weeks: int) -> dict:
    """Week by week (Monday to Sunday, the current one included): average kcal on the days with meals, the kcal
    target, and the weight's moving average at the end of the week."""
    from .food.service import meals_daily
    from .goals import get_goals
    today = _today()
    start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    days = meals_daily(session, (today - start).days + 1)
    target = get_goals(session)["targets"]["calories"]
    rows = session.exec(select(WeightEntry).order_by(WeightEntry.day)).all()
    entries = [(date.fromisoformat(r.day), r.value) for r in rows]
    avg = list(zip([d for d, _ in entries], moving_average(entries)))
    out = []
    for w in range(weeks):
        ws = start + timedelta(weeks=w)
        we = ws + timedelta(days=6)
        logged = [d["calories"] for d in days if ws.isoformat() <= d["date"] <= we.isoformat() and d["meals"]]
        trend = [a for d, a in avg if d <= we]
        in_week = [a for d, a in avg if ws <= d <= we]
        out.append({"week_start": ws.isoformat(), "logged_days": len(logged),
                    "kcal": round(sum(logged) / len(logged)) if logged else None, "target_kcal": target,
                    "weight": in_week[-1] if in_week else None, "weight_trend": trend[-1] if trend else None,
                    "current": ws <= today <= we})
    return {"weeks": out, "target_kcal": target}


@router.get("")
def get_history(days: int = Query(0, ge=0, le=36600, description="Last days; 0 = all"),
                session: Session = Depends(get_session)):
    return history(session, days or None)


@router.get("/progress")
def get_progress(weeks: int = Query(12, ge=2, le=260), session: Session = Depends(get_session)):
    return progress(session, weeks)


@router.put("/{day}", dependencies=[Depends(require_dashboard)])
def put_day(day: date, payload: WeightDayIn, session: Session = Depends(get_session)):
    if day > _today():
        raise ServiceError(tr("The day cannot be in the future", "Il giorno non può essere nel futuro"))
    row = session.exec(select(WeightEntry).where(WeightEntry.day == day.isoformat())).first() \
        or WeightEntry(day=day.isoformat(), value=payload.value)
    row.value, row.waist_cm, row.body_fat_pct = payload.value, payload.waist_cm, payload.body_fat_pct
    session.add(row)
    session.commit()
    return {"day": row.day, "value": row.value, "waist_cm": row.waist_cm, "body_fat_pct": row.body_fat_pct}


@router.delete("/{day}", dependencies=[Depends(require_dashboard)])
def delete_day(day: date, session: Session = Depends(get_session)):
    row = session.exec(select(WeightEntry).where(WeightEntry.day == day.isoformat())).first()
    if not row:
        raise NotFound(tr(f"No weight on {day}", f"Nessun peso il {day}"))
    session.delete(row)
    session.commit()
    return {"ok": True}
