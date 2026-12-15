"""Реестр показателей мониторинга: читается из contracts/registries/indicator_registry.json (контракты v1.2.4).

Своей копии формул (formula_ru), названий и хорошего направления (better) в модуле нет:
источник истины — файл реестра Части Ч3, он же лежит в таблице indicator_registry (schema.sql).
Путь к каталогу контрактов: переменная окружения MONITORING_CONTRACTS, иначе <корень репозитория>/contracts.

В модуле остаются только собственные списки мониторинга: какие ключи проверяются на отклонения,
какие прогнозируются и какие могут быть отрицательными. При загрузке проверяется, что все они
есть в реестре.

better (R20) — хорошее направление изменения: нужно интерфейсу и отчёту о качестве;
детектор отклонений его не использует.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

REGISTRY_FILE = Path("registries") / "indicator_registry.json"
FIELDS = ("key", "module", "name_ru", "unit", "better", "formula_ru")


class IndicatorDef(NamedTuple):
    key: str
    module: str  # finance | sales | customers | operations
    name_ru: str
    unit: str  # money | pct | count | ratio | months
    better: str | None  # up | down | None (нейтрально), R20
    formula_ru: str


def contracts_dir() -> Path:
    env = os.environ.get("MONITORING_CONTRACTS")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "contracts"


def registry_path() -> Path:
    return contracts_dir() / REGISTRY_FILE


@lru_cache(maxsize=None)
def load_registry(path: str | None = None) -> tuple[IndicatorDef, ...]:
    """Показатели из файла реестра в его порядке. path=None — registry_path()."""
    p = Path(path) if path else registry_path()
    if not p.exists():
        raise FileNotFoundError(
            f"Нет реестра показателей {p}. Укажите каталог контрактов в MONITORING_CONTRACTS.")
    items = json.loads(p.read_text(encoding="utf-8"))["items"]
    return tuple(IndicatorDef(**{f: i[f] for f in FIELDS}) for i in items)


def registry_version(path: str | None = None) -> str | None:
    p = Path(path) if path else registry_path()
    return json.loads(p.read_text(encoding="utf-8")).get("version")


REGISTRY: tuple[IndicatorDef, ...] = load_registry()
KEYS: tuple[str, ...] = tuple(d.key for d in REGISTRY)
BY_KEY: dict[str, IndicatorDef] = {d.key: d for d in REGISTRY}

# ---------- собственные списки мониторинга ----------

# Показатели, которые могут быть отрицательными (прогноз и поиск отклонений для них идут
# в аддитивной форме, а не в логарифмах).
SIGNED_KEYS: frozenset[str] = frozenset({"gross_profit", "profit", "net_cash_flow", "cash_balance",
                                         "gross_margin_pct", "profit_margin_pct"})

# Ключи, по которым ищутся статистические отклонения (потоки и отношения, не накопленные величины).
# tax сюда не входит (решение автора от 2026-12-04).
ANOMALY_KEYS: tuple[str, ...] = (
    "revenue", "cogs", "opex", "profit", "gross_margin_pct", "profit_margin_pct",
    "cost_to_revenue_pct", "cash_in", "cash_out", "net_cash_flow",
    "sales_count", "avg_check", "units_sold", "active_customers",
)

# Ключи, для которых строится прогноз; cash_balance выводится из прогноза net_cash_flow.
# tax сюда не входит (решение автора от 2026-12-04).
FORECAST_KEYS: tuple[str, ...] = ("revenue", "cogs", "opex", "profit", "cash_in", "cash_out", "net_cash_flow")

_unknown = (set(ANOMALY_KEYS) | set(FORECAST_KEYS) | SIGNED_KEYS) - set(KEYS)
if _unknown:
    raise ValueError(f"Списки мониторинга ссылаются на ключи вне реестра: {sorted(_unknown)}")
