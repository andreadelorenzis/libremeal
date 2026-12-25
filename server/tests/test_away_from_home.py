"""LibreMeal from outside the home network (#22): the token for every request, proxies and tunnels, login, wrong tokens."""
import pytest
from fastapi.testclient import TestClient

from app import config, deps

from .conftest import TOKEN

HOME = "192.168.1.30"
INTERNET = "93.184.216.34"


@pytest.fixture()
def visit(client):
    """visit(ip, host, headers) -> a client without credentials from that address."""
    from app.main import app
    deps._wrong.clear()
    yield lambda ip=HOME, host="192.168.1.20:8080", scheme="http", **headers: TestClient(
        app, base_url=f"{scheme}://{host}", client=(ip, 1), headers={k.replace("_", "-"): v for k, v in headers.items()})
    deps._wrong.clear()


READS = ("/api/meals", "/api/meals/export.csv", "/api/profile", "/api/food/catalog", "/api/weight", "/api/prefs")


def test_home_needs_no_token(visit):
    for host in ("192.168.1.20:8080", "localhost:8080", "raspberrypi:8080", "server.local", "[::1]:8080"):
        c = visit(host=host)
        assert c.get("/api/meals").status_code == 200 and c.post("/api/water", json={"ml": 250}).status_code == 200
        assert c.get("/api/config").json()["token_required"] is False


@pytest.mark.parametrize("how", [
    dict(ip=INTERNET, host="93.184.216.99:8080"),                       # open port, real address kept (Linux)
    dict(ip="172.18.0.1", host="93.184.216.99:8080"),                   # open port on Docker Desktop, by public IP
    dict(ip="172.18.0.1", host="meals.example.com"),                   # nginx passing only Host
    dict(ip="172.18.0.1", x_forwarded_for=INTERNET),                   # Caddy, Traefik
    dict(ip="127.0.0.1", host="localhost:8080", cf_connecting_ip=INTERNET),    # Cloudflare Tunnel
    dict(ip="100.101.102.103"),                                        # Tailscale: asks once
])
def test_everything_is_closed_from_outside(visit, how):
    c = visit(**how)
    for path in READS:
        assert c.get(path).status_code == 401, path
    assert c.post("/api/water", json={"ml": 250}).status_code == 401
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/config").json() == {"language": "en", "token_required": True}     # nothing else to strangers
    ok = {"Authorization": f"Bearer {TOKEN}"}
    assert c.get("/api/meals", headers=ok).status_code == 200
    assert c.post("/api/water", json={"ml": 250}, headers=ok).status_code == 200
    assert "food_db_ready" in c.get("/api/config", headers=ok).json()


def test_no_endpoint_is_left_open(visit):
    from app.main import app
    c = visit(ip=INTERNET)
    checked = 0
    for path, ops in app.openapi()["paths"].items():
        if path in deps.OPEN_PATHS or not path.startswith("/api/"):
            continue
        for method in ops:
            url = path.replace("{", "").replace("}", "")
            assert c.request(method.upper(), url).status_code == 401, (method, path)
            checked += 1
    assert checked > 50


def test_token_everywhere_with_the_setting_off(visit, monkeypatch):
    monkeypatch.setattr(config, "NO_TOKEN_ON_LAN", False)
    assert visit().get("/api/meals").status_code == 401 and visit().get("/api/config").json()["token_required"] is True


def test_login_remembers_the_device(visit, monkeypatch):
    c = visit(ip="172.18.0.1", host="meals.example.com", scheme="https", x_forwarded_for=INTERNET, x_forwarded_proto="https")
    assert c.post("/api/login", json={"token": "nope"}).status_code == 401
    r = c.post("/api/login", json={"token": TOKEN})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie and TOKEN not in cookie
    assert c.get("/api/meals/export.csv").status_code == 200                    # a plain link, no header
    assert c.post("/api/water", json={"ml": 250}).status_code == 200
    assert c.get("/api/config").json()["token_required"] is False
    monkeypatch.setattr(config, "APP_TOKEN", "another-token")                  # changing it signs everybody out
    assert c.get("/api/meals").status_code == 401
    monkeypatch.setattr(config, "APP_TOKEN", TOKEN)
    c.post("/api/logout")
    assert c.get("/api/meals").status_code == 401


def test_cookie_is_not_secure_on_plain_http(visit):
    c = visit(ip="100.101.102.103", host="100.99.1.2:8080")
    assert "secure" not in c.post("/api/login", json={"token": TOKEN}).headers["set-cookie"].lower()
    assert c.get("/api/meals").status_code == 200


def test_too_many_wrong_tokens(visit):
    bad = visit(ip="172.18.0.1", x_forwarded_for=f"1.1.1.1, {INTERNET}")
    for _ in range(50):                                                         # an old token, repeated: does not count
        assert bad.get("/api/meals", headers={"Authorization": "Bearer old"}).status_code == 401
    for i in range(deps.MAX_WRONG - 1):
        assert bad.post("/api/login", json={"token": f"guess-{i}"}).status_code == 401
    assert bad.post("/api/login", json={"token": TOKEN}).status_code == 429
    spoofed = visit(ip="172.18.0.1", x_forwarded_for=f"9.9.9.9, {INTERNET}")     # only the proxy's own entry counts
    assert spoofed.get("/api/meals", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 429
    other = visit(ip="172.18.0.1", x_forwarded_for="93.184.216.50")
    assert other.get("/api/meals", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
    assert visit().get("/api/meals").status_code == 200                         # home is never locked out


@pytest.mark.parametrize("token", ["", "change-me"])
def test_example_token_does_not_open_the_door(visit, monkeypatch, token):
    monkeypatch.setattr(config, "APP_TOKEN", token)
    c = visit(ip=INTERNET)
    assert c.get("/api/meals", headers={"Authorization": f"Bearer {token}"}).status_code == 503
    assert "APP_TOKEN" in c.post("/api/login", json={"token": token}).json()["detail"]
    assert visit().get("/api/meals").status_code == 200
