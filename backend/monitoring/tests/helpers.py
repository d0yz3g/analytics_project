"""Общие помощники тестов: проверка записей по контрактам и короткая синтетика."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from backend.monitoring.registry import KEYS

PERIOD = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
INDICATOR_FIELDS = {"key", "period", "value", "prev_value", "change_abs", "change_pct", "yoy_value", "yoy_change_pct",
                    "period_complete"}
ANOMALY_FIELDS = {"indicator_key", "period", "direction", "severity", "expected_low", "expected_high", "actual"}
ANOMALY_OPTIONAL = {"expected"}


def check_indicator(rec: dict) -> None:
    assert set(rec) == INDICATOR_FIELDS, set(rec) ^ INDICATOR_FIELDS
    assert rec["key"] in KEYS and PERIOD.match(rec["period"])
    assert isinstance(rec["value"], float)
    assert isinstance(rec["period_complete"], bool)
    for f in INDICATOR_FIELDS - {"key", "period", "value", "period_complete"}:
        assert rec[f] is None or isinstance(rec[f], float)


def check_anomaly(rec: dict) -> None:
    assert ANOMALY_FIELDS <= set(rec) <= ANOMALY_FIELDS | ANOMALY_OPTIONAL, set(rec) ^ ANOMALY_FIELDS
    assert rec["indicator_key"] in KEYS and PERIOD.match(rec["period"])
    assert rec["direction"] in ("up", "down") and rec["severity"] in ("low", "medium", "high")
    assert rec["expected_low"] <= rec["expected_high"]
    if "expected" in rec:                                    # R2
        assert rec["expected_low"] <= rec["expected"] <= rec["expected_high"]


def monthly_series(n=30, base=1000.0, trend=0.01, season=0.15, noise=0.02, seed=1, start="2024-01"):
    rng = np.random.default_rng(seed)
    periods = pd.period_range(start, periods=n, freq="M")
    t = np.arange(n)
    y = base * (1 + trend) ** t * (1 + season * np.sin(2 * np.pi * (periods.month - 1) / 12)) * rng.normal(1, noise, n)
    return [p.strftime("%Y-%m") for p in periods], np.asarray(y, dtype=float).copy()


def rows_from_monthly(periods, revenue, costs=None, rent=None):
    """Одна строка продаж и денег на месяц: удобно для точных проверок."""
    sales, money = [], []
    for i, p in enumerate(periods):
        sales.append({"date": f"{p}-15", "product": "A", "quantity": 1, "amount": float(revenue[i])})
        money.append({"date": f"{p}-15", "amount": float(revenue[i]), "direction": "in", "category": "Выручка",
                      "cost_class": "revenue"})
        if costs is not None:
            money.append({"date": f"{p}-20", "amount": float(costs[i]), "direction": "out", "category": "Закупка",
                          "cost_class": "cogs"})
        if rent is not None:
            money.append({"date": f"{p}-05", "amount": float(rent[i]), "direction": "out", "category": "Аренда",
                          "cost_class": "opex"})
    # последний месяц должен быть полным
    money.append({"date": f"{periods[-1]}-28", "amount": 1.0, "direction": "out", "category": "Банк",
                  "cost_class": "opex"})
    return sales, money
