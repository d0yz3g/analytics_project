"""Проверка результата по JSON Schema контракта Diagnosis (каталог contracts/ Части Ч3, v1.2.2)
и правил, которые схема не выражает: R3, R4, R5, R17 (contracts/RULES.md). Правила проверяются
так же, как в contracts/tests/test_contracts.py (diag_rules), плюс сумма contribution_pct.

Каталог контрактов: переменная окружения DIAGNOSIS_CONTRACTS или <корень репозитория>/contracts."""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "contracts"


def contracts_dir() -> Path:
    return Path(os.environ.get("DIAGNOSIS_CONTRACTS") or DEFAULT_DIR)


@lru_cache(maxsize=2)
def _validator(contracts_dir_: str):
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012
    reg = Registry()
    for p in Path(contracts_dir_).glob("*.schema.json"):
        s = json.loads(p.read_text(encoding="utf-8"))
        reg = reg.with_resource(s["$id"], Resource.from_contents(s, default_specification=DRAFT202012))
    schema = json.loads((Path(contracts_dir_) / "diagnosis.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema, registry=reg, format_checker=FormatChecker())


@lru_cache(maxsize=2)
def _enums(contracts_dir_: str) -> dict:
    return json.loads((Path(contracts_dir_) / "registries" / "enums.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=2)
def _registry_codes(contracts_dir_: str) -> frozenset[str]:
    data = json.loads((Path(contracts_dir_) / "registries" / "hypotheses.json").read_text(encoding="utf-8"))
    return frozenset(h["code"] for h in data["hypotheses"])


def schema_errors(diagnosis: dict, contracts_dir_: str | Path | None = None) -> list[str]:
    v = _validator(str(contracts_dir_ or contracts_dir()))
    return [f"{'/'.join(map(str, e.path))}: {e.message}" for e in v.iter_errors(diagnosis)]


def _shift(period: str, k: int) -> str:
    y, m = map(int, period.split("-"))
    t = y * 12 + m - 1 + k
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def rule_errors(diagnosis: dict, contracts_dir_: str | Path | None = None) -> list[str]:
    """R3, R4 (а, б, в), R5, R17. Пустой список = правила выполнены."""
    cd = str(contracts_dir_ or contracts_dir())
    d = diagnosis
    out: list[str] = []
    # R3
    lag = 1 if d["baseline_kind"] == "prev_period" else 12
    if d["baseline_period"] != _shift(d["period"], -lag):
        out.append(f"R3: baseline_period {d['baseline_period']} не соответствует {d['baseline_kind']}")
    # R4
    dec = d["decomposition"]
    t = d["decomposition_target"]
    s = sum(x["contribution_abs"] for x in dec)
    if dec and abs(s - t) > 0.01 * len(dec):
        out.append(f"R4 (а): сумма факторов {s:.2f} ≠ decomposition_target {t}")
    if d["problem_type"] != "cash_gap" and abs(t - d["headline"]["change_abs"]) > 0.005:
        out.append(f"R4 (б): decomposition_target {t} ≠ headline.change_abs {d['headline']['change_abs']}")
    for x in dec:
        if t and x["contribution_pct"] is not None and abs(x["contribution_pct"] - x["contribution_abs"] / t * 100) > 0.05:
            out.append(f"R4 (в): contribution_pct {x['factor']} = {x['contribution_pct']}")
        if not t and x["contribution_pct"] is not None:
            out.append(f"R4 (в): при decomposition_target = 0 contribution_pct {x['factor']} должен быть null")
    # R5
    codes = _registry_codes(cd)
    for h in d["hypotheses"]:
        if not h["code"].startswith(f"h_{d['problem_type']}_"):
            out.append(f"R5: тип в коде {h['code']} не совпадает с {d['problem_type']}")
        if h["code"] not in codes:
            out.append(f"R5: кода {h['code']} нет в registries/hypotheses.json")
    # R17
    allowed = _enums(cd)["hot_spot_measures_by_problem"][d["problem_type"]]
    for x in d["hot_spots"]:
        if x["measure"] not in allowed:
            out.append(f"R17: measure {x['measure']} недопустим для {d['problem_type']}")
    a = d.get("assessment")
    if a:
        hs = {(x["dimension"], x["member"]) for x in d["hot_spots"]}
        for x in a["hot_spots_detail"]:
            if (x["dimension"], x["member"]) not in hs:
                out.append(f"R17: hot_spots_detail {x['dimension']}/{x['member']} нет в hot_spots")
    return out
