"""Таблица API раздела 11 паспорта v1.2.5 (префикс /api/v1, компания — по токену).

Зеркало frontend/src/api/routes.ts (Ч11): тест test_routes_table.py разбирает TS-файл и требует
совпадения методов, путей и кодов ответов. Схемы ответов используются тестами: каждый ответ сервера
проверяется по схеме своего кода статуса, ошибки — по api_error.schema.json.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

API_PREFIX = "/api/v1"
ERROR_SCHEMA = "api_error.schema.json"


@dataclass(frozen=True)
class Resp:
    schema: str | None
    array: bool = False


@dataclass(frozen=True)
class Route:
    id: str
    method: str
    path: str
    request: str | None
    responses: dict[int, Resp]


def _req(d: str) -> str:
    return f"api_requests.schema.json#/$defs/{d}"


def _sum(d: str) -> str:
    return f"api_summaries.schema.json#/$defs/{d}"


R = Resp
MP = "multipart"

ROUTES: tuple[Route, ...] = (
    Route("auth.register", "POST", "/auth/register", _req("RegisterRequest"), {201: R("user.schema.json")}),
    Route("auth.login", "POST", "/auth/login", _req("LoginRequest"), {200: R("user.schema.json")}),
    Route("auth.logout", "POST", "/auth/logout", None, {204: R(None)}),
    Route("auth.me", "GET", "/auth/me", None, {200: R("user.schema.json")}),
    Route("account.delete", "DELETE", "/account", None, {204: R(None)}),

    Route("company.create", "POST", "/company", _req("CompanyCreate"), {201: R("company.schema.json")}),
    Route("company.get", "GET", "/company", None, {200: R("company.schema.json")}),
    Route("company.update", "PATCH", "/company", _req("CompanyUpdate"), {200: R("company.schema.json")}),

    Route("profile.get", "GET", "/profile", None, {200: R("business_profile.schema.json")}),
    Route("profile.answers", "PUT", "/profile/answers", _req("ProfileAnswersUpdate"), {200: R("business_profile.schema.json")}),
    Route("profile.card.generate", "POST", "/profile/card/generate", None, {200: R(_sum("CardProposal"))}),
    Route("profile.card", "PUT", "/profile/card", _req("ProfileCardUpdate"), {200: R("business_profile.schema.json")}),
    Route("profile.versions", "GET", "/profile/versions", None, {200: R(_sum("ProfileVersionSummary"), True)}),
    Route("profile.version", "GET", "/profile/versions/{version}", None, {200: R("business_profile.schema.json")}),

    Route("uploads.preview", "POST", "/uploads/preview", MP, {200: R("upload_preview.schema.json")}),
    Route("uploads.create", "POST", "/uploads", MP, {202: R("upload_report.schema.json"), 200: R("upload_report.schema.json")}),
    Route("uploads.list", "GET", "/uploads", None, {200: R("upload_report.schema.json", True)}),
    Route("uploads.get", "GET", "/uploads/{upload_id}", None, {200: R("upload_report.schema.json")}),
    Route("uploads.delete", "DELETE", "/uploads/{upload_id}", None, {204: R(None)}),
    Route("data.coverage", "GET", "/data/coverage", None, {200: R("data_coverage.schema.json")}),
    Route("categoryMap.get", "GET", "/category-map", None, {200: R("category_map_entry.schema.json", True)}),
    Route("categoryMap.put", "PUT", "/category-map", _req("CategoryMapUpdate"), {200: R("category_map_entry.schema.json", True)}),

    Route("indicators.registry", "GET", "/indicators/registry", None, {200: R("indicator_registry_item.schema.json", True)}),
    Route("indicators.list", "GET", "/indicators", None, {200: R("indicator.schema.json", True)}),
    Route("forecast.get", "GET", "/forecast", None, {200: R("forecast.schema.json")}),
    Route("anomalies.list", "GET", "/anomalies", None, {200: R("anomaly.schema.json", True)}),
    Route("anomalies.seen", "POST", "/anomalies/{anomaly_id}/seen", None, {204: R(None)}),

    Route("diagnoses.create", "POST", "/diagnoses", _req("DiagnosisRequest"), {201: R("diagnosis.schema.json")}),
    Route("diagnoses.list", "GET", "/diagnoses", None, {200: R(_sum("DiagnosisSummary"), True)}),
    Route("diagnoses.get", "GET", "/diagnoses/{diagnosis_id}", None, {200: R("diagnosis.schema.json")}),
    Route("diagnoses.report", "GET", "/diagnoses/{diagnosis_id}/report", None, {200: R("report.schema.json")}),

    Route("wheel.list", "GET", "/wheel/snapshots", None, {200: R(_sum("WheelSnapshotSummary"), True)}),
    Route("wheel.latest", "GET", "/wheel/snapshots/latest", None, {200: R("wheel_snapshot.schema.json")}),
    Route("wheel.get", "GET", "/wheel/snapshots/{snapshot_id}", None, {200: R("wheel_snapshot.schema.json")}),
    Route("wheel.triz", "GET", "/wheel/snapshots/{snapshot_id}/triz", None, {200: R("triz_hypothesis.schema.json", True)}),

    Route("health", "GET", "/health", None, {200: R(None)}),
)

BY_ID = {r.id: r for r in ROUTES}


def match(method: str, path: str) -> tuple[Route, dict[str, str]] | None:
    """Маршрут по методу и пути без префикса; точные сегменты важнее шаблонов (/wheel/snapshots/latest)."""
    segs = [s for s in path.split("/") if s]
    best: tuple[int, Route, dict[str, str]] | None = None
    for r in ROUTES:
        if r.method != method:
            continue
        rs = [s for s in r.path.split("/") if s]
        if len(rs) != len(segs):
            continue
        params: dict[str, str] = {}
        score = 0
        for a, b in zip(rs, segs):
            m = re.fullmatch(r"\{(\w+)\}", a)
            if m:
                params[m.group(1)] = b
            elif a == b:
                score += 1
            else:
                break
        else:
            if best is None or score > best[0]:
                best = (score, r, params)
    return (best[1], best[2]) if best else None
