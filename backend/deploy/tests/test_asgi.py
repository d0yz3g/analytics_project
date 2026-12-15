"""Ч14: обёртка backend.deploy.asgi — статика фронтенда и маршруты SPA на одном адресе с API Ч12.

Как проверяется «нет путей вне раздела 11» (согласовано в плане Ч14): тест Ч12 test_routes_table смотрит на само
приложение FastAPI, обёртка его не меняет. Здесь проверяется, что обёртка (1) передаёт приложению Ч12 любой путь
под /api без изменений, включая неизвестные (404 ApiError), (2) не добавляет ни одного пути под /api,
(3) в prod не открывает документацию OpenAPI, (4) вне /api отдаёт только файлы сборки и index.html.
База данных не нужна: проверяются пути, которые отвечают до обращения к БД.
"""
from __future__ import annotations

import json

import pytest
from starlette.testclient import TestClient

from backend.api.config import Settings
from backend.api.main import create_app
from backend.api.routes_table import API_PREFIX, ROUTES
from backend.deploy.asgi import IMMUTABLE, NO_CACHE, SpaStatic, _is_api

INDEX = "<!doctype html><html><body><div id=root></div><script src=/assets/index-abc.js></script></body></html>"


@pytest.fixture()
def dist(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX, encoding="utf-8")
    (tmp_path / "assets" / "index-abc.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("nope", encoding="utf-8")
    return tmp_path


@pytest.fixture()
def prod_api():
    return create_app(Settings(env="prod", jwt_secret="p" * 48, cookie_secure=True, cors_origins=("https://x.onrender.com",)))


@pytest.fixture()
def client(prod_api, dist):
    # без `with`: lifespan Ч12 (fail_stale) обращается к БД, здесь он не нужен
    return TestClient(SpaStatic(prod_api, dist), base_url="https://x.onrender.com")


def _is_api_error(r, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/json")
    assert r.json()["error"]["code"] == code


@pytest.mark.parametrize("path", ["/", "/login", "/onboarding/company", "/diagnosis/123e4567-e89b-12d3-a456-426614174000",
                                  "/monitoring?key=revenue", "/wheel/abc/triz"])
def test_spa_routes_get_index(client, path):
    r = client.get(path)
    assert r.status_code == 200 and r.text == INDEX
    assert r.headers["cache-control"] == NO_CACHE
    assert r.headers["content-type"].startswith("text/html")


def test_precompressed_asset_when_client_accepts_gzip(client, dist):
    import gzip
    (dist / "assets" / "index-abc.js.gz").write_bytes(gzip.compress(b"console.log(1)"))
    r = client.get("/assets/index-abc.js", headers={"Accept-Encoding": "gzip, br"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip" and r.text == "console.log(1)"
    assert r.headers["content-type"].startswith("text/javascript") and r.headers["cache-control"] == IMMUTABLE
    r = client.get("/assets/index-abc.js", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in r.headers and r.text == "console.log(1)"


def test_assets_are_cached_and_other_files_not(client):
    r = client.get("/assets/index-abc.js")
    assert r.status_code == 200 and r.text == "console.log(1)" and r.headers["cache-control"] == IMMUTABLE
    r = client.get("/favicon.svg")
    assert r.status_code == 200 and r.headers["cache-control"] == NO_CACHE
    assert client.head("/assets/index-abc.js").status_code == 200


@pytest.mark.parametrize("path", ["/assets/missing.js", "/robots.txt", "/x.png"])
def test_missing_file_with_extension_is_plain_404(client, path):
    r = client.get(path)
    assert r.status_code == 404 and r.text == "Not found"


@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt"])
def test_no_escape_from_dist(client, path):
    r = client.get(path)
    assert "nope" not in r.text


@pytest.mark.parametrize("path", ["/api/v1/nope", "/api/v1", "/api", "/api/v2/health", "/api/v1/auth/nope"])
def test_unknown_api_paths_are_api_errors(client, path):
    _is_api_error(client.get(path), 404, "not_found")


@pytest.mark.parametrize("path", ["/api/v1/docs", "/api/v1/openapi.json", "/api/v1/redoc", "/docs", "/openapi.json"])
def test_no_openapi_in_prod(client, path):
    r = client.get(path)
    # под /api — ApiError от Ч12; вне /api — index.html SPA или 404 файла, но не документация
    assert "swagger" not in r.text.lower() and '"openapi"' not in r.text


def test_non_get_outside_api_goes_to_api(client):
    _is_api_error(client.post("/login", json={}), 404, "not_found")


def test_api_passthrough_keeps_errors_and_cookies_untouched(client):
    _is_api_error(client.get("/api/v1/auth/me"), 401, "unauthorized")
    # тело запроса доходит до Ч12 как есть: ошибка проверки по полю формы
    r = client.post("/api/v1/auth/register", content=json.dumps({"email": "a@b.kz"}),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"


def test_every_section11_path_goes_to_api():
    for rt in ROUTES:
        p = API_PREFIX + rt.path.replace("{", "").replace("}", "")
        assert _is_api(p), p


def test_wrapper_adds_no_api_paths(prod_api, dist):
    # пути приложения Ч12 в prod = таблица раздела 11; обёртка не регистрирует маршрутов в FastAPI
    wrapped = SpaStatic(prod_api, dist)
    assert wrapped.api is prod_api
    dev = create_app(Settings(env="test", jwt_secret="p" * 48))
    paths = {(m.upper(), p[len(API_PREFIX):]) for p, ops in dev.openapi()["paths"].items() for m in ops}
    assert paths == {(r.method, r.path) for r in ROUTES}


def test_missing_dist_gives_503(prod_api, tmp_path):
    c = TestClient(SpaStatic(prod_api, tmp_path / "none"))
    assert c.get("/login").status_code == 503
    _is_api_error(c.get("/api/v1/nope"), 404, "not_found")
