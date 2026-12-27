"""Nutrients beyond the macros: salt, sugars, saturated fat, vitamins and minerals.

Only declared values: those of the label (Open Food Facts) or of the USDA tables for generic foods. A missing key means
"not declared", which is different from 0. The meal analysis estimates what is missing, and the estimates are
kept apart (food/estimates.py).

They live in nutrients.db, next to foods.db and with the same food ids (scripts/food_db/build_nutrients.py), so the food
database and its vectors do not have to be downloaded again. Every item keeps a copy of its values per 100 g
(base_nutrients), taken when it is logged; None = never looked up, filled in by backfill().
"""
import re
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Nutrient:
    code: str                    # one letter in nutrients.db
    unit: str
    reference: float             # per day
    cap: float                   # most plausible value per 100 g: above it, it is a wrong unit in the source
    limit: bool = False          # the reference is not to be exceeded (the others are to be reached)


# References: WHO for salt (5 g), otherwise EU Reg. 1169/2011, Annex XIII
NUTRIENTS: dict[str, Nutrient] = {
    "salt": Nutrient("S", "g", 5, 100, True),
    "sugars": Nutrient("Z", "g", 90, 100, True),
    "saturated_fat": Nutrient("F", "g", 20, 100, True),
    "calcium": Nutrient("a", "mg", 800, 4000),
    "iron": Nutrient("b", "mg", 14, 150),
    "magnesium": Nutrient("c", "mg", 375, 3000),
    "potassium": Nutrient("d", "mg", 2000, 17000),
    "phosphorus": Nutrient("e", "mg", 700, 5000),
    "zinc": Nutrient("f", "mg", 10, 150),
    "selenium": Nutrient("g", "µg", 55, 2000),
    "iodine": Nutrient("h", "µg", 150, 6000),
    "copper": Nutrient("i", "mg", 1, 15),
    "manganese": Nutrient("j", "mg", 2, 40),
    "vitamin_a": Nutrient("k", "µg", 800, 30000),
    "vitamin_b1": Nutrient("l", "mg", 1.1, 30),
    "vitamin_b2": Nutrient("m", "mg", 1.4, 30),
    "vitamin_b3": Nutrient("n", "mg", 16, 200),
    "vitamin_b5": Nutrient("o", "mg", 6, 100),
    "vitamin_b6": Nutrient("p", "mg", 1.4, 30),
    "vitamin_b9": Nutrient("q", "µg", 200, 4000),
    "vitamin_b12": Nutrient("r", "µg", 2.5, 200),
    "vitamin_c": Nutrient("s", "mg", 80, 3000),
    "vitamin_d": Nutrient("t", "µg", 5, 300),
    "vitamin_e": Nutrient("u", "mg", 12, 200),
    "vitamin_k": Nutrient("v", "µg", 75, 2000),
}
LABEL = ("salt", "sugars", "saturated_fat")          # on nearly every label; here 0 is a real value
_BY_CODE = {n.code: k for k, n in NUTRIENTS.items()}

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE nutrients (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
"""


# ---------- format of nutrients.db (also used by the build script) ----------

def db_key(food_id) -> int | None:
    """Food id -> integer key. The leading 1 keeps the zeros of the barcodes ("0071" is not "71")."""
    s = str(food_id or "")
    return int("1" + s) if s.isascii() and s.isdigit() and len(s) <= 17 else None


def pack(values: dict) -> str:
    """{"salt": 0.75, "calcium": 120} -> "S.75a120"."""
    return "".join(f"{NUTRIENTS[k].code}{_num(v)}" for k, v in values.items())


def _num(v: float) -> str:
    s = f"{float(f'{v:.4g}'):.6f}".rstrip("0").rstrip(".")
    return s[1:] if s.startswith("0.") else s


def unpack(data: str) -> dict:
    return {_BY_CODE[c]: float(v) for c, v in re.findall(r"([A-Za-z])([\d.]+)", data) if c in _BY_CODE}


def plausible(key: str, value) -> float | None:
    """The value if it can be a declared one, else None. 0 counts only for the values every label has: for vitamins and
    minerals the sources use it for "not on the label"."""
    if value is None or not 0 <= value <= NUTRIENTS[key].cap or (value == 0 and key not in LABEL):
        return None
    return value


def clean(values: dict | None) -> dict | None:
    """Values typed by hand: known keys only, empty ones dropped. ValueError if one is out of range."""
    if values is None:
        return None
    out = {}
    for k, v in values.items():
        if k not in NUTRIENTS:
            raise ValueError(f"unknown nutrient: {k}")
        if v is None or v == "":
            continue
        v = float(v)
        if not 0 <= v <= NUTRIENTS[k].cap:
            raise ValueError(f"{k}: from 0 to {NUTRIENTS[k].cap:g} {NUTRIENTS[k].unit} per 100 g")
        out[k] = v
    return out


# ---------- lookup ----------

_local = threading.local()


def path() -> Path:
    from .. import config
    return config.nutrients_db_path()


def ready() -> bool:
    return path().exists()


def _conn() -> sqlite3.Connection:
    p = path()
    key = (str(p), p.stat().st_mtime_ns)                # a new download replaces the file
    if getattr(_local, "key", None) != key:
        _local.conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, check_same_thread=False)
        _local.key = key
    return _local.conn


def lookup(food_id) -> dict | None:
    """Declared values per 100 g of a food of the database: {} if it has none, None if there is no database to ask."""
    if not ready():
        return None
    if (key := db_key(food_id)) is None:
        return {}
    row = _conn().execute("SELECT data FROM nutrients WHERE id = ?", (key,)).fetchone()
    return unpack(row[0]) if row else {}


def resolve(session, ref_id: str | None) -> dict | None:
    """Values of an item from its reference: a food of the database, or one of My foods (its own values, else those of
    the product it was saved from)."""
    from ..models import CatalogItem
    from .service import catalog_id
    if (cid := catalog_id(ref_id)) is not None:
        c = session.get(CatalogItem, cid)
        if c is None:
            return {}
        return c.nutrients_100g if c.nutrients_100g is not None else lookup(c.ref_id)
    return lookup(ref_id)


def amount(item, key: str) -> float | str:
    """What the item gives of a nutrient, in its unit; "" if not declared."""
    v = (item.base_nutrients or {}).get(key)
    return "" if v is None else round(v * (item.amount_g or 0) / 100, 3)


def backfill(session) -> int:
    """Fills in the items logged before nutrients.db was there. Values already present are not touched."""
    from sqlmodel import select

    from ..models import MealItem
    if not ready():
        return 0
    seen: dict = {}
    items = session.exec(select(MealItem).where(MealItem.base_nutrients.is_(None))).all()
    for it in items:
        if it.ref_id not in seen:
            seen[it.ref_id] = resolve(session, it.ref_id)
        it.base_nutrients = seen[it.ref_id]
        session.add(it)
    if items:
        session.commit()
    return len(items)


def install(package: Path):
    """Downloaded pack -> nutrients.db (assets.py)."""
    import gzip
    import os
    import shutil
    target = path()
    tmp = target.with_name(target.name + ".tmp")
    try:
        with gzip.open(package, "rb") as src, tmp.open("wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 22)
        conn = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        try:
            ok = conn.execute("SELECT 1 FROM nutrients LIMIT 1").fetchone()
        finally:
            conn.close()
        if not ok:
            raise RuntimeError("nutrients.db not valid: no foods")
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def on_ready():
    from sqlmodel import Session

    from ..db import get_engine
    with Session(get_engine()) as s:
        n = backfill(s)
    print(f"[nutrients] {n} logged foods filled in", flush=True)
