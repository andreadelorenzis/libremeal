from app import config


def test_reads_are_open_by_default(client):
    assert client.get("/api/water", headers={"Authorization": ""}).status_code == 200


def test_token_for_reads(client, monkeypatch):
    monkeypatch.setattr(config, "TOKEN_FOR_READS", True)
    assert client.get("/api/water", headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/water", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/water").status_code == 200                   # the client sends the right token
    # health and config stay open: the app reads them before it has the token
    assert client.get("/api/health", headers={"Authorization": ""}).status_code == 200
    cfg = client.get("/api/config", headers={"Authorization": ""}).json()
    assert cfg["token_required"] is True
    # the web app itself is not behind the token
    assert client.get("/", headers={"Authorization": ""}).status_code == 200


def test_token_cookie(client, monkeypatch):
    monkeypatch.setattr(config, "TOKEN_FOR_READS", True)
    client.headers.pop("Authorization")
    assert client.get("/api/water").status_code == 401
    client.cookies.set("lm_token", "wrong")
    assert client.get("/api/water").status_code == 401
    client.cookies.set("lm_token", config.APP_TOKEN)
    assert client.get("/api/water").status_code == 200
    assert client.get("/api/config").json()["token_required"] is False  
    assert client.post("/api/water", json={"ml": 250}).status_code in (200, 201)


def test_cookie_ignored_without_token_for_reads(client, monkeypatch):
    monkeypatch.setattr(config, "NO_TOKEN_ON_LAN", False)
    client.headers.pop("Authorization")
    client.cookies.set("lm_token", config.APP_TOKEN)
    assert client.post("/api/water", json={"ml": 250}).status_code == 401   # by default the cookie means nothing
