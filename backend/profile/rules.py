"""Загрузка и применение файла правил влияния анкеты на анализ (impact_rules.json).

resolve_impact(answers) превращает набор ответов в детерминированную структуру,
которую читают модули мониторинга, диагностики и колеса баланса:

{
  "enabled_dimensions": {problem_type: [dimension, ...]},
  "enabled_metrics":    [{"metric", "module", "params"?}, ...],
  "hypothesis_boosts":  [{"problem_type", "hypothesis_code", "boost"}, ...],
  "cost_priority_top":  [category, ...],
  "dependency_flags":   [{"axis", "flag", "risk"}, ...],
  "unsure_questions":   [qkey, ...],     # ответ «Затрудняюсь»
  "unanswered_questions": [qkey, ...]    # вопрос не пройден
}
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from .questions import ANSWER_KEYS, BLOCKS, QUESTIONS, QUESTIONS_BY_KEY
from .validation import normalize_answers

RULES_PATH = Path(__file__).with_name("impact_rules.json")

PROBLEM_TYPES = ("sales_drop", "profit_drop", "cash_gap", "cost_growth")
DIMENSIONS = ("product", "customer", "channel", "category", "counterparty")
MODULES = ("finance", "sales", "customers", "operations")
BOOST_LEVELS = ("low", "medium", "high")
RISK_LEVELS = ("info", "medium", "high")
SOURCES = ("ТЗ", "допущение")
EFFECT_TYPES = (
    "enable_dimension",
    "enable_metric",
    "boost_hypothesis",
    "prioritize_cost_category",
    "dependency_flag",
)
SUPPORTED_SCHEMA = "1.0"


class RulesError(ValueError):
    pass


def load_rules(path: str | Path | None = None) -> dict:
    p = Path(path) if path else RULES_PATH
    with open(p, encoding="utf-8") as f:
        data = json.load(f)
    problems = validate_rules(data)
    if problems:
        raise RulesError("; ".join(problems))
    return data


@lru_cache(maxsize=1)
def default_rules() -> dict:
    return load_rules()


# ---------------------------------------------------------------- валидация файла
def _check_effect(e: Any, where: str, out: list[str]) -> None:
    if not isinstance(e, dict):
        out.append(f"{where}: эффект должен быть объектом")
        return
    t = e.get("type")
    if t not in EFFECT_TYPES:
        out.append(f"{where}: неизвестный тип эффекта {t!r}")
        return
    if e.get("source") not in SOURCES:
        out.append(f"{where}: нужен source из {SOURCES}")
    pts = e.get("problem_types")
    if t in ("enable_dimension", "boost_hypothesis", "prioritize_cost_category"):
        if not pts or not set(pts) <= set(PROBLEM_TYPES):
            out.append(f"{where}: неверные problem_types {pts!r}")
    if t == "enable_dimension" and e.get("dimension") not in DIMENSIONS:
        out.append(f"{where}: неверный dimension {e.get('dimension')!r}")
    if t == "enable_metric":
        if not e.get("metric"):
            out.append(f"{where}: нет metric")
        if e.get("module") not in MODULES:
            out.append(f"{where}: неверный module {e.get('module')!r}")
        if "params" in e and not isinstance(e["params"], dict):
            out.append(f"{where}: params должен быть объектом")
    if t == "boost_hypothesis":
        if not e.get("hypothesis_code"):
            out.append(f"{where}: нет hypothesis_code")
        if e.get("boost") not in BOOST_LEVELS:
            out.append(f"{where}: неверный boost {e.get('boost')!r}")
    if t == "prioritize_cost_category":
        cats = QUESTIONS_BY_KEY["q09_top_costs"].codes
        if e.get("category") not in cats:
            out.append(f"{where}: неверная category {e.get('category')!r}")
        if e.get("tier") != "top":
            out.append(f"{where}: tier должен быть 'top'")
    if t == "dependency_flag":
        if e.get("axis") not in BLOCKS:
            out.append(f"{where}: неверная axis {e.get('axis')!r}")
        if not e.get("flag"):
            out.append(f"{where}: нет flag")
        if e.get("risk") not in RISK_LEVELS:
            out.append(f"{where}: неверный risk {e.get('risk')!r}")


def validate_rules(data: Any) -> list[str]:
    out: list[str] = []
    if not isinstance(data, dict):
        return ["корень файла должен быть объектом"]
    if data.get("schema_version") != SUPPORTED_SCHEMA:
        out.append(f"schema_version должен быть {SUPPORTED_SCHEMA!r}")
    qs = data.get("questions")
    if not isinstance(qs, dict):
        return out + ["нет раздела questions"]
    if set(qs) != set(ANSWER_KEYS):
        out.append("набор вопросов в правилах не совпадает с анкетой")
        return out
    metric_modules: dict[str, str] = {}
    for q in QUESTIONS:
        body = qs[q.key]
        opts = body.get("options", {})
        if set(opts) != set(q.codes):
            out.append(f"{q.key}: коды вариантов не совпадают с анкетой")
            continue
        for code, opt in opts.items():
            where = f"{q.key}.{code}"
            for parent in opt.get("inherits", []):
                if parent not in opts or parent == code:
                    out.append(f"{where}: inherits ссылается на {parent!r}")
                elif opts[parent].get("inherits"):
                    out.append(f"{where}: вложенное наследование не поддерживается")
            if "effects" not in opt:
                out.append(f"{where}: нет списка effects")
            for e in opt.get("effects", []):
                _check_effect(e, where, out)
                if isinstance(e, dict) and e.get("type") == "enable_metric":
                    prev = metric_modules.setdefault(e.get("metric"), e.get("module"))
                    if prev != e.get("module"):
                        out.append(f"{where}: метрика {e.get('metric')} закреплена за разными модулями")
        for i, rule in enumerate(body.get("selection_rules", [])):
            where = f"{q.key}.selection_rules[{i}]"
            if q.kind != "multi":
                out.append(f"{where}: selection_rules только для множественного выбора")
            when = rule.get("when", {})
            if not set(when) <= {"min_selected", "max_selected"} or not when:
                out.append(f"{where}: when допускает min_selected и max_selected")
            for e in rule.get("effects", []):
                _check_effect(e, where, out)
    for i, rule in enumerate(data.get("cross_rules", [])):
        where = f"cross_rules[{i}]"
        when = rule.get("when")
        if not isinstance(when, dict) or not when:
            out.append(f"{where}: нужен непустой when")
            continue
        for key, codes in when.items():
            if key not in QUESTIONS_BY_KEY:
                out.append(f"{where}: неизвестный вопрос {key!r}")
            elif not codes or not set(codes) <= set(QUESTIONS_BY_KEY[key].codes):
                out.append(f"{where}: неверные коды для {key}")
        for e in rule.get("effects", []):
            _check_effect(e, where, out)
    return out


# ---------------------------------------------------------------- применение
def _selected(question_key: str, value: Any) -> list[str]:
    if value is None:
        return []
    return [value] if QUESTIONS_BY_KEY[question_key].kind == "single" else list(value)


def _option_effects(options: dict, code: str) -> list[dict]:
    opt = options[code]
    effects: list[dict] = []
    for parent in opt.get("inherits", []):
        effects.extend(options[parent]["effects"])
    effects.extend(opt["effects"])
    return effects


def _collect(answers: Mapping[str, Any], rules: dict) -> list[dict]:
    effects: list[dict] = []
    for q in QUESTIONS:
        if q.key not in answers:
            continue
        chosen = _selected(q.key, answers[q.key])
        if not chosen:
            continue
        body = rules["questions"][q.key]
        for code in q.codes:  # канонический порядок
            if code in chosen:
                effects.extend(_option_effects(body["options"], code))
        for rule in body.get("selection_rules", []):
            n = len(chosen)
            when = rule["when"]
            if when.get("min_selected", 0) <= n <= when.get("max_selected", 10**6):
                effects.extend(rule["effects"])
    for rule in rules.get("cross_rules", []):
        if all(set(_selected(k, answers.get(k))) & set(codes) for k, codes in rule["when"].items()):
            effects.extend(rule["effects"])
    return effects


def _union(old: list, new: list) -> list:
    return old + [x for x in new if x not in old]


def resolve_impact(answers: Mapping[str, Any], rules: dict | None = None) -> dict:
    rules = rules or default_rules()
    norm = normalize_answers(answers)
    effects = _collect(norm, rules)

    dims: dict[str, set[str]] = {pt: set() for pt in PROBLEM_TYPES}
    metrics: dict[str, dict] = {}
    boosts: dict[tuple[str, str], str] = {}
    cost_top: set[str] = set()
    flags: dict[tuple[str, str], str] = {}

    for e in effects:
        t = e["type"]
        if t == "enable_dimension":
            for pt in e["problem_types"]:
                dims[pt].add(e["dimension"])
        elif t == "enable_metric":
            m = metrics.setdefault(e["metric"], {"metric": e["metric"], "module": e["module"]})
            for k, v in (e.get("params") or {}).items():
                if isinstance(v, list):
                    m.setdefault("params", {})[k] = _union(m.get("params", {}).get(k, []), v)
                else:
                    m.setdefault("params", {})[k] = v
        elif t == "boost_hypothesis":
            for pt in e["problem_types"]:
                key = (pt, e["hypothesis_code"])
                if key not in boosts or BOOST_LEVELS.index(e["boost"]) > BOOST_LEVELS.index(boosts[key]):
                    boosts[key] = e["boost"]
        elif t == "prioritize_cost_category":
            cost_top.add(e["category"])
        elif t == "dependency_flag":
            key = (e["axis"], e["flag"])
            if key not in flags or RISK_LEVELS.index(e["risk"]) > RISK_LEVELS.index(flags[key]):
                flags[key] = e["risk"]

    cost_order = QUESTIONS_BY_KEY["q09_top_costs"].codes
    return {
        "enabled_dimensions": {
            pt: [d for d in DIMENSIONS if d in dims[pt]] for pt in PROBLEM_TYPES
        },
        "enabled_metrics": sorted(metrics.values(), key=lambda m: (MODULES.index(m["module"]), m["metric"])),
        "hypothesis_boosts": [
            {"problem_type": pt, "hypothesis_code": code, "boost": lvl}
            for (pt, code), lvl in sorted(
                boosts.items(),
                key=lambda kv: (PROBLEM_TYPES.index(kv[0][0]), -BOOST_LEVELS.index(kv[1]), kv[0][1]),
            )
        ],
        "cost_priority_top": [c for c in cost_order if c in cost_top],
        "dependency_flags": [
            {"axis": axis, "flag": flag, "risk": risk}
            for (axis, flag), risk in sorted(flags.items(), key=lambda kv: (BLOCKS.index(kv[0][0]), kv[0][1]))
        ],
        "unsure_questions": [k for k in ANSWER_KEYS if k in norm and norm[k] is None],
        "unanswered_questions": [k for k in ANSWER_KEYS if k not in norm],
    }
