"""Блок 2: регистрация, вход, выход, сессия в cookie, удаление аккаунта, формат ошибок."""
from __future__ import annotations

import datetime as dt

import jwt
from sqlalchemy import text

from backend.api.config import get_settings
from backend.api.security import make_token

from .conftest import ContractClient, new_email


def test_register_sets_httponly_cookie_and_returns_user(client):
    email = new_email().upper()
    r = client.post("/auth/register", json={"email": email, "password": "test-pass-123"})
    assert r.status_code == 201
    u = r.json()
    assert u["email"] == email.lower() and u["has_company"] is False
    sc = r.headers["set-cookie"]
    assert sc.startswith("pulse_session=")
    low = sc.lower()
    assert "httponly" in low and "samesite=lax" in low and "max-age=604800" in low and "path=/" in low
    assert "secure" not in low.replace("samesite", "")  # Secure выключен в разработке
    assert client.get("/auth/me").json() == u


def test_password_stored_as_argon2id(client, engine):
    email = new_email()
    client.post("/auth/register", json={"email": email, "password": "test-pass-123"})
    with engine.connect() as c:
        h = c.execute(text("SELECT password_hash FROM app_user WHERE email = :e"), {"e": email}).scalar_one()
    assert h.startswith("$argon2id$") and "test-pass-123" not in h


def test_register_validation_and_duplicates(client, user):
    r = client.post("/auth/register", json={"email": user["email"].upper(), "password": "test-pass-123"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
    assert r.json()["error"]["details"]["field"] == "email"
    cases = [
        ({"email": "не-почта", "password": "test-pass-123"}, "email"),
        ({"email": new_email(), "password": "short"}, "password"),
        ({"email": new_email()}, "password"),
        ({"password": "test-pass-123"}, "email"),
    ]
    for body, field in cases:
        r = client.post("/auth/register", json=body)
        assert r.status_code == 422, body
        e = r.json()["error"]
        assert e["code"] == "validation_error" and e["details"]["field"] == field, (body, e)
    r = client.post("/auth/register", json={"email": new_email(), "password": "test-pass-123", "role": "admin"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    r = client.post("/auth/register", content=b"", headers={"content-type": "application/json"})
    assert r.status_code == 422
    r = client.post("/auth/register", content=b"{oops", headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_login_logout_me(app, user):
    c = ContractClient(app)
    r = c.post("/auth/login", json={"email": user["email"], "password": "wrong-pass"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    r = c.post("/auth/login", json={"email": "nobody@pulse.test", "password": "test-pass-123"})
    assert r.status_code == 401
    assert c.get("/auth/me").status_code == 401
    r = c.post("/auth/login", json={"email": "  " + user["email"].upper(), "password": user["password"]})
    assert r.status_code == 200 and r.json()["user_id"] == user["user_id"]
    assert c.get("/auth/me").status_code == 200
    r = c.post("/auth/logout")
    assert r.status_code == 204 and not r.content
    assert "pulse_session=" in r.headers["set-cookie"] and "max-age=0" in r.headers["set-cookie"].lower()
    assert c.get("/auth/me").status_code == 401
    assert c.violations == []


def test_bad_tokens_are_unauthorized(app, user):
    s = get_settings()
    c = ContractClient(app)
    for tok in ["garbage", jwt.encode({"sub": user["user_id"], "iat": 0, "exp": 1}, s.jwt_secret, "HS256"),
                jwt.encode({"sub": user["user_id"], "iat": 0, "exp": 2**40}, "чужой-ключ-длиной-больше-тридцати-двух-байт", "HS256"),
                make_token("00000000-0000-4000-8000-000000000000", s)]:
        c.cookies.set("pulse_session", tok)
        r = c.get("/auth/me")
        assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized", tok
    c.cookies.set("pulse_session", make_token(user["user_id"], s, dt.datetime.now(dt.timezone.utc)))
    assert c.get("/auth/me").status_code == 200
    assert c.violations == []


def test_delete_account_cascades(client, user, engine):
    with engine.begin() as c:
        cid = c.execute(text("INSERT INTO company (owner_user_id, name, industry, currency) "
                             "VALUES (:u, 'Фирма', 'Торговля', 'KZT') RETURNING company_id"),
                        {"u": user["user_id"]}).scalar_one()
        c.execute(text("INSERT INTO profile_version (company_id, version) VALUES (:c, 1)"), {"c": cid})
    assert client.get("/auth/me").json()["has_company"] is True
    r = client.delete("/account")
    assert r.status_code == 204 and "max-age=0" in r.headers["set-cookie"].lower()
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM company WHERE company_id = :c"), {"c": cid}).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM profile_version WHERE company_id = :c"), {"c": cid}).scalar_one() == 0
    assert client.get("/auth/me").status_code == 401
    r = client.post("/auth/login", json={"email": user["email"], "password": user["password"]})
    assert r.status_code == 401
    # почту можно занять снова
    assert client.post("/auth/register", json={"email": user["email"], "password": "test-pass-123"}).status_code == 201


def test_old_token_after_account_delete_is_rejected(app, user):
    s = get_settings()
    c = ContractClient(app)
    tok = make_token(user["user_id"], s)
    c.cookies.set("pulse_session", tok)
    assert c.delete("/account").status_code == 204
    c.cookies.set("pulse_session", tok)
    assert c.get("/auth/me").status_code == 401


def test_unknown_path_and_method_are_api_errors(client):
    for method, path in [("GET", "/nope"), ("PATCH", "/auth/me"), ("GET", "/auth/register")]:
        r = client.request(method, path)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", (method, path)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["schema_revision"] == "0003_schema_v1_2_6"


def test_cors_allows_frontend_with_credentials(client):
    r = client.c.options("/api/v1/auth/me", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert r.headers.get("access-control-allow-credentials") == "true"
    r = client.c.options("/api/v1/auth/me", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") is None
