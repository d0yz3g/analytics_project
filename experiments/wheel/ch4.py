"""Наборы Ч4 для проверки колеса: загрузка, ожидаемые оси, проверка по правилу автора.

Правило проверки (решение автора 2026-12-04): в снимке месяца проблемы ожидаемая или допустимая ось
входит в две самые низкие ИЛИ в две с наибольшим падением балла против снимка до начала проблемы
(месяц перед месяцем начала из ground_truth → injected.start). Оси с null не участвуют; при равных
баллах порядок по списку блоков в контракте.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd

from backend.wheel import BLOCKS

SET_IDS = ("coffee", "stroymat", "agency", "mebel", "cosmetics")

# Ожидаемые оси (решение автора 2026-12-04): основная + допустимые.
EXPECTED_AXES: dict[str, dict[str, Any]] = {
    "coffee_sales_drop_delivery": {"expected": "channels", "allowed": ["revenue_streams"]},
    "cosmetics_sales_drop_premium_mix": {"expected": "revenue_streams", "allowed": ["value_propositions"]},
    "stroymat_profit_drop_supplier_price": {"expected": "cost_structure", "allowed": ["key_partners"]},
    "agency_cash_gap_client_nonpayment": {"expected": "revenue_streams", "allowed": ["customer_relationships"]},
    "mebel_cost_growth_logistics": {"expected": "cost_structure", "allowed": []},
}

# Порог для нормальных событий: падение балла оси за месяц события против предыдущего месяца
# не больше 2,0 балла [допущение]. Обоснование (docs/wheel_rules.md): 97,5-й процентиль месячных
# падений балла оси в истории пяти наборов до начала внесённых проблем равен 1,7, округлено вверх до 2,0.
NORMAL_EVENT_MAX_DROP = 2.0

# Оси, которые проверяются для события. По умолчанию все. Для событий без даты в ground_truth,
# месяцы которых находятся по данным, проверяется только ось, на которую событие может повлиять
# [допущение]: вывод дивидендов меняет только остаток денег → key_resources.
EVENT_AXES: dict[str, list[str]] = {"quarterly_dividends": ["key_resources"]}


def data_root() -> Path | None:
    for c in (os.environ.get("WHEEL_CH4_DATA"), "data/sets", "data"):
        if not c:
            continue
        p = Path(c)
        if (p / "ground_truth.json").exists():
            return p
        if (p / "sets" / "ground_truth.json").exists():
            return p / "sets"
    return None


def load_ground_truth(root: Path) -> dict:
    return json.loads((root / "ground_truth.json").read_text(encoding="utf-8"))


def load_set(root: Path, set_id: str) -> dict:
    d = root / set_id
    sales = pd.read_csv(d / "canonical" / "sales.csv", dtype={"product": str, "customer": str, "channel": str})
    money = pd.read_csv(d / "canonical" / "money.csv", dtype={"category": str, "counterparty": str})
    cmap = {(r["direction"], r["category"]): r["cost_class"]
            for r in json.loads((d / "category_map.json").read_text(encoding="utf-8"))}
    return {"set_id": set_id, "sales": sales, "money": money, "category_map": cmap,
            "company": json.loads((d / "company.json").read_text(encoding="utf-8")),
            "profile": json.loads((d / "profile.json").read_text(encoding="utf-8"))}


def prev_month(p: str) -> str:
    return (pd.Period(p, freq="M") - 1).strftime("%Y-%m")


def before_period(problem: dict) -> str:
    return prev_month(problem["injected"]["start"][:7])


def lowest(snap: dict, n: int = 2) -> list[str]:
    ax = [(a["score"], BLOCKS.index(a["block"]), a["block"]) for a in snap["axes"] if a["score"] is not None]
    return [b for _, _, b in sorted(ax)[:n]]


def biggest_drops(snap: dict, before: dict, n: int = 2) -> list[tuple[str, float]]:
    prev = {a["block"]: a["score"] for a in before["axes"]}
    drops = []
    for a in snap["axes"]:
        if a["score"] is None or prev.get(a["block"]) is None:
            continue
        drops.append((-(prev[a["block"]] - a["score"]), BLOCKS.index(a["block"]), a["block"],
                      prev[a["block"]] - a["score"]))
    return [(b, d) for _, _, b, d in sorted(drops)[:n]]


def check_problem(problem: dict, snap: dict, before: dict) -> dict:
    exp = EXPECTED_AXES[problem["problem_id"]]
    targets = [exp["expected"], *exp["allowed"]]
    low = lowest(snap)
    drops = biggest_drops(snap, before)
    hit_low = [t for t in targets if t in low]
    hit_drop = [t for t in targets if t in [b for b, _ in drops]]
    return {"problem_id": problem["problem_id"], "period": snap["period"], "before": before["period"],
            "targets": targets, "lowest2": low, "drops2": drops, "hit_low": hit_low, "hit_drop": hit_drop,
            "primary_hit": exp["expected"] in hit_low or exp["expected"] in hit_drop,
            "passed": bool(hit_low or hit_drop)}


def max_axis_drop(snap: dict, before: dict, axes: list[str] | None = None) -> tuple[str | None, float]:
    """Наибольшее падение балла среди осей axes (None = все); (None, 0.0), если падений нет."""
    prev = {a["block"]: a["score"] for a in before["axes"]}
    best: tuple[str | None, float] = (None, 0.0)
    for a in snap["axes"]:
        if axes is not None and a["block"] not in axes:
            continue
        if a["score"] is None or prev.get(a["block"]) is None:
            continue
        d = prev[a["block"]] - a["score"]
        if d > best[1] + 1e-12:
            best = (a["block"], d)
    return best


def problem_start(gt: dict, set_id: str) -> str | None:
    starts = [p["injected"]["start"][:7] for p in gt["problems"] if p["set_id"] == set_id]
    return min(starts) if starts else None


def event_periods(ev: dict, s: dict) -> tuple[list[str], str | None]:
    """Месяцы нормального события. Для событий без периода месяцы находятся по данным, где это возможно."""
    if ev["period"]:
        return [ev["period"]], None
    if ev["code"] == "quarterly_dividends":
        m = s["money"]
        cls = [s["category_map"].get((d, c)) for d, c in zip(m["direction"], m["category"])]
        mask = (m["direction"] == "out") & pd.Series([c == "financing" for c in cls], index=m.index)
        return sorted(m.loc[mask, "date"].astype(str).str[:7].unique()), None
    return [], "событие без периода, по данным месяц не выделить (идёт постоянно)"
