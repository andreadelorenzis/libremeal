"""Builds nutrients.db (salt, sugars, saturated fat, vitamins and minerals per 100 g) and the pack to publish.

Separate from foods.db, with the same ids: it can be rebuilt without computing the embeddings again.

Sources:
  - OFF: en.openfoodfacts.org.products.csv.gz from https://world.openfoodfacts.org/data (ODbL license)
  - FDC: Foundation Foods and SR Legacy in JSON from https://fdc.nal.usda.gov/download-datasets (public domain)

Only declared values: the ones Open Food Facts estimates (added sugars, fruit content) are not read, and a 0 for a
vitamin or a mineral is dropped, since there it means "not on the label".

Usage (only the standard library):
  python scripts/food_db/build_nutrients.py --off .../products.csv.gz --fdc-foundation .../foundation.json \
      --fdc-sr .../sr_legacy.json --out-dir .../release [--foods foods.db]

With --foods only the foods of that database are kept (the packs of the Android app).
"""
import argparse
import datetime as dt
import gzip
import hashlib
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import time
from collections import Counter
from pathlib import Path


def _load():
    """server/app/food/nutrients.py as a file, without importing the rest of the server."""
    path = Path(__file__).resolve().parents[2] / "server" / "app" / "food" / "nutrients.py"
    spec = importlib.util.spec_from_file_location("nutrients", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["nutrients"] = module
    spec.loader.exec_module(module)
    return module


nut = _load()
SCALE = {"g": 1, "mg": 1e3, "µg": 1e6}                 # OFF stores everything in grams
OFF_COLUMN = {"saturated_fat": "saturated-fat", "vitamin_b3": "vitamin-pp", "vitamin_b5": "pantothenic-acid"}
# FDC nutrient ids, first one present wins; salt comes from sodium (EU rule: x 2.5)
SODIUM = 1093
FDC = {"sugars": (2000, 1063), "saturated_fat": (1258,), "calcium": (1087,), "iron": (1089,), "magnesium": (1090,),
       "potassium": (1092,), "phosphorus": (1091,), "zinc": (1095,), "selenium": (1103,), "iodine": (1100,),
       "copper": (1098,), "manganese": (1101,), "vitamin_a": (1106,), "vitamin_b1": (1165,), "vitamin_b2": (1166,),
       "vitamin_b3": (1167,), "vitamin_b5": (1170,), "vitamin_b6": (1175,), "vitamin_b9": (1190, 1177),
       "vitamin_b12": (1178,), "vitamin_c": (1162,), "vitamin_d": (1114,), "vitamin_e": (1109,), "vitamin_k": (1185,)}
FDC_UNIT = {"g": "g", "mg": "mg", "µg": "µg", "ug": "µg", "mcg": "µg"}


def log(msg: str):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _float(cell: bytes) -> float | None:
    try:
        return float(cell) if cell else None
    except ValueError:
        return None


def off_rows(path: Path):
    """One line at a time: the file is over 10 GB unpacked. Tab separated, no quotes, no tabs or newlines in the cells."""
    with gzip.open(path, "rb") as f:
        head = {name: i for i, name in enumerate(f.readline().decode().rstrip("\r\n").split("\t"))}
        width, code, errors = len(head), head["code"], head["data_quality_errors_tags"]
        carbs_at, fat_at = head["carbohydrates_100g"], head["fat_100g"]
        cols = [(k, head[OFF_COLUMN.get(k, k.replace("_", "-")) + "_100g"], SCALE[n.unit]) for k, n in nut.NUTRIENTS.items()]
        for line in f:
            row = line.rstrip(b"\r\n").split(b"\t")
            if len(row) != width or row[errors]:
                continue
            out = {}
            for k, i, scale in cols:
                if row[i] and (v := _float(row[i])) is not None and (v := nut.plausible(k, v * scale)) is not None:
                    out[k] = v
            # a part cannot be more than the whole: one of the two is wrong
            for part, whole in (("sugars", _float(row[carbs_at])), ("saturated_fat", _float(row[fat_at]))):
                if part in out and whole is not None and out[part] > whole + 0.5:
                    del out[part]
            if out:
                yield row[code].decode(), out


def fdc_rows(path: Path, key: str):
    for food in json.loads(path.read_text(encoding="utf-8"))[key]:
        if not food or food.get("fdcId") is None:
            continue
        got = {}
        for n in food.get("foodNutrients") or []:
            info, value = n.get("nutrient") or {}, n.get("amount", n.get("median"))
            if value is not None:
                got.setdefault(info.get("id"), (float(value), FDC_UNIT.get(str(info.get("unitName")).lower())))
        out = {}
        if SODIUM in got:
            out["salt"] = got[SODIUM][0] * 2.5 / 1000
        for k, ids in FDC.items():
            v, unit = next((got[i] for i in ids if i in got), (None, None))
            if v is not None and unit:
                out[k] = v / SCALE[unit] * SCALE[nut.NUTRIENTS[k].unit]
        # here 0 is measured, but it changes no total and the rule stays one
        out = {k: v for k, v in out.items() if nut.plausible(k, v) is not None}
        if out:
            yield str(food["fdcId"]), out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--off", type=Path, required=True)
    ap.add_argument("--fdc-foundation", type=Path, required=True)
    ap.add_argument("--fdc-sr", type=Path, required=True)
    ap.add_argument("--foods", type=Path, help="keep only the foods of this foods.db")
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--name", default="nutrients", help="file name, without .db")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out = args.out_dir / f"{args.name}.db"
    tmp = out.with_suffix(".building")
    tmp.unlink(missing_ok=True)

    keep = None
    if args.foods:
        con = sqlite3.connect(f"file:{args.foods}?mode=ro", uri=True)
        keep = {nut.db_key(i) for (i,) in con.execute("SELECT id FROM foods")}
        con.close()
        log(f"{len(keep):,} foods to keep")

    db = sqlite3.connect(tmp)
    db.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;")
    db.executescript(nut.SCHEMA)
    counts, batch, n = Counter(), [], 0

    def flush():
        db.executemany("INSERT OR IGNORE INTO nutrients VALUES (?, ?)", batch)      # on equal id OFF wins, as in foods.db
        batch.clear()

    for source, rows in (("off", off_rows(args.off)), ("fdc", fdc_rows(args.fdc_foundation, "FoundationFoods")),
                         ("fdc", fdc_rows(args.fdc_sr, "SRLegacyFoods"))):
        for food_id, values in rows:
            key = nut.db_key(food_id)
            if key is None or (keep is not None and key not in keep):
                continue
            batch.append((key, nut.pack(values)))
            counts[source] += 1
            counts.update(values.keys())
            n += 1
            if len(batch) >= 50_000:
                flush()
                if n % 500_000 == 0:
                    log(f"{n:,}")
        flush()
    total = db.execute("SELECT count(*) FROM nutrients").fetchone()[0]
    if not counts["off"] or not counts["fdc"]:
        raise SystemExit(f"A source gave no foods: {dict(counts)}")
    meta = {"version": dt.date.today().strftime("%Y%m%d"), "foods": total, "off": counts["off"], "fdc": counts["fdc"],
            "licenses": "Open Food Facts: ODbL; USDA FoodData Central: public domain (CC0)"}
    db.executemany("INSERT INTO meta VALUES (?, ?)", [(k, json.dumps(v)) for k, v in meta.items()])
    db.commit()
    db.execute("VACUUM")
    db.close()
    os.replace(tmp, out)
    gz = args.out_dir / f"{args.name}.db.gz"
    with out.open("rb") as src, gzip.open(gz, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst, 1 << 22)
    digest = hashlib.file_digest(gz.open("rb"), "sha256").hexdigest()
    gz.with_name(gz.name + ".sha256").write_text(f"{digest}  {gz.name}\n", encoding="utf-8")
    log(f"{out.name}: {total:,} foods, {out.stat().st_size / 1e6:.0f} MB, pack {gz.stat().st_size / 1e6:.0f} MB")
    for k in nut.NUTRIENTS:
        print(f"  {k:14} {counts[k]:>9,}  {100 * counts[k] / n:5.1f}%")


if __name__ == "__main__":
    main()
