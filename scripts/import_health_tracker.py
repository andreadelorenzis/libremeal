"""Import the Meals section of Health Tracker into LibreMeal.

Copies meals and their items, your foods and supplements, saved meals, past analyses, weekly nutrition reports,
nutrition goals and the weight history (gym measurements and Samsung Health weights, one per day).
Ids are kept, so saved meals, catalog links and analyses stay connected.

    1. start LibreMeal once (it creates its database), then stop it: docker compose stop
    2. copy health.db from INSIDE the Health Tracker container (never open the live file while it runs):
         docker compose exec -T server python -c "import sqlite3; s=sqlite3.connect('/data/health.db'); \\
           d=sqlite3.connect('/data/health-copy.db'); s.backup(d)"
    3. python scripts/import_health_tracker.py path/to/health-copy.db data/libremeal.db [--tz Europe/Rome]
    4. docker compose start

The target must have no meals yet (a fresh installation): the supplements seeded at first start are replaced by
yours. At the end the daily totals of the two databases are compared, day by day.
Only the standard library: it runs with any Python 3.10+.
"""
import argparse
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# parents first, so the foreign keys are always satisfied
TABLES = ["meal", "mealitem", "catalogitem", "savedmeal", "savedmealitem", "foodanalysis", "nutritionreport"]
SETTINGS = ["nutrition_goals"]          # model choices and the rest stay in Health Tracker


def columns(db: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in db.execute(f"pragma table_info({table})")]


def copy_table(src: sqlite3.Connection, dst: sqlite3.Connection, table: str) -> int:
    cols = [c for c in columns(src, table) if c in set(columns(dst, table))]
    if not cols:
        return 0
    names = ", ".join(f'"{c}"' for c in cols)
    rows = src.execute(f"select {names} from {table}").fetchall()
    dst.executemany(f"insert into {table} ({names}) values ({', '.join('?' * len(cols))})", rows)
    return len(rows)


def local_day(ts: str, tz: ZoneInfo) -> str:
    """A naive UTC timestamp of the database -> local ISO date."""
    t = datetime.fromisoformat(ts.replace(" ", "T")[:26])
    return t.replace(tzinfo=timezone.utc).astimezone(tz).date().isoformat()


def weights(src: sqlite3.Connection, tz: ZoneInfo) -> dict[str, float]:
    """One weight per local day: Samsung Health first, then the gym measurements (which win on the same day)."""
    out: dict[str, float] = {}
    tables = {r[0] for r in src.execute("select name from sqlite_master where type='table'")}
    queries = []
    if "metric" in tables:
        queries.append("select ts, value from metric where metric = 'weight' order by ts")
    if "bodymeasurement" in tables:
        queries.append("select ts, value from bodymeasurement where kind = 'weight' order by ts")
    for q in queries:
        for ts, value in src.execute(q):
            if value and 25 <= value <= 400:
                out[local_day(ts, tz)] = round(value, 2)
    return out


def daily_totals(db: sqlite3.Connection, tz: ZoneInfo) -> dict[str, tuple[int, float, float]]:
    """local day -> (meals, kcal, protein)."""
    meals: dict[str, set] = defaultdict(set)
    kcal: dict[str, float] = defaultdict(float)
    prot: dict[str, float] = defaultdict(float)
    q = ("select m.id, m.eaten_at, coalesce(i.calories, 0), coalesce(i.protein, 0) "
         "from meal m left join mealitem i on i.meal_id = m.id")
    for mid, eaten_at, c, p in db.execute(q):
        d = local_day(eaten_at, tz)
        meals[d].add(mid)
        kcal[d] += c
        prot[d] += p
    return {d: (len(meals[d]), round(kcal[d], 1), round(prot[d], 1)) for d in meals}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="a COPY of Health Tracker's health.db")
    ap.add_argument("target", help="LibreMeal's database (data/libremeal.db), with LibreMeal stopped")
    ap.add_argument("--tz", default="Europe/Rome", help="timezone for days and weights (default Europe/Rome)")
    args = ap.parse_args()
    tz = ZoneInfo(args.tz)

    src = sqlite3.connect(f"file:{args.source}?mode=ro", uri=True)
    dst = sqlite3.connect(args.target)
    missing = [t for t in TABLES + ["setting", "weightentry"] if not columns(dst, t)]
    if missing:
        sys.exit(f"{args.target} has no tables {missing}: start LibreMeal once, then stop it and run this again.")
    if dst.execute("select count(*) from meal").fetchone()[0]:
        sys.exit(f"{args.target} already has meals: import only into a fresh installation.")

    with dst:
        for t in ("savedmealitem", "savedmeal", "foodanalysis", "nutritionreport", "catalogitem", "weightentry"):
            dst.execute(f"delete from {t}")
        counts = {t: copy_table(src, dst, t) for t in TABLES}
        for key in SETTINGS:
            row = src.execute("select value, updated_at from setting where key = ?", (key,)).fetchone()
            if row:
                dst.execute("insert or replace into setting (key, value, updated_at) values (?, ?, ?)", (key, *row))
                counts[f"setting {key}"] = 1
        w = weights(src, tz)
        dst.executemany("insert into weightentry (day, value) values (?, ?)", sorted(w.items()))
        counts["weights (days)"] = len(w)
    for name, n in counts.items():
        print(f"  {name}: {n}")

    a, b = daily_totals(src, tz), daily_totals(dst, tz)
    diff = [d for d in sorted(set(a) | set(b)) if a.get(d) != b.get(d)]
    print(f"Daily totals compared on {len(a)} days: " + ("all equal." if not diff else f"{len(diff)} different:"))
    for d in diff[:20]:
        print(f"  {d}: Health Tracker {a.get(d)} vs LibreMeal {b.get(d)}  (meals, kcal, protein)")
    sys.exit(1 if diff else 0)


if __name__ == "__main__":
    main()
