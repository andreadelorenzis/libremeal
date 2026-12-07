"""Language of the app (en | it), chosen in Settings and saved on the server.

The interface translates itself (web/nx/i18n.js). On the server the language decides the messages shown to the user
(analysis steps, errors) and the language the AI writes in: food names, photo descriptions, the weekly report.
`tr("English", "Italiano")` picks the text of the current language.
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlmodel import Session

from . import config
from .db import get_engine, get_session
from .deps import require_dashboard
from .errors import ServiceError
from .models import Setting, utcnow

KEY = "language"
LANGUAGES = {"en": "English", "it": "Italiano"}
NAMES_IN_ENGLISH = {"en": "English", "it": "Italian"}
_current: str | None = None                      # cache: read once, updated on save


def _valid(code: str | None) -> str:
    return code if code in LANGUAGES else ("en" if config.DEFAULT_LANGUAGE not in LANGUAGES else config.DEFAULT_LANGUAGE)


def current() -> str:
    global _current
    if _current is None:
        try:
            with Session(get_engine()) as s:
                row = s.get(Setting, KEY)
                _current = _valid(row.value if row else None)
        except Exception:                        # never block a request because of the language
            return _valid(None)
    return _current


def reset_cache():
    global _current
    _current = None


def tr(en: str, it: str) -> str:
    return it if current() == "it" else en


def language_name() -> str:
    """The current language as written in an English prompt: "English", "Italian"."""
    return NAMES_IN_ENGLISH[current()]


def save(session: Session, code: str) -> str:
    global _current
    if code not in LANGUAGES:
        raise ServiceError(f"Unknown language: {code}. Valid: {', '.join(LANGUAGES)}")
    row = session.get(Setting, KEY) or Setting(key=KEY)
    row.value, row.updated_at = code, utcnow()
    session.add(row)
    session.commit()
    _current = code
    return code


class LanguageIn(BaseModel):
    language: str


router = APIRouter(prefix="/api/language")


@router.get("")
def get_language():
    return {"language": current(), "languages": LANGUAGES}


@router.put("", dependencies=[Depends(require_dashboard)])
def put_language(payload: LanguageIn, session: Session = Depends(get_session)):
    save(session, payload.language)
    return {"language": current(), "languages": LANGUAGES}
