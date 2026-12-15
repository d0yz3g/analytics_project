"""Загрузка и проверка файла правил rules.yaml."""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import yaml

from .metrics import ALL_METRICS

BLOCKS: tuple[str, ...] = (
    "customer_segments", "value_propositions", "channels", "customer_relationships",
    "revenue_streams", "key_resources", "key_activities", "key_partners", "cost_structure",
)
QUESTION_OF_BLOCK = {
    "customer_segments": "q01_customer_type", "value_propositions": "q02_value_drivers",
    "channels": "q03_channels", "customer_relationships": "q04_relationship",
    "revenue_streams": "q05_revenue_model", "key_resources": "q06_key_resources",
    "key_activities": "q07_core_activity", "key_partners": "q08_supplier_dependency",
    "cost_structure": "q09_top_costs",
}
CONDITION_OPS = {"equals", "any_of", "only", "contains_any", "contains_all", "count_eq", "count_gte"}
COMPARE_OPS = {"gt": lambda a, b: a > b, "gte": lambda a, b: a >= b,
               "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b}
DEFAULT_RULES_PATH = Path(__file__).with_name("rules.yaml")


class RulesError(ValueError):
    pass


def _check_condition(cond: Any, where: str) -> None:
    if not isinstance(cond, dict) or len(cond) != 1 or next(iter(cond)) not in CONDITION_OPS:
        raise RulesError(f"{where}: условие должно быть одним из {sorted(CONDITION_OPS)}")


def validate_rules(rules: Mapping[str, Any]) -> None:
    for k in ("version", "params", "axes", "answer_labels_ru"):
        if k not in rules:
            raise RulesError(f"В правилах нет раздела {k}")
    axes = rules["axes"]
    if tuple(axes.keys()) != BLOCKS:
        raise RulesError("Оси правил должны совпадать с блоками контракта и идти в том же порядке")
    seen_codes: set[str] = set()
    for block, ax in axes.items():
        metrics = ax.get("metrics") or []
        if not metrics:
            raise RulesError(f"{block}: нет показателей по данным")
        for m in metrics:
            if m["id"] not in ALL_METRICS:
                raise RulesError(f"{block}: неизвестный показатель {m['id']}")
            if m["bad"] == m["good"]:
                raise RulesError(f"{block}.{m['id']}: bad и good совпадают")
            if not 0 < float(m["weight"]) <= 1:
                raise RulesError(f"{block}.{m['id']}: вес вне (0, 1]")
            if "{value}" not in m["text_ru"]:
                raise RulesError(f"{block}.{m['id']}: в тексте нет {{value}}")
            code = metric_driver_code(block, m["id"])
            if code in seen_codes:
                raise RulesError(f"Повтор кода драйвера {code}")
            seen_codes.add(code)
        prof = ax.get("profile")
        if block == "key_activities":
            if prof is not None:
                raise RulesError("key_activities не оценивается по анкете (контракт WheelSnapshot)")
            continue
        if prof is None:
            continue
        if prof["question"] != QUESTION_OF_BLOCK[block]:
            raise RulesError(f"{block}: вопрос анкеты должен быть {QUESTION_OF_BLOCK[block]}")
        for r in prof["rules"]:
            _check_condition(r["when"], f"{block}.profile")
            if not 0 <= float(r["score"]) <= 10:
                raise RulesError(f"{block}.profile: балл вне 0..10")
        if prof.get("bonus"):
            _check_condition(prof["bonus"]["when"], f"{block}.profile.bonus")
        for mm in ax.get("mismatch") or []:
            _check_condition(mm["when_profile"], f"{block}.mismatch")
            for c in mm["checks"]:
                if c["metric"] not in ALL_METRICS or c["op"] not in COMPARE_OPS:
                    raise RulesError(f"{block}.mismatch: неверная проверка {c}")


def load_rules(path: str | Path | None = None) -> dict:
    p = Path(path) if path else DEFAULT_RULES_PATH
    return _load_cached(str(p.resolve()))


@lru_cache(maxsize=8)
def _load_cached(path: str) -> dict:
    text = Path(path).read_text(encoding="utf-8")
    rules = yaml.safe_load(text)
    validate_rules(rules)
    rules["_hash"] = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    return rules


def metric_driver_code(block: str, metric_id: str) -> str:
    return f"d_{block}_{metric_id}"


def profile_driver_code(block: str) -> str:
    return f"d_{block}_profile"


def eval_condition(cond: Mapping[str, Any], answer: Any) -> bool:
    """Условие по ответу анкеты. answer: код, список кодов или None."""
    if answer is None:
        return False
    op, arg = next(iter(cond.items()))
    vals = answer if isinstance(answer, list) else [answer]
    if op == "equals":
        return answer == arg
    if op == "any_of":
        return answer in arg
    if op == "only":
        return sorted(vals) == sorted(arg)
    if op == "contains_any":
        return any(v in vals for v in arg)
    if op == "contains_all":
        return all(v in vals for v in arg)
    if op == "count_eq":
        return len(vals) == int(arg)
    if op == "count_gte":
        return len(vals) >= int(arg)
    raise RulesError(f"Неизвестное условие {op}")


def all_driver_codes(rules: Mapping[str, Any]) -> list[dict]:
    """Реестр драйверов для contracts/registries/drivers.json."""
    items = []
    for block, ax in rules["axes"].items():
        for m in ax["metrics"]:
            items.append({"code": metric_driver_code(block, m["id"]), "block": block, "kind": "data",
                          "metric": m["id"], "template_ru": m["text_ru"]})
        if ax.get("profile"):
            items.append({"code": profile_driver_code(block), "block": block, "kind": "profile",
                          "metric": None, "template_ru": ax["profile"]["text_ru"]})
    return items
