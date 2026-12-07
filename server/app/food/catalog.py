"""Personal catalog (SQLite): supplements and usual foods."""
from sqlmodel import Session, select

from .. import config
from ..models import CatalogItem

# a few common supplements, written in the language set at first start (DEFAULT_LANGUAGE): (en, it)
SEED = [
    (dict(name="Creatine monohydrate", aliases="creatine, creatina"),
     dict(name="Creatina monoidrato", aliases="creatina, creatine"), dict(default_unit="g")),
    (dict(name="Omega 3", aliases="omega-3, fish oil, olio di pesce", notes="1 capsule ≈ 1 g"),
     dict(name="Omega 3", aliases="omega-3, olio di pesce, fish oil", notes="1 capsula ≈ 1 g"),
     dict(default_unit="capsule", calories_100g=900, fat_100g=100)),
    (dict(name="Vitamin D3", aliases="vitamin d, d3, cholecalciferol"),
     dict(name="Vitamina D3", aliases="vitamina d, d3, colecalciferolo"), dict(default_unit="UI")),
    (dict(name="Magnesium", aliases="magnesium citrate, magnesio"),
     dict(name="Magnesio", aliases="magnesio citrato, magnesium"), dict(default_unit="mg")),
    (dict(name="Caffeine", aliases="caffeina"), dict(name="Caffeina", aliases="caffeine"), dict(default_unit="mg")),
]


def seed_catalog(session: Session):
    it = config.DEFAULT_LANGUAGE == "it"
    for en_fields, it_fields, common in SEED:
        session.add(CatalogItem(**(it_fields if it else en_fields), **common))
    session.commit()


def _terms(item: CatalogItem) -> list[str]:
    return [t.strip().casefold() for t in [item.name, *item.aliases.split(",")] if t.strip()]


def search_catalog(session: Session, query: str) -> list[dict]:
    """Catalog items whose name/alias is contained in the query or contains it."""
    q = query.strip().casefold()
    if not q:
        return []
    hits = [i for i in session.exec(select(CatalogItem)).all()
            if any(t in q or q in t for t in _terms(i))]
    return [catalog_row(i) for i in hits]


def catalog_row(i: CatalogItem) -> dict:
    """Same format as the food DB rows, plus the fields the AI needs."""
    return {
        "id": f"catalog:{i.id}", "source": "catalog", "kind": i.kind,
        "name": i.name, "brand": "", "default_unit": i.default_unit, "default_amount": i.default_amount or None,
        "notes": i.notes, "food_group": i.food_group or None,
        "calories_100g": i.calories_100g, "protein_100g": i.protein_100g,
        "carbs_100g": i.carbs_100g, "fat_100g": i.fat_100g, "fiber_100g": i.fiber_100g,
    }
