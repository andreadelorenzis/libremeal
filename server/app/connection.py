"""The Android app used with a LibreMeal server instead of its own diary (ON_DEVICE).

Connected, the app's own server forwards everything to the other one, web pages included: the page always matches the
version of its server, and for the WebView it still comes from 127.0.0.1, where the live camera and the microphone work
even if the server has no HTTPS. The diary on the phone is not touched, and is there again after disconnecting.

Never forwarded: /api/app/* (this file) and /api/health (MainActivity waits for it). The server's token is kept in
data/server.json, readable only by the app and left out of Android's backup and of the exported file; the page never
sees it. Every forwarded request needs the app's own token, so other apps on the phone cannot use the connection.
"""
import html
import ipaddress
import json
import os
import re
from http.cookiejar import CookieJar, DefaultCookiePolicy
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import config
from .deps import HOME_SUFFIXES, cookie_ok, require_dashboard
from .i18n import tr

MIN_VERSION = (0, 4, 0)                          # the first whose Settings can go back to the phone's diary
MAX_SERVERS = 10                                 # remembered, to choose from a menu
TIMEOUT = httpx.Timeout(60, connect=6, read=330)  # an analysis with a local model can think for minutes
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
              "transfer-encoding", "upgrade"}
# the page's address and credentials are the phone's: the server gets its own
NOT_SENT = HOP_BY_HOP | {"host", "cookie", "authorization", "origin", "referer", "x-requested-with"}
NOT_RETURNED = HOP_BY_HOP | {"set-cookie", "strict-transport-security", "alt-svc", "clear-site-data"}

_transport: httpx.AsyncBaseTransport | None = None      # tests swap in the other server
_saved: dict | None = None                       # cache of the file
_client: httpx.AsyncClient | None = None


# ---------- the saved connection ----------

def _path():
    return config.DATA_DIR / "server.json"


def _read() -> dict:
    """{"active": url or "", "servers": [{"url", "token"}, ...]}, the last one used first."""
    global _saved
    if _saved is None:
        try:
            saved = json.loads(_path().read_text(encoding="utf-8"))
            servers = [{"url": str(x["url"]), "token": str(x["token"])} for x in saved["servers"]]
            _saved = {"active": str(saved["active"]), "servers": servers}
        except (OSError, ValueError, KeyError, TypeError):
            _saved = {"active": "", "servers": []}
    return _saved


def _known(url: str) -> dict | None:
    return next((x for x in _read()["servers"] if x["url"] == url), None)


def current() -> dict | None:
    """{"url", "token"} of the server the app is connected to, None with the diary on the phone."""
    if not config.ON_DEVICE:
        return None
    active = _read()["active"]
    return _known(active) if active else None


def reset_cache():
    global _saved
    _saved = None


def _write(active: str, servers: list[dict]):
    tmp = _path().with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        json.dump({"active": active, "servers": servers[:MAX_SERVERS]}, f)
    os.replace(tmp, _path())
    reset_cache()


def _use(url: str, token: str):
    """Connects to this server, now the first of the remembered ones."""
    _write(url, [{"url": url, "token": token}] + [x for x in _read()["servers"] if x["url"] != url])


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=TIMEOUT, transport=_transport, trust_env=False,
                                    cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])))    # keeps none
    return _client


async def close():
    if _client is not None:
        await _client.aclose()


# ---------- connecting ----------

def _is_home(host: str) -> bool:
    """Where plain HTTP is acceptable: the home network, or Tailscale, which encrypts by itself."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith((*HOME_SUFFIXES, ".ts.net"))
    return ip.is_private or ip.is_loopback or (ip.version == 4 and ip in TAILSCALE)


def clean_url(text: str) -> str:
    """"192.168.1.20:8080" → "http://192.168.1.20:8080"; what was copied from the browser loses "/#/settings"."""
    bad = HTTPException(400, tr("Address not valid. Example: http://192.168.1.20:8080",
                                "Indirizzo non valido. Esempio: http://192.168.1.20:8080"))
    text = text.strip()
    given = re.match(r"(?i)https?://", text)
    if not given and "://" in text:
        raise bad
    try:
        u = urlsplit(text if given else f"http://{text}")
        host, port = (u.hostname or "").rstrip("."), u.port
    except ValueError:
        raise bad from None
    if not host or u.username or u.password or re.search(r"[\s\\]", text):
        raise bad
    scheme = u.scheme.lower() if given else ("http" if _is_home(host) else "https")
    if scheme == "http" and not _is_home(host):
        raise HTTPException(400, tr("Outside your home network the address must start with https://, or your token and diary could be read on the way",
                                    "Fuori dalla rete di casa l'indirizzo deve iniziare con https://, altrimenti token e diario potrebbero essere letti lungo il percorso"))
    name = f"[{host}]" if ":" in host else host
    return f"{scheme}://{name}{f':{port}' if port else ''}{u.path.removesuffix('/index.html').rstrip('/')}"


def _too_old(version: str) -> bool:
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", version)
    return bool(m) and tuple(map(int, m.groups())) < MIN_VERSION       # "dev" = built from the source


def _unreachable(url: str) -> HTTPException:
    return HTTPException(502, tr(f"{url} does not answer. Is the server on, and the phone on the same network?",
                                 f"{url} non risponde. Il server è acceso, e il telefono è sulla stessa rete?"))


async def _login(url: str, token: str):
    """Raises unless the server accepts the token."""
    r = await _http().post(f"{url}/api/login", json={"token": token})
    if r.status_code == 401:
        raise HTTPException(400, tr("The server does not accept this token", "Il server non accetta questo token"))
    if r.status_code != 200:
        try:
            detail = str(r.json()["detail"])
        except (ValueError, KeyError, TypeError):
            detail = f"HTTP {r.status_code}"
        raise HTTPException(400, detail)


async def check(url: str, token: str) -> str:
    """The address to use (after a redirect to HTTPS, for example), once it is a LibreMeal that lets us in."""
    not_ours = HTTPException(400, tr(f"No LibreMeal at {url}", f"Nessun LibreMeal su {url}"))
    try:
        r = await _http().get(f"{url}/api/health", follow_redirects=True)
        final = str(r.url)
        try:
            health = r.json()
            version = str(health["version"])
        except (ValueError, KeyError, TypeError):
            raise not_ours from None
        if r.status_code != 200 or not final.endswith("/api/health"):
            raise not_ours
        if health.get("on_device"):
            raise HTTPException(400, tr("This is the address of the app itself: enter your server's",
                                        "Questo è l'indirizzo dell'app stessa: scrivi quello del tuo server"))
        if _too_old(version):
            raise HTTPException(400, tr(f"The server has version {version}: update it to 0.4.0 or later",
                                        f"Il server ha la versione {version}: aggiornalo alla 0.4.0 o successiva"))
        url = clean_url(final.removesuffix("/api/health"))
        if token:
            await _login(url, token)
        else:
            conf = (await _http().get(f"{url}/api/config")).json()
            if "version" not in conf:            # what a stranger gets
                raise HTTPException(400, tr("This server asks for its token: it is APP_TOKEN in its .env file",
                                            "Questo server chiede il token: è APP_TOKEN nel suo file .env"))
        return url
    except httpx.HTTPError as e:
        print(f"[connection] {url}: {e!r}", flush=True)
        if "CERTIFICATE_VERIFY_FAILED" in str(e):
            raise HTTPException(502, tr("The server's HTTPS certificate is not valid for this address",
                                        "Il certificato HTTPS del server non è valido per questo indirizzo")) from None
        raise _unreachable(url) from None
    except ValueError:
        raise not_ours from None


def _on_device():
    if not config.ON_DEVICE:
        raise HTTPException(404, "Only in the Android app")


class ServerIn(BaseModel):
    url: str = Field(max_length=500)
    token: str | None = Field(None, max_length=500)      # None: the one remembered for this address
    moved: bool = False                          # the current server at a new address: same token


router = APIRouter(prefix="/api/app", dependencies=[Depends(_on_device), Depends(require_dashboard)])


def state() -> dict:
    server = current()
    return {"mode": "server" if server else "phone", "url": server["url"] if server else "",
            "servers": [{"url": x["url"], "has_token": bool(x["token"])} for x in _read()["servers"]]}


@router.get("/connection")
async def get_connection():
    return state()


@router.put("/connection")
async def connect(payload: ServerIn):
    url = clean_url(payload.url)
    token = (payload.token or "").strip()
    if not token:
        token = (_known(url) or (current() if payload.moved else None) or {"token": ""})["token"]
    _use(await check(url, token), token)
    return state()


@router.delete("/connection")
async def disconnect():
    """Back to the diary on the phone. The server stays among the remembered ones."""
    _write("", _read()["servers"])
    return state()


@router.delete("/servers")
async def forget(url: str):
    """Forgets a server and its token."""
    if url == _read()["active"]:
        raise HTTPException(400, tr("The app is connected to this server", "L'app è collegata a questo server"))
    _write(_read()["active"], [x for x in _read()["servers"] if x["url"] != url])
    return state()


# ---------- forwarding ----------

def _local(path: str) -> bool:
    return path == "/api/health" or path.startswith("/api/app/")


async def forward(request: Request, server: dict) -> Response:
    path = request.scope.get("raw_path", request.url.path.encode()).decode("latin-1").split("?")[0]
    page = request.method == "GET" and path in ("/", "/index.html")
    if path == "/api/login" and request.method == "POST":      # the server wants a token, or no longer the saved one
        return await _new_token(request, server)
    headers = [(k, v) for k, v in request.headers.items() if k not in NOT_SENT]
    if server["token"]:
        headers.append(("authorization", f"Bearer {server['token']}"))
    has_body = "content-length" in request.headers or "transfer-encoding" in request.headers
    query = f"?{request.url.query}" if request.url.query else ""
    try:
        req = _http().build_request(request.method, f"{server['url']}{path}{query}", headers=headers,
                                    content=request.stream() if has_body else None)
        r = await _http().send(req, stream=True)
    except httpx.HTTPError as e:
        print(f"[connection] {request.method} {path}: {e!r}", flush=True)
        return _error_page(server) if page else _json_error(_unreachable(server["url"]))
    try:
        if page and (r.status_code >= 300 and r.status_code != 304):     # a tunnel or proxy whose server is off
            await r.aclose()
            return _error_page(server)
        if path == "/api/config" and r.status_code == 200:
            conf = json.loads(await r.aread())
            conf["app"] = state()
            conf["token_required"] = "version" not in conf      # the page has no token, and needs none if ours is good
            return JSONResponse(conf, headers={"Cache-Control": "no-store"})
    except (httpx.HTTPError, ValueError, TypeError):
        await r.aclose()
        return _json_error(_unreachable(server["url"]))
    out = StreamingResponse(_body(r), status_code=r.status_code)
    kept = [(k.lower(), v) for k, v in r.headers.multi_items() if k.lower() not in NOT_RETURNED]
    if path.startswith("/api/"):                 # a product can have another photo on the phone
        kept = [(k, v) for k, v in kept if k != "cache-control"] + [("cache-control", "no-cache")]
    kept = [(k, v.removeprefix(server["url"]) or "/") if k == "location" else (k, v) for k, v in kept]
    out.raw_headers = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in kept]
    return out


async def _body(r: httpx.Response):
    try:
        async for chunk in r.aiter_raw():        # as it arrives (the analysis steps), still compressed if it was
            yield chunk
    finally:
        await r.aclose()


def _json_error(e: HTTPException) -> JSONResponse:
    return JSONResponse({"detail": e.detail}, status_code=e.status_code)


async def _new_token(request: Request, server: dict) -> Response:
    """The page's own token dialog: a right one is saved here, instead of in a cookie."""
    try:
        token = str(json.loads(await request.body())["token"]).strip()
        r = await _http().post(f"{server['url']}/api/login", json={"token": token})
    except httpx.HTTPError:
        return _json_error(_unreachable(server["url"]))
    except (ValueError, KeyError, TypeError):
        return JSONResponse({"detail": "token missing"}, status_code=422)
    if r.status_code == 200:
        _use(server["url"], token)
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))


class Forward:
    """ASGI middleware, before everything else."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or _local(scope["path"]) or not (server := current()):
            return await self.app(scope, receive, send)
        request = Request(scope, receive)
        if cookie_ok(request) or request.headers.get("authorization", "") == f"Bearer {config.APP_TOKEN}":
            response = await forward(request, server)
        else:
            response = JSONResponse({"detail": "Invalid token"}, status_code=401)
        await response(scope, receive, send)


# ---------- the page when the server does not answer ----------

def _error_page(server: dict) -> HTMLResponse:
    e = html.escape
    text = {
        "TITLE": tr("Your server does not answer", "Il tuo server non risponde"),
        "TEXT": tr("Check that it is on and that the phone is on the same network. Away from home you need Tailscale or an HTTPS address.",
                   "Controlla che sia acceso e che il telefono sia sulla stessa rete. Fuori casa serve Tailscale o un indirizzo HTTPS."),
        "RETRY": tr("Try again", "Riprova"),
        "ADDRESS": tr("Has its address changed?", "È cambiato l'indirizzo?"),
        "SAVE": tr("Connect", "Collega"),
        "PHONE": tr("Use the diary on this phone", "Usa il diario su questo telefono"),
        "NOTE": tr("It is separate from the one on the server. You can connect again in Settings.",
                   "È separato da quello sul server. Puoi ricollegarti dalle Impostazioni."),
        "URL": server["url"],
        "OTHERS": tr("Servers already used", "Server già usati"),
    }
    page = ERROR_PAGE
    for k, v in text.items():
        page = page.replace(f"%{k}%", e(v, quote=True))
    urls = [x["url"] for x in _read()["servers"]]
    menu = "".join(f"<option{' selected' if u == server['url'] else ''}>{e(u)}</option>" for u in urls)
    page = page.replace("<!--menu-->", f'<select id="servers" aria-label="{e(text["OTHERS"])}">{menu}</select>' if len(urls) > 1 else "")
    return HTMLResponse(page, status_code=502, headers={"Cache-Control": "no-store"})


ERROR_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>LibreMeal</title><style>
:root { color-scheme: light dark; --bg: #f4f7f5; --panel: #fff; --ink: #111816; --muted: #56635c; --rule: #0002; --green: #2f9e44; }
@media (prefers-color-scheme: dark) { :root { --bg: #0d1115; --panel: #161c23; --ink: #eef3f0; --muted: #9aa7a0; --rule: #fff2; --green: #51cf66; } }
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 20px; background: var(--bg); color: var(--ink); font: 16px/1.5 system-ui, sans-serif; }
main { max-width: 420px; width: 100%; background: var(--panel); border: 1px solid var(--rule); border-radius: 16px; padding: 24px; }
h1 { font-size: 21px; margin: 0 0 8px; } p { color: var(--muted); margin: 0 0 16px; overflow-wrap: anywhere; } small { color: var(--muted); }
button, input, select { font: inherit; width: 100%; padding: 12px; border-radius: 10px; border: 1px solid var(--rule); background: var(--panel); color: inherit; }
button { font-weight: 600; } .main { background: var(--green); color: #06210d; border: 0; }
form { display: grid; gap: 8px; margin: 22px 0; padding: 18px 0; border: solid var(--rule); border-width: 1px 0; }
#err { color: #e5484d; margin: 0; } #err:empty { display: none; }
</style></head><body><main>
<h1>%TITLE%</h1><p><b>%URL%</b></p><p>%TEXT%</p>
<button class="main" id="retry">%RETRY%</button>
<form><label for="url">%ADDRESS%</label><!--menu--><input id="url" type="url" value="%URL%" required autocapitalize="off" autocomplete="off" spellcheck="false">
<p id="err" role="alert"></p><button>%SAVE%</button></form>
<button id="phone">%PHONE%</button><small>%NOTE%</small>
</main><script>
const err = document.getElementById("err"), buttons = document.querySelectorAll("button");
async function call(method, body) {
  err.textContent = ""; buttons.forEach((b) => (b.disabled = true));
  try {
    const r = await fetch("/api/app/connection", { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
    if (r.ok) return location.reload();
    err.textContent = String((await r.json()).detail);
  } catch (e) { err.textContent = String(e); }
  buttons.forEach((b) => (b.disabled = false));
}
document.getElementById("retry").onclick = () => location.reload();
document.getElementById("phone").onclick = () => call("DELETE");
document.querySelector("form").onsubmit = (e) => { e.preventDefault(); call("PUT", { url: document.getElementById("url").value, moved: true }); };
const servers = document.getElementById("servers");
if (servers) servers.onchange = () => { document.getElementById("url").value = servers.value; };
</script></body></html>
"""
