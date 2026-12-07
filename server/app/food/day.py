"""Several meals in a single text: «a colazione yogurt, a pranzo pasta, ieri sera pizza».

1. `split_meals`: one Gemini call splits the text into meals, each with type, day and optional time
   (relative words like «ieri» are resolved by the model, which receives the current date and time).
2. `analyze_parts`: the meal engine (`llm.analyze_meal`) analyzes each meal, in parallel.
3. `meal_datetime`: without a time, the typical time of the meal type.

Used by the Log page (`POST /api/food/analyze` with `split: true`).
"""
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from typing import Callable

from pydantic import BaseModel, Field

from .. import config
from ..i18n import tr

MEAL_TYPES = ("colazione", "spuntino mattina", "pranzo", "spuntino pomeriggio", "cena", "spuntino sera")
# time used when the user does not say it
MEAL_TIMES = {"colazione": time(8, 0), "spuntino mattina": time(10, 30), "pranzo": time(13, 0),
              "spuntino pomeriggio": time(16, 30), "cena": time(21, 0), "spuntino sera": time(22, 30)}
MAX_MEALS = 8
MEAL_EN = {"colazione": "breakfast", "spuntino mattina": "morning snack", "pranzo": "lunch",
           "spuntino pomeriggio": "afternoon snack", "cena": "dinner", "spuntino sera": "evening snack"}


def meal_name(meal_type: str) -> str:
    """The meal type (stored in Italian) in the current language."""
    return tr(MEAL_EN.get(meal_type, meal_type), meal_type)

Emit = Callable[..., None]


def now_local() -> datetime:
    return datetime.now(config.LOCAL_TZ).replace(tzinfo=None, second=0, microsecond=0)


def guess_meal_type(t: datetime) -> str:
    h = t.hour + t.minute / 60
    if h < 5:
        return "spuntino sera"
    return ("colazione" if h < 10 else "spuntino mattina" if h < 12 else "pranzo" if h < 15
            else "spuntino pomeriggio" if h < 19 else "cena" if h < 22 else "spuntino sera")


def normalize_meal_type(meal_type: str | None, at: datetime | None = None) -> str | None:
    """The old generic «spuntino» becomes the snack of the meal's time slot (afternoon if unknown)."""
    if meal_type != "spuntino":
        return meal_type
    guess = guess_meal_type(at) if at else ""
    return guess if guess.startswith("spuntino") else "spuntino pomeriggio"


def meal_datetime(meal_type: str, day: date | None = None, at: str | None = None,
                  now: datetime | None = None) -> datetime:
    """Local (naive) time of the meal: the time the user said, otherwise the typical time of the meal."""
    now = now or now_local()
    day = day or now.date()
    if at:
        return datetime.combine(day, time.fromisoformat(at))
    return datetime.combine(day, MEAL_TIMES.get(meal_type, now.time()))

# ---------- 1. splitting the text into meals ----------

class _Part(BaseModel):
    meal_type: str = Field(description="colazione | spuntino mattina | pranzo | spuntino pomeriggio | cena | spuntino sera, "
                                       "or empty string if the text does not say")
    day: str = Field(description="Day of the meal, YYYY-MM-DD")
    time: str = Field(description="Time HH:MM only if the text says it, otherwise empty string")
    text: str = Field(description="The foods of this meal with their amounts, copied from the text")


class _Split(BaseModel):
    meals: list[_Part]


# meal_type values are fixed keys (stored in the database), whatever the user's language
_SPLIT_PROMPT = """Split the user's description of what they ate into the single meals. The text can be in any language.
It is now {weekday} {now:%Y-%m-%d}, {now:%H:%M}.

meal_type keys: colazione = breakfast, spuntino mattina = morning snack, pranzo = lunch,
spuntino pomeriggio = afternoon snack, cena = dinner, spuntino sera = evening snack.

Rules:
- One element for each meal named (breakfast, snacks, lunch, dinner, after dinner...). If the text names no meal,
  return ONE element with all the text and an empty meal_type.
- meal_type: a snack takes the slot it falls in: after breakfast / mid-morning -> spuntino mattina; after lunch,
  afternoon -> spuntino pomeriggio; after dinner, at night -> spuntino sera. A snack with no hint about the slot
  -> spuntino pomeriggio. "last night" with nothing else -> cena.
- day: resolve relative dates ("yesterday", "on Monday", "on the 12th") against now; if it says nothing, today.
- time: only if the text gives a time for that meal (e.g. "at 1:30 pm", "around 8"), otherwise "".
- text: copy the foods and amounts of that meal as written, in the original language, adding or removing nothing.
  Supplements and drinks go in the meal they are named in.

User's text:
{text}"""

_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _ask_split(text: str, now: datetime) -> list[dict]:
    from . import model
    out = model.ask_json(_SPLIT_PROMPT.format(weekday=_WEEKDAYS[now.weekday()], now=now, text=text), _Split)
    return [m for m in out.get("meals") or [] if isinstance(m, dict)]


def split_meals(text: str, emit: Emit, now: datetime | None = None) -> list[dict]:
    """[{meal_type, eaten_at (naive local datetime), text}]. If the split fails, the text stays a single meal;
    if the model cannot serve the request (overload, limits) the analysis stops with ModelUnavailable."""
    from .llm import unavailable
    now = now or now_local()
    single = [{"meal_type": guess_meal_type(now), "eaten_at": now, "text": text}]
    emit("✂️", tr("Splitting the text into single meals", "Divido il testo nei singoli pasti"))
    try:
        raw = _ask_split(text, now)
    except Exception as e:
        if (u := unavailable(e)) is not None:
            emit("⛔", str(u), "error")
            raise u from e
        emit("⚠️", tr(f"Split failed ({e}): treating it as one meal", f"Divisione non riuscita ({e}): lo tratto come un pasto solo"), "warn")
        return single
    out = []
    for p in raw[:MAX_MEALS]:
        part_text = (p.get("text") or "").strip()
        if len(part_text) < 2:
            continue
        try:
            day = date.fromisoformat(p.get("day") or "")
        except ValueError:
            day = now.date()
        if not now.date() - timedelta(days=60) <= day <= now.date() + timedelta(days=1):
            day = now.date()                                   # absurd date: today is better
        at = (p.get("time") or "").strip()
        try:
            at = time.fromisoformat(at).strftime("%H:%M") if at else None
        except ValueError:
            at = None
        meal_type = normalize_meal_type((p.get("meal_type") or "").strip().lower(),
                                        datetime.combine(day, time.fromisoformat(at)) if at else None)
        if meal_type not in MEAL_TYPES:
            meal_type = guess_meal_type(datetime.combine(day, time.fromisoformat(at))) if at else guess_meal_type(now)
        out.append({"meal_type": meal_type, "eaten_at": meal_datetime(meal_type, day, at, now), "text": part_text})
    if not out:
        return single
    if len(out) > 1:
        emit("🍽️", tr(f"{len(out)} meals: ", f"{len(out)} pasti: ") + ", ".join(meal_name(m["meal_type"]) for m in out))
    return out


# ---------- 2. analysis of the foods of each meal ----------

def analyze_parts(texts: list[str], emit: Emit, labels: list[str] | None = None) -> list[list[dict]]:
    """Runs `llm.analyze_meal` on each text, 2 at a time (Gemini requests-per-minute limit). Errors are re-raised."""
    from . import llm
    if len(texts) == 1:
        return [llm.analyze_meal(texts[0], emit)]
    lock = threading.Lock()

    def one(i: int):
        def tagged(icon, msg, level="info"):
            with lock:
                emit(icon, f"{labels[i] if labels else i + 1}: {msg}", level)
        return llm.analyze_meal(texts[i], tagged)

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(one, range(len(texts))))


def plan_meals(text: str, emit: Emit, now: datetime | None = None) -> list[dict]:
    """Free text → [{meal_type, eaten_at (local ISO), text, foods}]."""
    parts = split_meals(text, emit, now)
    foods = analyze_parts([p["text"] for p in parts], emit, [meal_name(p["meal_type"]) for p in parts])
    return [{**p, "eaten_at": p["eaten_at"].isoformat(timespec="minutes"), "foods": f} for p, f in zip(parts, foods)]
