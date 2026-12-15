"""Синтетические данные и проверка схемы для тестов колеса."""
from __future__ import annotations

import glob
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

COMPANY_ID = "33333333-3333-4333-8333-333333333333"
TS = "2026-12-04T00:00:00Z"

ANSWERS_FULL = {
    "q01_customer_type": "b2b", "q02_value_drivers": ["price"], "q03_channels": ["offline", "site"],
    "q04_relationship": "repeat", "q05_revenue_model": ["sale", "subscription"],
    "q06_key_resources": ["stock"], "q07_core_activity": "trade", "q08_supplier_dependency": "several",
    "q09_top_costs": ["purchase", "payroll", "rent"],
}


def profile(answers: dict | None = None, version: int = 1) -> dict:
    return {"company_id": COMPANY_ID, "name": "Тест", "industry": "Тест", "currency": "KZT",
            "answers": dict(ANSWERS_FULL if answers is None else answers), "card_text": "Тест",
            "card_source": "template", "version": version, "updated_at": TS, "is_complete": True}


def company() -> dict:
    return {"company_id": COMPANY_ID, "currency": "KZT", "opening_balance": 5_000_000.0,
            "opening_balance_date": "2023-12-31"}


def synth(months: int = 30, start: str = "2024-01", customers: bool = True, channels: bool = True,
          seed: int = 7, supplier_one_share: float = 0.5) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Небольшой стабильный бизнес: продажи по дням, закупки у двух поставщиков, аренда, зарплата."""
    rng = np.random.default_rng(seed)
    periods = pd.period_range(start, periods=months, freq="M")
    s_rows, m_rows = [], []
    for p in periods:
        days = pd.date_range(p.start_time, p.end_time, freq="D")
        rev = 0.0
        for d in days:
            for k in range(3):
                qty = float(rng.integers(1, 4))
                price = 1000.0 + 200.0 * k
                amt = qty * price
                rev += amt
                s_rows.append({"date": d.strftime("%Y-%m-%d"), "product": f"Товар {k}", "quantity": qty,
                               "amount": amt, "unit_cost": price * 0.5,
                               "customer": f"К-{int(rng.integers(1, 40)):03d}" if customers else None,
                               "channel": ("Магазин" if k < 2 else "Сайт") if channels else None})
        last = days[-1].strftime("%Y-%m-%d")
        first = days[0].strftime("%Y-%m-%d")
        m_rows += [
            {"date": last, "amount": round(rev, 2), "direction": "in", "category": "Выручка", "counterparty": None,
             "cost_class": "revenue"},
            {"date": first, "amount": round(rev * 0.5 * supplier_one_share, 2), "direction": "out",
             "category": "Закупка", "counterparty": "Поставщик А", "cost_class": "cogs"},
            {"date": first, "amount": round(rev * 0.5 * (1 - supplier_one_share), 2), "direction": "out",
             "category": "Закупка", "counterparty": "Поставщик Б", "cost_class": "cogs"},
            {"date": first, "amount": 150_000.0, "direction": "out", "category": "Аренда", "counterparty": None,
             "cost_class": "opex"},
            {"date": last, "amount": 200_000.0, "direction": "out", "category": "Зарплата", "counterparty": None,
             "cost_class": "opex"},
        ]
    return pd.DataFrame(s_rows), pd.DataFrame(m_rows)


def contracts_dir() -> Path | None:
    for c in (os.environ.get("WHEEL_CONTRACTS"), "contracts"):
        if c and (Path(c) / "wheel_snapshot.schema.json").exists():
            return Path(c)
    return None


def schema_validator():
    """Валидатор WheelSnapshot по contracts/*.schema.json или None, если контрактов нет."""
    d = contracts_dir()
    if d is None:
        return None
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012
    reg = Registry()
    for p in glob.glob(str(d / "*.schema.json")):
        s = json.loads(Path(p).read_text(encoding="utf-8"))
        reg = reg.with_resource(s["$id"], Resource.from_contents(s, default_specification=DRAFT202012))
    schema = json.loads((d / "wheel_snapshot.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema, registry=reg, format_checker=FormatChecker())


_REGISTRY: dict | None = None


def driver_registry() -> dict:
    """Индекс реестра драйверов: из контрактов, а если их нет рядом — из rules.yaml."""
    global _REGISTRY
    if _REGISTRY is None:
        from backend.wheel.drivers_registry import (find_contracts_dir, load_contract_registry, proposed_document,
                                                    registry_index)
        doc = load_contract_registry() if find_contracts_dir() else proposed_document()
        _REGISTRY = registry_index(doc)
    return _REGISTRY


def check_rules_r6_r7(snap: dict) -> list[str]:
    """Правила, которые схема не выражает полностью: R6, R22, none_reason_ru, порядок осей, объяснимость."""
    from backend.wheel import BLOCKS
    from backend.wheel.scoring import fmt_num, fmt_signed
    reg = driver_registry()
    errs = []
    if [a["block"] for a in snap["axes"]] != list(BLOCKS):
        errs.append("порядок осей не совпадает с контрактом")
    for a in snap["axes"]:
        b = a["block"]
        if a["source"] in ("data", "both") and a["score"] != a["data_score"]:
            errs.append(f"{b}: R6 score != data_score")
        if a["source"] == "profile" and a["score"] != a["profile_score"]:
            errs.append(f"{b}: R6 score != profile_score")
        if a["score"] is not None and not a["drivers"]:
            errs.append(f"{b}: оценка без объяснения")
        if a["source"] == "none":
            if a["drivers"]:
                errs.append(f"{b}: драйверы при source=none")
            if not a.get("none_reason_ru"):
                errs.append(f"{b}: нет none_reason_ru при source=none")
        elif a.get("none_reason_ru") is not None:
            errs.append(f"{b}: none_reason_ru при source={a['source']}")
        for d in a["drivers"]:
            r = reg.get(d["code"])
            if r is None:
                errs.append(f"{b}: R22 кода {d['code']} нет в реестре")
                continue
            if r["block"] != b:
                errs.append(f"{b}: R22 код {d['code']} с другой оси")
            if "metric" not in d or "value" not in d:
                errs.append(f"{b}: у драйвера {d['code']} нет metric или value")
                continue
            if d["metric"] != r["metric"]:
                errs.append(f"{b}: R22 metric {d['metric']} != {r['metric']}")
            if r["kind"] == "profile":
                if d["value"] is not None:
                    errs.append(f"{b}: value у признака анкеты")
            else:
                if not isinstance(d["value"], (int, float)):
                    errs.append(f"{b}: value не число у {d['code']}")
                elif fmt_num(d["value"]) not in d["text_ru"] and fmt_signed(d["value"]) not in d["text_ru"]:
                    errs.append(f"{b}: value {d['value']} не совпадает с числом в тексте «{d['text_ru']}»")
    return errs
