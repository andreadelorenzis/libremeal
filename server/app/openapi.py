"""The published API schema (/openapi.json, browsable at /docs): endpoints grouped by tag, with the integration ones
apart from the web app's internals. Documented in docs/api.md."""
from fastapi.openapi.utils import get_openapi

# (path prefix, tag): the first match wins
TAGS = [
    ("/api/food/analyses", "internal"), ("/api/food/analyze", "internal"), ("/api/food/transcribe", "internal"),
    ("/api/food/photo", "internal"), ("/api/food/groups", "internal"), ("/api/log_meal", "internal"),
    ("/api/backups", "internal"), ("/api/ai-models", "internal"), ("/api/language", "internal"), ("/api/login", "internal"),
    ("/api/logout", "internal"),
    ("/api/meal-items", "meals"), ("/api/meals", "meals"),
    ("/api/food/search", "foods"), ("/api/food/foods", "foods"), ("/api/food/images", "foods"),
    ("/api/food/catalog", "my foods"), ("/api/food/saved", "my foods"),
    ("/api/food/goals", "goals"), ("/api/profile", "goals"),
    ("/api/food/stats", "insights"), ("/api/food/score", "insights"), ("/api/nutrition", "insights"),
    ("/api/water", "water"), ("/api/weight", "weight"), ("/api/proposals", "proposals"), ("/api/plan", "plan"),
    ("/api/prefs", "settings"), ("/api/config", "settings"), ("/api/health", "settings"),
]
DESCRIPTIONS = {
    "meals": "The diary: meals and their foods. Stable.",
    "foods": "The food database: search, exact lookup by barcode, product photos. Stable.",
    "my foods": "The user's own foods, supplements and saved meals, and logging them. Stable.",
    "goals": "Nutrition goals, daily progress and the body weight shortcut. Stable.",
    "insights": "Trends, diet score, frequent foods, supplements, weekly reports.",
    "water": "Water drunk, against the daily goal.",
    "weight": "Weight history, moving average, weekly rate and progress.",
    "proposals": "Changes proposed by MCP clients, approved or rejected by the user.",
    "plan": "Meal plan of the week, shopping list and prices.",
    "settings": "Server status and app preferences.",
    "internal": "Used by the web app only (analysis jobs, voice, photos, backups, models): may change at any release.",
}


def tag_of(path: str) -> str:
    return next((tag for prefix, tag in TAGS if path.startswith(prefix)), "internal")


def install(app):
    def openapi():
        if app.openapi_schema:
            return app.openapi_schema
        schema = get_openapi(title=app.title, version=app.version, routes=app.routes,
                             description="LibreMeal's REST API: the web app uses nothing else. Guide and examples: "
                                         "https://libremeal.org/api/ . Writes need `Authorization: Bearer <APP_TOKEN>`.")
        for path, ops in schema.get("paths", {}).items():
            for op in ops.values():
                op["tags"] = [tag_of(path)]
        names = [t for _p, t in TAGS]
        schema["tags"] = [{"name": t, "description": DESCRIPTIONS[t]} for t in dict.fromkeys(names + ["internal"])]
        schema.setdefault("components", {})["securitySchemes"] = {"bearer": {"type": "http", "scheme": "bearer"}}
        app.openapi_schema = schema
        return schema
    app.openapi = openapi
