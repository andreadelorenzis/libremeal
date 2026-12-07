"""Fill a LibreMeal server with ~90 days of realistic demo data, for trying the app and taking screenshots.

Usage (on an empty database, e.g. a separate DATA_DIR):
    python scripts/seed_demo.py http://localhost:8080 <APP_TOKEN> [--days 90] [--lang en|it] [--seed 7]

Everything goes through the public API, like the web app does: nutrition goals, a weight history (78 -> ~75.5 kg,
a slow cut), meals with supplements, a few usual foods and saved meals. Food names are written in --lang, and the
app's language is set to it. Running it twice duplicates meals: start from an empty database.
"""
import argparse
import json
import random
import urllib.request
from datetime import date, datetime, time, timedelta, timezone

LOCAL = timezone(timedelta(hours=1))          # good enough for demo data
LANG = "en"


class Api:
    def __init__(self, base: str, token: str):
        self.base, self.token = base.rstrip("/"), token

    def call(self, method: str, path: str, body=None):
        req = urllib.request.Request(f"{self.base}{path}", method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"null")


def at(day: date, hh: int, mm: int = 0, jitter_min: int = 0) -> datetime:
    t = datetime.combine(day, time(hh, mm), LOCAL)
    return t + timedelta(minutes=random.randint(-jitter_min, jitter_min)) if jitter_min else t


def tr(en: str, it: str) -> str:
    return it if LANG == "it" else en


# ---------- weight, goals ----------

def seed_profile(api: Api, days: list[date]):
    rnd = random.Random(3)
    n = 0
    for k, d in enumerate(days):
        if k % 3 == 0 or k == len(days) - 1:
            kg = round(78.2 - 2.6 * k / len(days) + rnd.uniform(-0.35, 0.35), 1)
            api.call("PUT", "/api/profile", {"weight_kg": kg, "day": d.isoformat()})
            n += 1
    api.call("PUT", "/api/food/goals", {"goal": "cut", "target_rate_pct": -0.4, "calories": 2250,
                                        "protein_g_per_kg": 2.0, "fiber_g": 30})
    print(f"  weights: {n}, goals: cut 2250 kcal")


# ---------- meals ----------

# (English name, Italian name), brand, group, kcal, protein, carbs, fat, fiber (per 100 g), grams, unit/amount
FOODS = {
    "yogurt":      (("Greek yogurt 0%", "Yogurt greco 0%"), "", "latticini", 57, 10, 3.6, 0.2, 0, 250, ("g", 250)),
    "avena":       (("Rolled oats", "Fiocchi d'avena"), "", "cereali_integrali", 372, 13.5, 58.7, 7, 10, 60, ("g", 60)),
    "whey":        (("Whey protein", "Proteine whey"), "Demo", "latticini", 390, 78, 6, 6, 0, 30, ("g", 30)),
    "banana":      (("Banana", "Banana"), "", "frutta", 89, 1.1, 22.8, 0.3, 2.6, 120, ("pz", 1)),
    "fette":       (("Wholegrain rusks", "Fette biscottate integrali"), "", "cereali_integrali", 380, 12, 68, 6, 9, 32, ("pz", 4)),
    "marmellata":  (("Apricot jam", "Marmellata di albicocche"), "", "dolci", 250, 0.4, 60, 0, 1, 20, ("g", 20)),
    "latte":       (("Semi-skimmed milk", "Latte parzialmente scremato"), "", "latticini", 46, 3.3, 4.9, 1.6, 0, 200, ("ml", 200)),
    "pasta":       (("Wholewheat pasta", "Pasta integrale"), "", "cereali_integrali", 350, 13, 64, 2.5, 8, 100, ("g", 100)),
    "riso":        (("Basmati rice", "Riso basmati"), "", "cereali_raffinati", 350, 7.5, 78, 0.6, 1.3, 90, ("g", 90)),
    "pollo":       (("Chicken breast", "Petto di pollo"), "", "carne_bianca", 110, 23, 0, 1.5, 0, 180, ("g", 180)),
    "tonno":       (("Tuna in water", "Tonno al naturale"), "", "pesce", 103, 25, 0, 0.6, 0, 120, ("g", 120)),
    "ceci":        (("Boiled chickpeas", "Ceci lessati"), "", "legumi", 120, 7, 17, 2.5, 6, 150, ("g", 150)),
    "lenticchie":  (("Boiled lentils", "Lenticchie lessate"), "", "legumi", 116, 9, 20, 0.4, 8, 150, ("g", 150)),
    "insalata":    (("Mixed salad", "Insalata mista"), "", "verdura", 20, 1.4, 2.5, 0.3, 1.8, 100, ("g", 100)),
    "zucchine":    (("Zucchini", "Zucchine"), "", "verdura", 17, 1.2, 3.1, 0.3, 1, 200, ("g", 200)),
    "pomodori":    (("Tomatoes", "Pomodori"), "", "verdura", 18, 0.9, 3.9, 0.2, 1.2, 150, ("g", 150)),
    "olio":        (("Extra virgin olive oil", "Olio extravergine d'oliva"), "", "grassi_aggiunti", 884, 0, 0, 100, 0, 15, ("g", 15)),
    "pane":        (("Wholemeal bread", "Pane integrale"), "", "cereali_integrali", 240, 9, 45, 2.5, 7, 80, ("g", 80)),
    "mozzarella":  (("Light mozzarella", "Mozzarella light"), "", "latticini", 165, 20, 1, 9, 0, 125, ("g", 125)),
    "salmone":     (("Salmon", "Salmone"), "", "pesce", 208, 20, 0, 13, 0, 170, ("g", 170)),
    "uova":        (("Eggs", "Uova"), "", "uova", 143, 12.6, 0.7, 9.5, 0, 165, ("pz", 3)),
    "patate":      (("Roast potatoes", "Patate al forno"), "", "altro", 93, 2.5, 21, 0.1, 2.2, 250, ("g", 250)),
    "manzo":       (("Beef steak", "Bistecca di manzo"), "", "carne_rossa", 150, 22, 0, 7, 0, 180, ("g", 180)),
    "crudo":       (("Prosciutto", "Prosciutto crudo"), "", "carne_lavorata", 270, 26, 0, 18, 0, 50, ("g", 50)),
    "pizza":       (("Pizza margherita", "Pizza margherita"), "", "piatto_misto", 250, 11, 33, 8, 2, 320, ("pz", 1)),
    "birra":       (("Lager beer", "Birra chiara"), "", "alcol", 43, 0.5, 3.6, 0, 0, 330, ("ml", 330)),
    "gelato":      (("Chocolate ice cream", "Gelato al cioccolato"), "", "dolci", 210, 3.5, 25, 11, 0, 100, ("g", 100)),
    "mela":        (("Apple", "Mela"), "", "frutta", 52, 0.3, 14, 0.2, 2.4, 180, ("pz", 1)),
    "mandorle":    (("Almonds", "Mandorle"), "", "frutta_secca", 579, 21, 22, 50, 12.5, 30, ("g", 30)),
    "barretta":    (("Protein bar", "Barretta proteica"), "Demo", "dolci", 380, 30, 35, 12, 5, 60, ("pz", 1)),
    "verdure":     (("Grilled vegetables", "Verdure grigliate"), "", "verdura", 45, 2, 6, 1.5, 3, 200, ("g", 200)),
}

BREAKFASTS = [["yogurt", "avena", "banana"], ["latte", "fette", "marmellata", "whey"], ["yogurt", "avena", "mela"]]
LUNCHES = [["pasta", "pomodori", "olio", "insalata"], ["riso", "pollo", "zucchine", "olio"],
           ["pasta", "ceci", "olio", "insalata"], ["pane", "tonno", "pomodori", "olio"], ["riso", "lenticchie", "verdure", "olio"]]
DINNERS = [["salmone", "patate", "insalata", "olio"], ["uova", "pane", "zucchine", "olio"],
           ["pollo", "verdure", "pane", "olio"], ["manzo", "insalata", "patate", "olio"], ["mozzarella", "pomodori", "pane", "olio"]]
SNACKS = [["mela", "mandorle"], ["barretta"], ["yogurt", "whey"], ["banana", "whey"]]


def item(key: str, rnd: random.Random) -> dict:
    (name_en, name_it), brand, group, kcal, p, c, f, fib, grams, (unit, amount) = FOODS[key]
    k = rnd.choice([0.9, 1, 1, 1.1]) if unit in ("g", "ml") and key != "olio" else 1
    g = round(grams * k)
    return {"kind": "food", "source": "db", "ref_id": f"demo-{key}", "name": tr(name_en, name_it), "brand": brand,
            "amount": round(amount * k) if unit in ("g", "ml") else amount, "unit": unit, "amount_g": g,
            "estimated_amount": unit == "pz", "food_group": group,
            "base_calories_100g": kcal, "base_protein_100g": p, "base_carbs_100g": c, "base_fat_100g": f,
            "base_fiber_100g": fib}


def supplements(api: Api) -> dict[str, dict]:
    """The supplements seeded at first start (in DEFAULT_LANGUAGE), by key, whatever their language."""
    keys = {"creatine": ("creatine", "creatina"), "omega": ("omega",), "vitd": ("d3",)}
    out = {}
    for i in api.call("GET", "/api/food/catalog")["items"]:
        name = i["name"].casefold()
        for key, words in keys.items():
            if any(w in name for w in words):
                out[key] = i
    return out


def seed_meals(api: Api, days: list[date]):
    supp = supplements(api)
    rnd = random.Random(9)
    meals = 0
    for d in days:
        weekend = d.weekday() >= 5
        plan = [("colazione", 7, 45, rnd.choice(BREAKFASTS)), ("pranzo", 13, 10, rnd.choice(LUNCHES)),
                ("cena", 20, 30, ["pizza", "birra"] if d.weekday() == 5 else rnd.choice(DINNERS))]
        if rnd.random() < 0.85:
            plan.append(("spuntino pomeriggio", 16, 30, rnd.choice(SNACKS)))
        if weekend and rnd.random() < 0.5:
            plan.append(("spuntino pomeriggio", 17, 0, ["gelato"]))
        if d.weekday() == 6 and rnd.random() < 0.6:
            plan[1] = ("pranzo", 13, 30, ["pasta", "crudo", "insalata", "olio"])
        for meal_type, hh, mm, foods in plan:
            if at(d, hh, mm) > datetime.now(LOCAL):
                continue                              # no meals in the future
            items = [item(k, rnd) for k in foods]
            text = ", ".join(f"{i['amount']:g} {tr('pc', 'pz') if i['unit'] == 'pz' else i['unit']} {i['name'].lower()}" for i in items)
            api.call("POST", "/api/meals", {"eaten_at": at(d, hh, mm, 15).replace(tzinfo=None).isoformat(),
                                            "meal_type": meal_type, "raw_text": text, "items": items})
            meals += 1
        # supplements: creatine almost always, omega 3 often, vitamin D every other day
        for key, chance, amount in (("creatine", 0.92, 5), ("omega", 0.75, 2), ("vitd", 0.5, 2000)):
            if key in supp and rnd.random() < chance:
                api.call("POST", f"/api/food/catalog/{supp[key]['id']}/apply",
                         {"day": d.isoformat(), "meal_type": "colazione", "amount": amount})
    api.call("POST", "/api/food/saved", {"name": tr("Protein breakfast", "Colazione proteica"), "meal_type": "colazione",
                                         "items": [item(k, random.Random(1)) for k in ["yogurt", "avena", "banana"]]})
    api.call("POST", "/api/food/saved", {"name": tr("Rice, chicken and zucchini", "Riso, pollo e zucchine"), "meal_type": "pranzo",
                                         "items": [item(k, random.Random(1)) for k in ["riso", "pollo", "zucchine", "olio"]]})
    for key in ("pane", "yogurt"):
        (en, it), brand, _g, kcal, p, c, f, fib, grams, (unit, amount) = FOODS[key]
        api.call("POST", "/api/food/catalog", {"name": tr(en, it), "kind": "food", "default_unit": "g", "default_amount": grams,
                                               "calories_100g": kcal, "protein_100g": p, "carbs_100g": c,
                                               "fat_100g": f, "fiber_100g": fib})
    print(f"  meals: {meals}, saved meals: 2, usual foods: 2, supplements")


def main():
    global LANG
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("base")
    ap.add_argument("token")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--lang", choices=("en", "it"), default="en")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    LANG = args.lang
    random.seed(args.seed)
    api = Api(args.base, args.token)
    api.call("PUT", "/api/language", {"language": LANG})
    today = datetime.now(LOCAL).date()
    days = [today - timedelta(days=args.days - 1 - k) for k in range(args.days)]
    print(f"Demo data from {days[0]} to {days[-1]} on {args.base} ({LANG})")
    seed_profile(api, days)
    seed_meals(api, days)
    print("Done.")


if __name__ == "__main__":
    main()
