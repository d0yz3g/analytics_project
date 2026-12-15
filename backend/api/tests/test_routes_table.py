"""Таблица путей бэкенда = таблица фронтенда Ч11 (frontend/src/api/routes.ts) = раздел 11 паспорта v1.2.5."""
from __future__ import annotations

import re


from backend.api.routes_table import API_PREFIX, ROUTES, match

from .conftest import ROOT

TS = ROOT / "frontend" / "src" / "api" / "routes.ts"


def parse_ts_routes() -> dict[str, dict]:
    src = TS.read_text(encoding="utf-8")
    body = src[src.index("export const ROUTES"):src.index("];", src.index("export const ROUTES"))]
    out = {}
    for chunk in re.split(r"\{\s*id:", body)[1:]:
        rid = re.match(r"\s*'([^']+)'", chunk).group(1)
        method = re.search(r"method:\s*'(\w+)'", chunk).group(1)
        path = re.search(r"path:\s*'([^']+)'", chunk).group(1)
        rq = re.search(r"request:\s*(REQ\('(\w+)'\)|'multipart')", chunk)
        request = None if not rq else ("multipart" if rq.group(1) == "'multipart'"
                                       else f"api_requests.schema.json#/$defs/{rq.group(2)}")
        resp = {}
        for code, inner in re.findall(r"(\d{3}):\s*R\(((?:SUM\('\w+'\)|[^()])*)\)", chunk):
            parts = [p.strip() for p in inner.split(",")]
            s = parts[0]
            m = re.fullmatch(r"SUM\('(\w+)'\)", s)
            schema = (None if s == "null" else f"api_summaries.schema.json#/$defs/{m.group(1)}" if m
                      else s.strip("'"))
            resp[int(code)] = (schema, len(parts) > 1 and parts[1] == "true")
        out[rid] = {"method": method, "path": path, "request": request, "responses": resp}
    return out


def test_backend_table_equals_frontend_table():
    ts = parse_ts_routes()
    assert len(ts) == 36
    py = {r.id: {"method": r.method, "path": r.path, "request": r.request,
                 "responses": {k: (v.schema, v.array) for k, v in r.responses.items()}} for r in ROUTES}
    assert py == ts


def test_match_prefers_exact_segments():
    assert match("GET", "/wheel/snapshots/latest")[0].id == "wheel.latest"
    r, p = match("GET", "/wheel/snapshots/abc/triz")
    assert r.id == "wheel.triz" and p == {"snapshot_id": "abc"}
    assert match("GET", "/nope") is None


def _app_routes(app) -> set[tuple[str, str]]:
    """Пути приложения по OpenAPI (FastAPI ≥ 0.16x подключает роутеры лениво, app.routes их не перечисляет)."""
    out = set()
    for path, ops in app.openapi()["paths"].items():
        assert path.startswith(API_PREFIX), path
        for method in ops:
            out.add((method.upper(), path[len(API_PREFIX):]))
    return out


def test_app_has_no_paths_outside_section_11(app):
    table = {(r.method, r.path) for r in ROUTES}
    assert _app_routes(app) - table == set()


def test_app_implements_every_path_of_section_11(app):
    table = {(r.method, r.path) for r in ROUTES}
    assert table - _app_routes(app) == set()
