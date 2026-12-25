import os
import secrets
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route
from sqlmodel import Session

from . import ai_keys, ai_models, assets, backup, claude_setup, config, food, goals, i18n, prefs, proposals, report, water, weight
from .db import get_engine
from .deps import token_cookie_ok, token_required
from .errors import ServiceError
from .food.routes import router as food_router
from .food.tiers import router as tiers_router

try:
    from . import mcp_server
except ImportError:                              # the Android app is built without the mcp package
    mcp_server = None

VERSION = os.environ.get("APP_VERSION", "dev")          # from the release tag (Dockerfile, release workflow)


def _warmup_food():
    try:
        from .food.search import warmup
        warmup()
    except Exception as e:
        print(f"[food] embedding model not loaded: {e}")


@asynccontextmanager
async def lifespan(_app):
    ai_keys.apply()                              # Android app: the keys saved in Settings
    get_engine()
    from .food import jobs
    from .food.saved import backfill_catalog_refs
    with Session(get_engine()) as s:
        jobs.recover(s)
        backfill_catalog_refs(s)
    if food.db_ready():                       # the embedding model warms up even without an AI model
        threading.Thread(target=_warmup_food, daemon=True).start()
        if config.FOOD_GROUPS_AUTO:
            from .food.groups import start_backfill
            start_backfill()
    assets.start()                               # food DB, if missing in data/
    report.start_scheduler()
    backup.start_scheduler()
    claude_setup.start()                         # Claude Code, if INSTALL_CLAUDE_CODE=true and missing
    if mcp_server is None:
        yield
        return
    async with mcp_server.endpoint.lifespan():   # MCP server on /mcp (mcp_server.py)
        yield


app = FastAPI(title="LibreMeal", version=VERSION, lifespan=lifespan)
app.include_router(food_router)
app.include_router(goals.router)
app.include_router(report.router)
app.include_router(ai_models.router)
app.include_router(ai_keys.router)
app.include_router(tiers_router)
app.include_router(i18n.router)
app.include_router(backup.router)
app.include_router(prefs.router)
app.include_router(water.router)
app.include_router(weight.router)
app.include_router(proposals.router)

from . import openapi  # noqa: E402
openapi.install(app)


OPEN_PATHS = {"/api/health", "/api/config"}


@app.middleware("http")
async def token_for_reads(request: Request, call_next):
    """TOKEN_FOR_READS: reads need the token as well, as a Bearer header or as the lm_token cookie that the Android app
    puts in its WebView."""
    path = request.url.path
    if config.TOKEN_FOR_READS and path.startswith("/api/") and path not in OPEN_PATHS:
        expected = f"Bearer {config.APP_TOKEN}".encode()
        bearer = config.APP_TOKEN and secrets.compare_digest(request.headers.get("authorization", "").encode(), expected)
        if not (bearer or token_cookie_ok(request)):
            return JSONResponse(status_code=401, content={"detail": "Invalid token"})
    return await call_next(request)


@app.exception_handler(ServiceError)
async def service_error(_request: Request, exc: ServiceError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


@app.get("/api/config")
def get_config(request: Request):
    return {"version": VERSION, "timezone": str(config.LOCAL_TZ), "language": i18n.current(),
            "food_enabled": food.enabled(), "food_db_ready": food.db_ready(),
            "transcribe": food.can_transcribe(),
            "downloads": [] if config.ON_DEVICE else assets.status(), "on_device": config.ON_DEVICE,
            "token_required": (config.TOKEN_FOR_READS and not token_cookie_ok(request)) or token_required(request)}


@app.get("/api/health")
def health():
    return {"ok": True, "version": VERSION}


class WebFiles(StaticFiles):
    """Web app files with "no-cache": the browser rechecks them at every opening (304 response if unchanged),
    so after an update it is not left with an old JS module and a new index.html, or vice versa."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


# MCP endpoint (POST /mcp), before the static app
if mcp_server is not None:
    app.router.routes.append(Route("/mcp", endpoint=mcp_server.endpoint))
    app.router.routes.append(Route("/mcp/", endpoint=mcp_server.endpoint))

# the static web app must be mounted last, so it does not shadow /api
app.mount("/", WebFiles(directory=config.WEB_DIR, html=True), name="web")
