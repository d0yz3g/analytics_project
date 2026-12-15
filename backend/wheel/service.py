"""Публичные функции модуля колеса.

    build_preliminary(profile)                       → WheelSnapshot kind=preliminary (только анкета)
    build_full(cd, profile, period)                  → WheelSnapshot kind=full за месяц
    build_history(sales, money, company, profile)    → снимки full за все полные месяцы
    company_data(sales, money, company, category_map) → подготовка данных (один раз на компанию)

profile — BusinessProfile (contracts/business_profile.schema.json): нужны company_id, version, answers.
created_at можно передать явно; при одинаковых входе и created_at результат совпадает побайтно.
"""
from __future__ import annotations

from typing import Any, Mapping

from .metrics import CompanyData, compute_metrics, explain_missing, prepare_company_data
from .rules import BLOCKS, load_rules
from .scoring import assemble, build_axis


def _answers(profile: Mapping[str, Any]) -> dict:
    return dict(profile.get("answers") or {})


def build_preliminary(profile: Mapping[str, Any], rules: Mapping[str, Any] | None = None,
                      created_at: str | None = None) -> dict:
    """Предварительное колесо: только анкета, period = null, source только profile или none."""
    rules = rules or load_rules()
    ans = _answers(profile)
    axes = [build_axis(b, rules["axes"][b], rules, ans, None) for b in BLOCKS]
    return assemble(str(profile["company_id"]), "preliminary", None, int(profile["version"]), axes, rules,
                    created_at)


def company_data(sales_rows, money_rows, company, category_map=None) -> CompanyData:
    return prepare_company_data(sales_rows, money_rows, company, category_map)


def build_full(cd: CompanyData, profile: Mapping[str, Any], period: str,
               rules: Mapping[str, Any] | None = None, created_at: str | None = None,
               with_metrics: bool = False) -> dict | tuple[dict, dict]:
    """Полное колесо за месяц period. with_metrics=True дополнительно отдаёт сырые значения."""
    rules = rules or load_rules()
    ans = _answers(profile)
    metrics = compute_metrics(cd, period, rules["params"])
    reasons = explain_missing(cd, period, rules["params"], metrics)
    axes = [build_axis(b, rules["axes"][b], rules, ans, metrics, reasons) for b in BLOCKS]
    snap = assemble(str(profile["company_id"]), "full", period, int(profile["version"]), axes, rules,
                    created_at)
    return (snap, metrics) if with_metrics else snap


def build_history(sales_rows, money_rows, company, profile: Mapping[str, Any], category_map=None,
                  rules: Mapping[str, Any] | None = None, created_at: str | None = None,
                  periods: list[str] | None = None) -> list[dict]:
    """Снимки full за каждый полный месяц (неполный последний месяц пропускается)."""
    rules = rules or load_rules()
    cd = company_data(sales_rows, money_rows, company, category_map)
    todo = periods if periods is not None else cd.complete
    return [build_full(cd, profile, p, rules, created_at) for p in todo]
