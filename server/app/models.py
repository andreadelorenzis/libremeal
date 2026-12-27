from datetime import datetime, timezone

from pydantic import NaiveDatetime
from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def nutrients_column() -> Column:
    """Declared nutrients per 100 g as JSON (food/nutrients.py); NULL = never looked up."""
    return Column(JSON(none_as_null=True), nullable=True)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# types that count as a run: only these end up in the Runs page, in records and in best efforts
RUN_TYPES = ("running", "treadmill")


class Meal(SQLModel, table=True):
    """A meal confirmed in the app. eaten_at in UTC (naive)."""
    id: int | None = Field(default=None, primary_key=True)
    eaten_at: NaiveDatetime = Field(index=True)
    meal_type: str | None = None             # colazione | spuntino mattina | pranzo | spuntino pomeriggio | cena | spuntino sera
    raw_text: str = ""                       # original sentence, written or dictated
    source: str = "dashboard"
    saved_meal_id: int | None = None         # logged from a saved meal (for the most used meals)
    created_at: NaiveDatetime = Field(default_factory=utcnow)


class MealItem(SQLModel, table=True):
    """A food or supplement of a meal. The final_* values are recomputed by the server."""
    id: int | None = Field(default=None, primary_key=True)
    meal_id: int = Field(foreign_key="meal.id", index=True, ondelete="CASCADE")
    kind: str = "food"                       # food | supplement
    source: str = "db"                       # db (food DB) | catalog (personal catalog)
    ref_id: str | None = None                # barcode / FDC id / "catalog:<id>"
    name: str
    brand: str | None = None
    amount: float                            # amount as said by the user
    unit: str = "g"                          # g | mg | ml | capsule | UI ...
    amount_g: float = 0                      # grams used for the computations
    estimated_amount: bool = False           # grams estimated from "1 banana", "2 fette"...
    food_group: str = ""                     # food/groups.py GROUPS; "" = to classify
    base_calories_100g: float = 0
    base_protein_100g: float = 0
    base_carbs_100g: float = 0
    base_fat_100g: float = 0
    base_fiber_100g: float = 0
    base_nutrients: dict | None = Field(default=None, sa_column=nutrients_column())
    est_nutrients: dict | None = Field(default=None, sa_column=nutrients_column())    # AI estimates of the others (food/estimates.py)
    calories: float = 0
    protein: float = 0
    carbs: float = 0
    fat: float = 0
    fiber: float = 0


class CatalogItem(SQLModel, table=True):
    """Personal catalog: supplements and usual foods, searched before the food DB."""
    id: int | None = Field(default=None, primary_key=True)
    name: str
    aliases: str = ""                        # comma-separated
    kind: str = "supplement"                 # food | supplement
    default_unit: str = "g"
    default_amount: float = 0                # fixed dose (supplements) or usual serving; 0 = not given
    food_group: str = ""
    calories_100g: float = 0
    protein_100g: float = 0
    carbs_100g: float = 0
    fat_100g: float = 0
    fiber_100g: float = 0
    nutrients_100g: dict | None = Field(default=None, sa_column=nutrients_column())   # typed by hand; NULL = those of ref_id
    est_nutrients: dict | None = Field(default=None, sa_column=nutrients_column())    # AI estimates, from the meal it was saved from
    notes: str = ""                          # e.g. "1 capsula ≈ 1 g", the AI reads it too
    ref_id: str | None = None                # barcode / FDC id of the food database, when saved from a meal
    brand: str | None = None


class SavedMeal(SQLModel, table=True):
    """Saved meal («I miei pasti»), to log again with one tap."""
    id: int | None = Field(default=None, primary_key=True)
    name: str
    meal_type: str | None = None             # type suggested when it is logged
    notes: str = ""
    use_count: int = 0
    last_used_at: NaiveDatetime | None = None
    created_at: NaiveDatetime = Field(default_factory=utcnow)


class SavedMealItem(SQLModel, table=True):
    """Item of a saved meal: same fields as MealItem, without the final values (recomputed when logging)."""
    id: int | None = Field(default=None, primary_key=True)
    saved_meal_id: int = Field(foreign_key="savedmeal.id", index=True, ondelete="CASCADE")
    kind: str = "food"
    source: str = "db"
    ref_id: str | None = None
    name: str
    brand: str | None = None
    amount: float
    unit: str = "g"
    amount_g: float = 0
    estimated_amount: bool = False
    food_group: str = ""
    base_calories_100g: float = 0
    base_protein_100g: float = 0
    base_carbs_100g: float = 0
    base_fat_100g: float = 0
    base_fiber_100g: float = 0
    base_nutrients: dict | None = Field(default=None, sa_column=nutrients_column())
    est_nutrients: dict | None = Field(default=None, sa_column=nutrients_column())    # AI estimates of the others (food/estimates.py)


class FoodAnalysis(SQLModel, table=True):
    """Analysis of a meal text, run in the background: survives page reload and tab switch.

    running → done | error; closed when the draft is saved or discarded (or replaced by a new analysis).
    """
    id: int | None = Field(default=None, primary_key=True)
    status: str = Field(default="running", index=True)
    query: str = ""
    steps: str = "[]"                        # JSON [{icon, text, level, t}]
    result: str = ""                         # JSON {"meals": [...]} from day.plan_meals
    draft: str = ""                          # JSON of the draft edited in the preview (client format)
    error: str = ""
    created_at: NaiveDatetime = Field(default_factory=utcnow)
    updated_at: NaiveDatetime = Field(default_factory=utcnow)


class PlanMeal(SQLModel, table=True):
    """A meal planned for a day (food/plan.py). One per day and meal type; nothing is in the diary until it is logged."""
    __table_args__ = (UniqueConstraint("day", "meal_type"),)
    id: int | None = Field(default=None, primary_key=True)
    day: str = Field(index=True)             # local ISO date
    meal_type: str
    name: str
    notes: str = ""                          # how to prepare it
    items: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))    # as SavedMealItem
    logged_meal_id: int | None = None        # the meal it became, when logged


class FoodPrice(SQLModel, table=True):
    """Price of a food per kg (or litre), for the plan's shopping list. The user's correction is never overwritten."""
    key: str = Field(primary_key=True)       # estimates.food_key
    name: str = ""
    per_kg: float
    source: str = "ai"                       # ai | user
    updated_at: NaiveDatetime = Field(default_factory=utcnow)


class Setting(SQLModel, table=True):
    """App settings saved on the server (e.g. goals, language, models), as JSON."""
    key: str = Field(primary_key=True)
    value: str = ""
    updated_at: NaiveDatetime = Field(default_factory=utcnow)


class NutritionReport(SQLModel, table=True):
    """Weekly nutrition report (report.py)."""
    id: int | None = Field(default=None, primary_key=True)
    week_start: str = Field(unique=True, index=True)
    model_id: str = ""
    content: str = ""
    usage: str = ""
    created_at: NaiveDatetime = Field(default_factory=utcnow)


class WeightEntry(SQLModel, table=True):
    """Body weight (kg), for protein in g/kg and the weight trend of the goal score. One per day: the Settings
    field saves the value of the day."""
    id: int | None = Field(default=None, primary_key=True)
    day: str = Field(unique=True, index=True)   # local ISO date
    value: float
    waist_cm: float | None = None               # optional, Progress section (weight.py)
    body_fat_pct: float | None = None


class WaterEntry(SQLModel, table=True):
    """Water drunk (water.py): one row per glass or bottle. at in UTC (naive)."""
    id: int | None = Field(default=None, primary_key=True)
    at: NaiveDatetime = Field(index=True)
    ml: int


class Proposal(SQLModel, table=True):
    """A change proposed by an MCP client (proposals.py): applied only when the user approves it in the app."""
    id: int | None = Field(default=None, primary_key=True)
    tool: str
    args: str = "{}"                         # JSON: the arguments frozen by the preview, applied as they are
    title: str = ""
    details: str = "[]"                      # JSON list of lines shown in the app
    status: str = Field(default="pending", index=True)   # pending | approved | rejected | failed
    result: str = ""                         # JSON of what was done, or the error
    created_at: NaiveDatetime = Field(default_factory=utcnow)
    decided_at: NaiveDatetime | None = None
