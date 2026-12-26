"""Who may use the API.

- At home (a private address, no proxy or tunnel in between, NO_TOKEN_ON_LAN=true): no token.
- From anywhere else: every /api request needs APP_TOKEN, reads included. Either as a Bearer header (scripts) or once
  per device through /api/login, which leaves a cookie: links and images (CSV export, product photos) carry it too.

The check is in guard(), called by a middleware for every /api request (main.py), so a new endpoint is protected
without having to remember it. Not detectable: a port forwarded to Docker Desktop, where every request looks local
(docs/self-hosting.md, Security).
"""
import hashlib
import hmac
import ipaddress
import secrets
import threading
import time

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import config

COOKIE = "lm_token"
COOKIE_DAYS = 400                                 # the longest browsers accept
OPEN_PATHS = {"/api/health", "/api/config", "/api/login"}
EXAMPLE_TOKEN = "change-me"                       # the one of .env.example: known to everybody
# added by reverse proxies and tunnels (Caddy, Traefik, Cloudflare, tailscale serve...): behind them every request
# comes from a private address, wherever it was sent from
PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip", "forwarded", "via",
                 "cf-connecting-ip", "true-client-ip", "tailscale-user-login")
HOME_SUFFIXES = (".local", ".lan", ".home", ".internal", ".home.arpa", ".localhost", ".fritz.box")


def _ip(text: str):
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def is_private_client(request: Request) -> bool:
    """Request from this PC or from a private network (home LAN)."""
    ip = _ip(request.client.host if request.client else "")
    return ip is not None and (ip.is_loopback or ip.is_private)


def _home_host(request: Request) -> bool:
    """The address in the browser is a home one: a private IP, a bare name, .local and the like. A public name or IP
    means the request came through a proxy or an open port (or a website pointing its name at this server)."""
    host = (request.url.hostname or "").lower().rstrip(".")
    ip = _ip(host.strip("[]"))
    if ip is not None:
        return ip.is_loopback or ip.is_private
    return "." not in host or host.endswith(HOME_SUFFIXES)


def at_home(request: Request) -> bool:
    return is_private_client(request) and _home_host(request) and not any(h in request.headers for h in PROXY_HEADERS)


# ---------- token and session cookie ----------

def _same(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode(), b.encode())


def _session() -> str:
    """Value of the cookie: it follows from the token, so changing APP_TOKEN signs every device out."""
    return hmac.new(config.APP_TOKEN.encode(), b"libremeal-session-1", hashlib.sha256).hexdigest()


def cookie_ok(request: Request) -> bool:
    cookie = request.cookies.get(COOKIE, "")
    if not config.APP_TOKEN:
        return False
    # the Android app puts its own token, new at every start, in the WebView's cookie
    return _same(cookie, _session()) or (config.ON_DEVICE and _same(cookie, config.APP_TOKEN))


def token_required(request: Request) -> bool:
    """This request needs a token it does not carry in the cookie."""
    return not (config.NO_TOKEN_ON_LAN and at_home(request)) and not cookie_ok(request)


def require_token(authorization: str = Header(default="")):
    if not config.APP_TOKEN:
        raise HTTPException(503, "APP_TOKEN is not set on the server")
    if not _same(authorization, f"Bearer {config.APP_TOKEN}"):
        raise HTTPException(401, "Invalid token")


def require_dashboard(request: Request, authorization: str = Header(default="")):
    """Operations done from the web app: with NO_TOKEN_ON_LAN, no token is needed from the private network."""
    if token_required(request):
        require_token(authorization)


# ---------- wrong tokens ----------
# after MAX_WRONG different wrong tokens from an address, that address waits. Different: a device with an old token
# repeats the same one in every request, and must not lock its owner out.
MAX_WRONG = 10
WINDOW_S = 15 * 60
_wrong: dict[str, dict[str, float]] = {}
_lock = threading.Lock()


def _source(request: Request) -> str:
    """The address to count on: behind a proxy, the last X-Forwarded-For, the one the proxy itself wrote."""
    if is_private_client(request) and (forwarded := request.headers.get("x-forwarded-for")):
        return forwarded.split(",")[-1].strip()[:64]
    return request.client.host if request.client else ""


def _recent(source: str) -> dict[str, float]:
    limit = time.monotonic() - WINDOW_S
    return {k: t for k, t in _wrong.get(source, {}).items() if t > limit}


def _blocked(source: str) -> bool:
    with _lock:
        return len(_recent(source)) >= MAX_WRONG


def _count_wrong(source: str, secret: str):
    with _lock:
        _wrong[source] = {**_recent(source), hashlib.sha256(secret.encode()).hexdigest(): time.monotonic()}
        while len(_wrong) > 2000:
            _wrong.pop(next(iter(_wrong)))


def _check(request: Request, ok: bool, secret: str):
    """Raises unless the credentials are right; `secret` is what was sent ("" = nothing)."""
    from .i18n import tr                         # i18n imports this module
    if not config.APP_TOKEN or config.APP_TOKEN == EXAMPLE_TOKEN:
        raise HTTPException(503, tr("To use LibreMeal from outside your home network, set APP_TOKEN in the .env file "
                                    "to a long random text and restart it",
                                    "Per usare LibreMeal da fuori casa imposta APP_TOKEN nel file .env con un testo "
                                    "lungo e casuale, poi riavvialo"))
    source = _source(request)
    # in the Android app every program on the phone has the same address: one could lock the app out of itself. The
    # token there is long and random, so there is nothing to guess
    if not config.ON_DEVICE and _blocked(source):
        raise HTTPException(429, tr("Too many wrong tokens: try again in 15 minutes",
                                    "Troppi token sbagliati: riprova tra 15 minuti"))
    if not ok:
        if secret:
            _count_wrong(source, secret)
        raise HTTPException(401, "Invalid token")


def guard(request: Request):
    """For every /api request."""
    path = request.url.path
    if not path.startswith("/api/") or path in OPEN_PATHS or (config.NO_TOKEN_ON_LAN and at_home(request)):
        return
    sent = request.headers.get("authorization", "")
    ok = cookie_ok(request) or (bool(config.APP_TOKEN) and _same(sent, f"Bearer {config.APP_TOKEN}"))
    _check(request, ok, sent or request.cookies.get(COOKIE, ""))


# ---------- login ----------

class LoginIn(BaseModel):
    token: str = Field(max_length=500)


router = APIRouter(prefix="/api")


@router.post("/login")
def login(payload: LoginIn, request: Request, response: Response):
    """Checks the token and remembers this device with a cookie."""
    _check(request, bool(config.APP_TOKEN) and _same(payload.token, config.APP_TOKEN), payload.token)
    https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto", "").split(",")[-1].strip())
    response.set_cookie(COOKIE, _session(), max_age=COOKIE_DAYS * 86400, httponly=True, samesite="strict", secure=https)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, httponly=True, samesite="strict")
    return {"ok": True}
