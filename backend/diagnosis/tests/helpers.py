"""Синтетика с известным ответом для тестов диагностики (не данные Ч4)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from backend.diagnosis import prepare_data
from backend.monitoring.prepare import period_range

PRODUCTS = {"Дорогой": 1000.0, "Средний": 400.0, "Дешёвый": 100.0}
CHANNELS = ["Зал", "Сайт", "Агрегатор доставки"]
CUSTOMERS = [f"ТОО «Клиент {i}»" for i in range(1, 11)]
SEASON = [0.8, 0.8, 0.9, 1.0, 1.0, 1.1, 1.3, 1.3, 1.0, 1.0, 0.9, 1.1]


def make(months: int = 30, seed: int = 1, shock: dict | None = None, seasonal: bool = True,
         noise: float = 0.03):
    """shock: {"period": "YYYY-MM", "kind": "channel"|"price"|"mix"|"unit_cost"|"cost"|"nonpay",
    ...}; проблема действует с period и дальше."""
    rng = np.random.default_rng(seed)
    periods = period_range("2024-01", pd.Period("2024-01", "M").__add__(months - 1).strftime("%Y-%m"))
    sales, money = [], []
    sh = shock or {}
    for i, p in enumerate(periods):
        mth = int(p[5:7])
        season = SEASON[mth - 1] if seasonal else 1.0
        after = bool(sh) and p >= sh["period"]
        lvl = season * (1 + rng.normal(0, noise))
        day = f"{p}-15"
        rev_m, cogs_m = 0.0, 0.0
        for j, (prod, price) in enumerate(PRODUCTS.items()):
            pr = price * (1.10 if after and sh["kind"] == "price" else 1.0)
            for k, ch in enumerate(CHANNELS):
                q = 1000.0 * lvl * (1 + 0.3 * k)
                if after and sh["kind"] == "channel" and ch == sh.get("member", "Агрегатор доставки"):
                    q *= 0.35
                if after and sh["kind"] == "price":
                    q *= 0.60
                if after and sh["kind"] == "mix":
                    q *= {"Дорогой": 0.3, "Средний": 1.0, "Дешёвый": 1.6}[prod]
                q = round(q)
                cust = CUSTOMERS[(j * 3 + k + i) % len(CUSTOMERS)]
                uc = price * 0.5 * (1.2 if after and sh["kind"] == "unit_cost" else 1.0)
                sales.append({"date": day, "product": prod, "quantity": float(q), "amount": q * pr,
                              "customer": cust, "channel": ch, "unit_cost": uc})
                rev_m += q * pr
                cogs_m += q * uc
        # деньги: оплаты клиентов (в том же месяце), закупки, расходы
        by_c = {}
        for r in sales[-9:]:
            by_c[r["customer"]] = by_c.get(r["customer"], 0) + r["amount"]
        for c, v in by_c.items():
            if after and sh["kind"] == "nonpay" and c == sh.get("member"):
                continue
            money.append({"date": f"{p}-20", "amount": v, "direction": "in", "category": "Оплата от клиентов",
                          "counterparty": c, "cost_class": "revenue"})
        money.append({"date": f"{p}-05", "amount": cogs_m, "direction": "out", "category": "Закупка товара",
                      "counterparty": "Поставщик А" if True else None, "cost_class": "cogs"})
        logi = 0.05 * rev_m * (1.8 if after and sh["kind"] == "cost" else 1.0)
        for cat, amt, cp in (("Аренда", 300000.0, "Арендодатель"), ("Зарплата", 900000.0 * (1 + rng.normal(0, 0.01)), "Сотрудники"),
                             ("Логистика и доставка", logi, "ТК «Быстро»"), ("Реклама", 0.03 * rev_m, "Рекламный кабинет")):
            money.append({"date": f"{p}-10", "amount": amt, "direction": "out", "category": cat,
                          "counterparty": cp, "cost_class": "opex"})
        money.append({"date": f"{p}-25", "amount": 0.04 * rev_m, "direction": "out", "category": "Налоги",
                      "counterparty": None, "cost_class": "tax"})
    company = {"currency": "KZT", "opening_balance": 3_000_000.0, "opening_balance_date": "2023-12-31"}
    return pd.DataFrame(sales), pd.DataFrame(money), company


def data(**kw):
    s, m, c = make(**kw)
    return prepare_data(s, m, c)


PROFILE_B2B = {
    "q01_customer_type": "b2b", "q02_value_drivers": ["price"], "q03_channels": ["offline", "site", "partners"],
    "q04_relationship": "repeat", "q05_revenue_model": ["sale"], "q06_key_resources": ["stock"],
    "q07_core_activity": "trade", "q08_supplier_dependency": "one", "q09_top_costs": ["purchase", "logistics"],
}
