"""Точки подключения для Ч5 (карточка), Ч9 (вывод отчёта), Ч18 (идея ТРИЗ).

Модули-владельцы не меняются: эти функции вызывает склейка (Ч12) или API.
Каждая функция возвращает данные по контракту и никогда не бросает исключений из-за модели:
при любой проблеме — шаблон части-владельца.
"""
from __future__ import annotations

import copy
from typing import Any, Mapping

from backend.reporting.facts import FactSheet
from backend.reporting.verify import verify_text

from .builders import card_request, report_request, triz_request
from .facade import LlmFacade, Outcome, default_facade

CARD_MAX_LEN = 800


def _company(profile: Mapping | None) -> list[str]:
    name = (profile or {}).get("name")
    return [name] if name else []


# ------------------------------------------------------------------ Ч5: карточка бизнеса
def propose_card_detailed(answers: Mapping[str, Any], name: str, industry: str, currency: str, *,
                          include_name: bool = True, facade: LlmFacade | None = None) -> tuple[dict, Outcome]:
    """CardProposal {card_text, card_source} и подробный итог.
    Шаблон — build_card_text Ч5. Модели уходит card_for_llm (без названия) и коды ответов;
    название компании вставляется локально после проверки ответа."""
    from backend.profile.card import build_card_text      # Ч5, без изменений

    template = build_card_text(answers, name, industry, currency, include_name=include_name)
    req = card_request(answers, industry, currency)
    reserve = len(name) + 3 if include_name and name else 0      # « » и пробел
    out = (facade or default_facade()).generate_detailed(
        req, template, forbidden=[name] if name else [], max_len=CARD_MAX_LEN - reserve)
    if out.used_fallback:
        return {"card_text": template, "card_source": "template"}, out
    text = out.result["text_ru"]
    if include_name and name:
        text = (f"Компания «{name}»" + text[len("Компания"):]) if text.startswith("Компания") \
            else f"Компания «{name}». {text}"
    if len(text) > CARD_MAX_LEN:                              # страховка; при reserve не срабатывает
        return {"card_text": template, "card_source": "template"}, out
    return {"card_text": text, "card_source": "llm"}, out


def propose_card(answers: Mapping[str, Any], name: str, industry: str, currency: str, **kw) -> dict:
    return propose_card_detailed(answers, name, industry, currency, **kw)[0]


# ------------------------------------------------------------------ Ч9: вывод отчёта
def report_summary_detailed(diagnosis: Mapping, report_data: Mapping, *, profile: Mapping | None = None,
                            currency: str | None = None, facade: LlmFacade | None = None) -> Outcome:
    """LlmTextResult для Diagnosis.summary_ru. Шаблон — Report.summary_ru (Ч9).
    profile — BusinessProfile (name, industry, currency, answers): наружу уходит только
    card_for_llm из кодов ответов; название компании — в охрану приватности."""
    cur = currency or report_data.get("currency") or (profile or {}).get("currency") or "KZT"
    req, table = report_request(diagnosis, currency=cur, profile=profile)
    return (facade or default_facade()).generate_detailed(
        req, report_data["summary_ru"], table=table, forbidden=_company(profile))


def report_summary(diagnosis: Mapping, report_data: Mapping, **kw) -> dict:
    return report_summary_detailed(diagnosis, report_data, **kw).result


def apply_llm_to_diagnosis(diagnosis: Mapping, result: Mapping) -> dict:
    """Копия Diagnosis: summary_ru, llm_used_fallback, llm_numbers_verified из LlmTextResult.
    Аналог apply_to_diagnosis Ч9 (там всегда шаблон), вход не меняется."""
    out = copy.deepcopy(dict(diagnosis))
    out["summary_ru"] = result["text_ru"]
    out["llm_used_fallback"] = bool(result["used_fallback"])
    out["llm_numbers_verified"] = bool(result["numbers_verified"])
    return out


def apply_llm_to_report(report_data: Mapping, result: Mapping) -> dict:
    """НЕОБЯЗАТЕЛЬНАЯ, при склейке не используется (решение координатора 12.12.2026: Report
    остаётся шаблонным, текст модели — только в Diagnosis.summary_ru). Оставлена для опытов.

    Копия Report с текстом модели в summary_ru (generator.mode = "llm") — только если каждое
    число текста находится в Report.trace; summary_fact_ids — совпавшие факты Ч9.
    Иначе Report возвращается без изменений (шаблон)."""
    out = copy.deepcopy(dict(report_data))
    if result["used_fallback"]:
        return out
    fs = FactSheet(report_data.get("currency") or "KZT")
    for t in report_data.get("trace") or []:
        fs.add(t["fact_id"], t["value"], t["source"], t.get("kind", "number"))
    v = verify_text(result["text_ru"], _with_literals(fs, report_data), "summary")
    if not v.ok:
        return out
    out["summary_ru"] = result["text_ru"]
    out["summary_fact_ids"] = list(dict.fromkeys(v.matched.get("summary", [])))
    out["generator"] = dict(out["generator"], mode="llm")
    return out


def _with_literals(fs: FactSheet, report_data: Mapping) -> FactSheet:
    """Названия участников из отчёта маскируются: цифры в названиях («Цемент М500») — не числа."""
    for h in report_data.get("hypotheses") or []:
        if h.get("member"):
            fs.add_literal(h["member"])
    for ch in report_data.get("charts") or []:
        if str(ch.get("id", "")).startswith("hot_spots"):
            for p in ch.get("points") or []:
                fs.add_literal(p.get("label_ru"))
    return fs


# ------------------------------------------------------------------ Ч18: идея ТРИЗ
def triz_idea_detailed(hypothesis: Mapping, *, snapshot: Mapping | None = None, profile: Mapping | None = None,
                       facade: LlmFacade | None = None) -> tuple[dict, Outcome]:
    """Копия TrizHypothesis с idea_ru, llm_used_fallback, llm_numbers_verified.
    Шаблон — idea_ru, который собрала Ч18 по библиотеке пар. profile — как в report_summary."""
    req, extra = triz_request(hypothesis, snapshot, profile)
    out = (facade or default_facade()).generate_detailed(
        req, hypothesis["idea_ru"], extra_glossary=extra, forbidden=_company(profile))
    h = copy.deepcopy(dict(hypothesis))
    h["idea_ru"] = out.result["text_ru"]
    h["llm_used_fallback"] = out.result["used_fallback"]
    h["llm_numbers_verified"] = out.result["numbers_verified"]
    return h, out


def triz_idea(hypothesis: Mapping, **kw) -> dict:
    return triz_idea_detailed(hypothesis, **kw)[0]
