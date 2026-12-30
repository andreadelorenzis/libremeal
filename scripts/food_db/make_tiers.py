"""Smaller food databases for the Android app, cut from the full foods.db that build_food_db.py makes.

The phone has no embedding model (onnxruntime has no Android builds), so these packs are text-only: no vectors
(meta "embeddings": false, empty embedding column, no foods_bits), which also makes them much smaller. Same ids
as the full database, so meals logged with one tier stay valid with another.

Tiers:
  base     generic foods (USDA) + the most scanned products: shipped inside the APK
  europe   generic foods + products sold in a European country (Open Food Facts countries_tags)
  world    every food

Output in --out-dir, for each tier: foods-<tier>.db, foods-<tier>.db.gz, foods-<tier>.db.gz.sha256, and
tiers.json (sizes and checksums, to copy into TIERS in server/app/food/tiers.py).

Usage (duckdb and numpy, scripts/food_db/requirements.txt):
  python scripts/food_db/make_tiers.py --full .../foods.db --off .../food.parquet --out-dir .../release \
      [--tiers base,europe,world] [--base-min-scans 3]
"""
import argparse
import datetime as dt
import gzip
import hashlib
import importlib.util
import json
import shutil
import sqlite3
import time
from pathlib import Path

FDC_SCANS = 9_999_999          # build_food_db.py: generic FDC foods get this many scans
EUROPE = ("austria belgium bulgaria croatia cyprus czech-republic denmark estonia finland france germany greece "
          "hungary ireland italy latvia lithuania luxembourg malta netherlands poland portugal romania slovakia "
          "slovenia spain sweden united-kingdom switzerland norway iceland liechtenstein monaco san-marino andorra "
          "serbia bosnia-and-herzegovina montenegro albania north-macedonia").split()
COLS = ("id, name, brand, serving_size_g, calories_100g, protein_100g, carbs_100g, fat_100g, fiber_100g, scans, "
        "completeness")


def _schema() -> str:
    path = Path(__file__).resolve().parents[2] / "server" / "app" / "food" / "localdb.py"
    spec = importlib.util.spec_from_file_location("localdb", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.SCHEMA


def log(msg: str):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def european_codes(parquet: Path) -> list[str]:
    import duckdb
    tags = ["en:" + c for c in EUROPE]
    con = duckdb.connect()
    rows = con.execute("SELECT DISTINCT code FROM read_parquet(?) WHERE list_has_any(countries_tags, ?)",
                       [str(parquet), tags]).fetchall()
    return [r[0] for r in rows if r[0]]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def make_tier(full: Path, out: Path, tier: str, where: str, codes: list[str] | None, package: bool) -> dict:
    out.unlink(missing_ok=True)
    db = sqlite3.connect(out)
    db.executescript(_schema())
    db.execute("ATTACH DATABASE ? AS src", (str(full),))
    if codes is not None:
        db.execute("CREATE TEMP TABLE pick (id TEXT PRIMARY KEY)")
        db.executemany("INSERT OR IGNORE INTO pick VALUES (?)", ((c,) for c in codes))
        where = f"({where}) OR f.id IN (SELECT id FROM temp.pick)"
    # rowids from 1 without gaps, in the full database's order (the best products first, as there)
    db.execute(f"INSERT INTO foods (id, name, brand, serving_size_g, calories_100g, protein_100g, carbs_100g, "
               f"fat_100g, fiber_100g, scans, completeness, embedding) "
               f"SELECT {COLS}, X'' FROM src.foods f WHERE {where} ORDER BY f.rowid", (FDC_SCANS,))
    n = db.execute("SELECT count(*) FROM foods").fetchone()[0]
    meta = {k: json.loads(v) for k, v in db.execute("SELECT key, value FROM src.meta")}
    db.commit()
    db.execute("DETACH DATABASE src")
    db.execute("INSERT INTO foods_fts(foods_fts) VALUES ('rebuild')")
    meta.update({"tier": tier, "embeddings": False, "foods": n,
                 "fdc_foods": db.execute("SELECT count(*) FROM foods WHERE scans = ?", (FDC_SCANS,)).fetchone()[0],
                 "tier_built": dt.date.today().isoformat()})
    meta["off_products"] = n - meta["fdc_foods"]
    meta.pop("embedding_model", None)
    meta.pop("dim", None)
    db.execute("DELETE FROM meta")
    db.executemany("INSERT INTO meta VALUES (?, ?)", [(k, json.dumps(v)) for k, v in meta.items()])
    db.commit()
    db.execute("VACUUM")
    db.close()
    info = {"tier": tier, "foods": n, "db_bytes": out.stat().st_size, "version": meta.get("version")}
    log(f"{tier}: {n:,} foods, {info['db_bytes'] / 1e6:.0f} MB")
    if package:
        gz = out.with_name(out.name + ".gz")
        with open(out, "rb") as src, gzip.open(gz, "wb", compresslevel=9) as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
        digest = sha256_file(gz)
        gz.with_name(gz.name + ".sha256").write_text(f"{digest}  {gz.name}\n")
        info.update({"file": gz.name, "gz_bytes": gz.stat().st_size, "sha256": digest})
        log(f"{tier}: {gz.name} {info['gz_bytes'] / 1e6:.0f} MB")
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", type=Path, required=True, help="foods.db from build_food_db.py")
    ap.add_argument("--off", type=Path, help="food.parquet used for the full database (countries, for europe)")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--tiers", default="base,europe,world")
    ap.add_argument("--base-min-scans", type=int, default=3)
    ap.add_argument("--no-package", action="store_true", help="no .gz and checksums")
    a = ap.parse_args()
    a.out_dir.mkdir(parents=True, exist_ok=True)
    tiers = [t.strip() for t in a.tiers.split(",") if t.strip()]
    result = []
    for tier in tiers:
        out = a.out_dir / f"foods-{tier}.db"
        if tier == "base":
            info = make_tier(a.full, out, tier, f"f.scans = ? OR f.scans >= {int(a.base_min_scans)}", None,
                             not a.no_package)
        elif tier == "europe":
            if not a.off:
                raise SystemExit("--off is needed for the europe tier")
            log("European products from the parquet…")
            codes = european_codes(a.off)
            log(f"{len(codes):,} codes")
            info = make_tier(a.full, out, tier, "f.scans = ?", codes, not a.no_package)
        elif tier == "world":
            info = make_tier(a.full, out, tier, "f.scans = ? OR 1", None, not a.no_package)
        else:
            raise SystemExit(f"unknown tier: {tier}")
        result.append(info)
    (a.out_dir / "tiers.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
