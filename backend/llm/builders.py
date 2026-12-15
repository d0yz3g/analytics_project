"""Сборка LlmTextRequest для трёх задач и реестр фактов для сверки.

Правило: в facts — только числа, коды, периоды, валюта и псевдонимы (схема это проверяет).
Настоящие названия участников остаются в PseudonymTable и наружу не уходят.
Новые числа здесь не вычисляются: значения копируются из Diagnosis, ответов анкеты, TrizHypothesis
и WheelSnapshot как есть (единственное исключение — window_months: 1 или 12 по baseline_kind, R4).
"""
from __future__ import annotations

import re
from typing import Any, Mapping

from backend.reporting.facts import FactSheet

from .pseudonyms import PREFIX_BY_DIMENSION, PseudonymTable

_PERIOD_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])(?:-\d{2})?$")
QUESTION_KEYS = ("q01_customer_type", "q02_value_drivers", "q03_channels", "q04_relationship",
                 "q05_revenue_model", "q06_key_resources", "q07_core_activity", "q08_supplier_dependency",
                 "q09_top_costs")


def _num(x: Any) -> Any:
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


# ------------------------------------------------------------------ карточка для модели
def llm_profile_card(profile: Mapping | None) -> str:
    """Карточка, которая уходит наружу: только card_for_llm Ч5, собранная заново из кодов ответов,
    отрасли и валюты. card_text и card_source профиля (в том числе карточка, отредактированная
    владельцем, card_source = user) не читаются никогда."""
    if not profile or not profile.get("answers"):
        return ""
    from backend.profile.card import card_for_llm     # Ч5, без изменений
    return card_for_llm(profile["answers"], profile.get("industry") or "", profile.get("currency") or "KZT")


# ------------------------------------------------------------------ Ч9: вывод отчёта
def report_request(diagnosis: Mapping, *, currency: str = "KZT", profile: Mapping | None = None,
                   table: PseudonymTable | None = None, max_spots: int = 3) -> tuple[dict, PseudonymTable]:
    """LlmTextRequest(task=report) по Diagnosis: заголовок, оценка, факторы разложения,
    по одной главной горячей точке на (разрез, measure) — не больше max_spots, первая гипотеза."""
    t = table or PseudonymTable()
    d = diagnosis
    h = d.get("headline") or {}
    pt = d["problem_type"]
    facts: dict[str, Any] = {
        "problem_type": pt,
        "metric": h.get("metric"),
        "period": d["period"],
        "baseline_period": d["baseline_period"],
        "baseline_kind": d.get("baseline_kind"),
        "currency": currency,
        "change_abs": _num(h.get("change_abs")),
        "change_pct": _num(h.get("change_pct")),
    }
    a = d.get("assessment")
    if a:
        facts["status"] = a.get("status")
        if a.get("severity"):
            facts["severity"] = a["severity"]
    if pt == "cash_gap":
        facts["decomposition_target"] = _num(d.get("decomposition_target"))
        facts["window_months"] = 12 if d.get("baseline_kind") == "same_period_last_year" else 1
    facts["factors"] = [
        {"factor": x["factor"], "contribution_abs": _num(x.get("contribution_abs")),
         "contribution_pct": _num(x.get("contribution_pct"))}
        for x in d.get("decomposition") or []
    ]
    spots, groups = [], set()
    for s in d.get("hot_spots") or []:
        g = (s["dimension"], s["measure"])
        if g in groups or len(spots) >= max_spots or s["dimension"] not in PREFIX_BY_DIMENSION:
            continue
        groups.add(g)
        spots.append({"dimension": s["dimension"], "measure": s["measure"],
                      "member": t.alias(s["dimension"], s["member"]),
                      "contribution_abs": _num(s.get("contribution_abs")), "share_pct": _num(s.get("share_pct"))})
    facts["hot_spots"] = spots
    hyps = d.get("hypotheses") or []
    if hyps:
        facts["hypothesis"] = {"code": hyps[0]["code"], "confidence": hyps[0].get("confidence")}
        facts["other_hypotheses"] = len(hyps) - 1
    # участник гипотезы с {member} уже имеет псевдоним, если он среди горячих точек; иначе
    # модели его не сообщаем — название гипотезы из реестра без {member}
    facts = {k: v for k, v in facts.items() if v is not None}
    return {"task": "report", "facts": facts, "profile_card": llm_profile_card(profile), "language": "ru"}, t


# ------------------------------------------------------------------ Ч5: карточка
def card_request(answers: Mapping[str, Any], industry: str, currency: str) -> dict:
    """LlmTextRequest(task=card): коды ответов анкеты + шаблонная карточка Ч5 без названия."""
    from backend.profile.card import card_for_llm     # Ч5, без изменений

    facts: dict[str, Any] = {"currency": currency}
    for k in QUESTION_KEYS:
        v = answers.get(k)
        if v is None:                       # «Затрудняюсь ответить» и неотвеченные — не передаём
            continue
        facts[k] = list(v) if isinstance(v, (list, tuple)) else v
    return {"task": "card", "facts": facts, "profile_card": card_for_llm(answers, industry, currency),
            "language": "ru"}


# ------------------------------------------------------------------ Ч18: идея ТРИЗ
def triz_request(hypothesis: Mapping, snapshot: Mapping | None = None,
                 profile: Mapping | None = None) -> tuple[dict, dict[str, str]]:
    """LlmTextRequest(task=triz) и дополнения словаря (противоречие пары и названия приёмов —
    тексты библиотеки ТРИЗ, а не данные компании)."""
    axes = list(hypothesis["axes"])
    facts: dict[str, Any] = {
        "pair_code": hypothesis["pair_code"],
        "axes": axes,
        "principles": [p["number"] for p in hypothesis.get("principles") or []],
        "confidence": hypothesis.get("confidence"),
    }
    if snapshot:
        detail = []
        for ax in snapshot.get("axes") or []:
            if ax.get("block") not in axes:
                continue
            detail.append({
                "block": ax["block"],
                "score": _num(ax.get("score")),
                "drivers": [{"code": dr["code"], "value": _num(dr.get("value")), "effect": dr.get("effect")}
                            for dr in ax.get("drivers") or []],
            })
        facts["axes_detail"] = detail
    extra = {f"pair_code={hypothesis['pair_code']}": "противоречие: " + hypothesis.get("contradiction_ru", "")}
    for p in hypothesis.get("principles") or []:
        extra[f"principles={p['number']}"] = f"приём ТРИЗ «{p['name_ru']}»"
    req = {"task": "triz", "facts": facts, "profile_card": llm_profile_card(profile), "language": "ru"}
    return req, extra


# ------------------------------------------------------------------ реестр фактов для сверки
def factsheet(facts: Mapping, currency: str = "KZT") -> FactSheet:
    """Все числа facts как факты (id — путь), плюс годы из периодов «ГГГГ-ММ».
    Сверка verify_text в общем режиме ищет совпадение с любым фактом этого реестра."""
    fs = FactSheet(currency)

    def walk(x: Any, path: str) -> None:
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            fs.add(path, x, f"facts.{path}", "number")
        elif isinstance(x, str):
            m = _PERIOD_RE.match(x)
            if m:
                fs.add(f"{path}.year", int(m.group(1)), f"facts.{path}", "year")
        elif isinstance(x, Mapping):
            for k, v in x.items():
                walk(v, f"{path}.{k}" if path else k)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{path}[{i}]")

    walk(facts, "")
    return fs
