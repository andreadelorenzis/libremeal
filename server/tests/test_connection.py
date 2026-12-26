"""The Android app connected to a LibreMeal server (app/connection.py). The other server is a small one written here: the
app itself is a single module and cannot be both. The real pair is tried in a browser."""
import json

import httpx
import pytest

from app import config, connection, deps

from .conftest import TOKEN

URL, THEIRS = "http://192.168.1.20:8080", "their-token"


class Remote(httpx.AsyncBaseTransport):
    """at_home=False: wants the token. on=False: switched off."""

    def __init__(self):
        self.on, self.at_home, self.version, self.seen, self.redirect = True, True, "0.4.0", [], None

    async def handle_async_request(self, request):
        r = await self.answer(request)           # a stream, as from the network
        return httpx.Response(r.status_code, headers=r.headers, stream=httpx.ByteStream(r.content))

    async def answer(self, request):
        body = await request.aread()
        if not self.on:
            raise httpx.ConnectError("no route to host")
        self.seen.append((request.method, str(request.url), dict(request.headers), body))
        path, ok = request.url.path, request.headers.get("authorization") == f"Bearer {THEIRS}"
        if self.redirect and request.url.scheme == "http":
            return httpx.Response(308, headers={"location": self.redirect + path})
        if path == "/api/health":
            return httpx.Response(200, json={"ok": True, "version": self.version})
        if path == "/api/config":
            full = {"version": self.version, "on_device": False, "token_required": not self.at_home}
            return httpx.Response(200, json=full if self.at_home or ok else {"language": "en", "token_required": True})
        if path == "/api/login":
            good = json.loads(body)["token"] == THEIRS
            return httpx.Response(200 if good else 401, json={"ok": good}, headers={"set-cookie": "lm_token=theirs"})
        if path == "/":
            return httpx.Response(200, html="<p>the server's page</p>")
        if not (self.at_home or ok):
            return httpx.Response(401, json={"detail": "Invalid token"})
        return httpx.Response(200, content=b"remote:" + body, headers={"cache-control": "private, max-age=86400", "x-image-source": "off",
                                                                       "set-cookie": "a=b", "content-type": "image/jpeg"})


@pytest.fixture()
def remote(client, monkeypatch):
    r = Remote()
    monkeypatch.setattr(config, "ON_DEVICE", True)
    monkeypatch.setattr(config, "NO_TOKEN_ON_LAN", False)
    monkeypatch.setattr(connection, "_transport", r)
    monkeypatch.setattr(connection, "_client", None)
    connection.reset_cache()
    yield r
    connection.reset_cache()


def connect(client, url=URL, token=""):
    return client.put("/api/app/connection", json={"url": url, "token": token})


def test_the_two_diaries_stay_separate(client, remote):
    client.post("/api/water", json={"ml": 250})
    mine = client.get("/api/water").json()
    assert client.get("/api/config").json()["app"] == {"mode": "phone", "url": "", "servers": []}
    assert connect(client).json() == {"mode": "server", "url": URL, "servers": [{"url": URL, "has_token": False}]}
    assert client.get("/").text == "<p>the server's page</p>" and client.get("/api/water").content == b"remote:"
    assert client.post("/api/water", json={"ml": 999}).content == b'remote:{"ml":999}'
    conf = client.get("/api/config").json()
    assert conf["app"]["mode"] == "server" and conf["on_device"] is False and conf["token_required"] is False
    connection.reset_cache()                     # the app restarts: still connected
    assert client.get("/api/water").content == b"remote:"
    assert client.delete("/api/app/connection").json()["mode"] == "phone"
    assert client.get("/api/water").json() == mine and "LibreMeal" in client.get("/").text


def test_what_is_sent_and_returned(client, remote):
    connect(client, token=THEIRS)
    client.cookies.set("lm_token", TOKEN)
    r = client.get("/api/food/images/80%2F01?a=b%20c&d=1", headers={"Origin": "http://127.0.0.1:8765", "Accept": "image/*"})
    method, url, headers, _ = remote.seen[-1]
    assert url == f"{URL}/api/food/images/80%2F01?a=b%20c&d=1" and headers["authorization"] == f"Bearer {THEIRS}"
    assert headers["host"] == "192.168.1.20:8080" and headers["accept"] == "image/*"
    assert not {"cookie", "origin", "x-forwarded-for"} & set(headers) and TOKEN not in str(remote.seen)
    assert r.headers["cache-control"] == "no-cache" and r.headers["x-image-source"] == "off" and "set-cookie" not in r.headers
    big = b"x" * 3_000_000
    assert client.post("/api/food/transcribe", files={"file": ("a.webm", big)}).content.count(b"x") >= len(big)
    assert THEIRS not in client.get("/api/config").text + client.get("/api/app/connection").text
    assert (config.DATA_DIR / "server.json").stat().st_mode & 0o777 == 0o600


def test_other_apps_on_the_phone_get_nothing(client, remote):
    connect(client, token=THEIRS)
    seen = len(remote.seen)
    for headers in ({"Authorization": ""}, {"Authorization": f"Bearer {THEIRS}"}):
        for path in ("/", "/api/config", "/api/water", "/api/app/connection"):
            assert client.get(path, headers=headers).status_code == 401, path
        assert client.delete("/api/app/connection", headers=headers).status_code == 401
    assert len(remote.seen) == seen and client.get("/api/health", headers={"Authorization": ""}).json()["on_device"]


def test_token(client, remote):
    remote.at_home = False
    assert "asks for its token" in connect(client).json()["detail"]
    assert "does not accept" in connect(client, token="nope").json()["detail"]
    assert client.get("/api/app/connection").json()["mode"] == "phone"
    assert connect(client, token=THEIRS).status_code == 200
    assert client.get("/api/config").json()["token_required"] is False
    # the server has a new address (page shown when it does not answer): same token. Any other address does not get it
    new = "http://192.168.1.21:8080"
    assert "asks for its token" in client.put("/api/app/connection", json={"url": new}).json()["detail"]
    assert client.put("/api/app/connection", json={"url": new, "moved": True}).json()["servers"][0] == {"url": new, "has_token": True}


def test_servers_are_remembered(client, remote):
    other = "https://meals.example.com"
    connect(client, token=THEIRS)
    connect(client, other)
    urls = lambda: [x["url"] for x in client.get("/api/app/connection").json()["servers"]]
    assert urls() == [other, URL] and client.delete(f"/api/app/servers?url={other}").status_code == 400     # in use
    client.delete("/api/app/connection")
    connection.reset_cache()
    assert urls() == [other, URL]
    remote.at_home = False                       # back to the first one, without typing its token again
    assert client.put("/api/app/connection", json={"url": "192.168.1.20:8080"}).status_code == 200 and urls() == [URL, other]
    remote.on = False
    assert f"<option>{other}</option>" in client.get("/").text and f"<option selected>{URL}</option>" in client.get("/").text
    assert client.delete(f"/api/app/servers?url={other}").json()["servers"] == [{"url": URL, "has_token": True}]
    remote.on = remote.at_home = True
    for n in range(12):
        connect(client, f"http://192.168.1.{n + 30}:8080")
    assert len(urls()) == 10 and urls()[0].endswith(".41:8080")


def test_token_asked_later(client, remote):
    """Connected at home without it, then away from home: the page's own dialog, and the token is remembered."""
    connect(client)
    remote.at_home = False
    assert client.get("/api/config").json()["token_required"] is True
    assert client.post("/api/login", json={"token": "nope"}).status_code == 401
    r = client.post("/api/login", json={"token": THEIRS})
    assert r.status_code == 200 and "set-cookie" not in r.headers
    assert client.get("/api/water").content == b"remote:" and client.get("/api/app/connection").json()["servers"][0]["has_token"]


def test_server_off(client, remote):
    connect(client)
    remote.on = False
    r = client.get("/api/water")
    assert r.status_code == 502 and "does not answer" in r.json()["detail"]
    page = client.get("/")
    assert page.status_code == 502 and URL in page.text and "Use the diary on this phone" in page.text and "%" not in page.text.split("<h1>")[1].split("<script>")[0]
    assert "does not answer" in connect(client).json()["detail"]
    assert client.delete("/api/app/connection").status_code == 200 and client.get("/api/water").status_code == 200


@pytest.mark.parametrize("change, error", [
    (dict(version="0.3.0"), "update it to 0.4.0"), (dict(version="dev"), None), (dict(version="1.0.0"), None)])
def test_versions(client, remote, change, error):
    vars(remote).update(change)
    r = connect(client)
    assert error in r.json()["detail"] if error else r.status_code == 200


def test_redirect_to_https_is_kept(client, remote):
    remote.redirect = "https://meals.lan"
    assert connect(client).json()["url"] == "https://meals.lan"


@pytest.mark.parametrize("text, url", [
    ("192.168.1.20:8080", URL), (" http://192.168.1.20:8080/ ", URL), ("http://192.168.1.20:8080/#/settings", URL),
    ("raspberrypi:8080", "http://raspberrypi:8080"), ("meals.example.com", "https://meals.example.com"),
    ("https://example.com/meals/", "https://example.com/meals"), ("100.101.102.103:8080", "http://100.101.102.103:8080"),
    ("http://pc.tail1.ts.net:8080", "http://pc.tail1.ts.net:8080"), ("http://[fd00::1]:8080", "http://[fd00::1]:8080"),
    ("http://meals.example.com", None), ("http://93.184.216.34:8080", None), ("ftp://192.168.1.20", None), ("", None),
    ("http://", None), ("http://192.168.1.20:99999", None), ("http://user:pw@192.168.1.20", None), ("my server", None)])
def test_addresses(client, text, url):
    if url:
        assert connection.clean_url(text) == url
    else:
        with pytest.raises(deps.HTTPException):
            connection.clean_url(text)


def test_only_in_the_app(client):
    assert client.get("/api/app/connection").status_code == 404 and client.get("/api/config").json()["app"] is None
