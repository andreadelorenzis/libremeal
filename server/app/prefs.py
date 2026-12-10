"""Small app preferences saved on the server (Settings), as one JSON setting: product images from Open Food Facts
and the daily water goal."""
import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlmodel import Session

from .db import get_engine, get_session
from .deps import require_dashboard
from .models import Setting, utcnow

KEY = "prefs"
DEFAULTS = {"product_images": True, "water_goal_ml": 2000}

router = APIRouter(prefix="/api/prefs")


class PrefsIn(BaseModel):
    product_images: bool | None = Field(None, description="Fetch product photos from Open Food Facts (by barcode)")
    water_goal_ml: int | None = Field(None, ge=250, le=10000, description="Daily water goal in ml")


def get_all(session: Session | None = None) -> dict:
    def read(s: Session) -> dict:
        row = s.get(Setting, KEY)
        saved = json.loads(row.value) if row and row.value else {}
        return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    if session is not None:
        return read(session)
    with Session(get_engine()) as s:
        return read(s)


def get(name: str, session: Session | None = None):
    return get_all(session)[name]


def save(session: Session, changes: dict) -> dict:
    out = {**get_all(session), **{k: v for k, v in changes.items() if v is not None and k in DEFAULTS}}
    row = session.get(Setting, KEY) or Setting(key=KEY)
    row.value, row.updated_at = json.dumps(out), utcnow()
    session.add(row)
    session.commit()
    return out


@router.get("")
def read_prefs(session: Session = Depends(get_session)):
    return get_all(session)


@router.put("", dependencies=[Depends(require_dashboard)])
def put_prefs(payload: PrefsIn, session: Session = Depends(get_session)):
    return save(session, payload.model_dump())
