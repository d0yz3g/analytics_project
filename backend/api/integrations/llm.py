"""Точки подключения языковой модели (Ч19, backend/llm) и ТРИЗ (Ч18, backend/triz).

Подписи — по backend/llm/README.md (Ч19 v1.1):
    propose_card(answers, name, industry, currency)                    → CardProposal {card_text, card_source}
    report_summary(diagnosis, report_data, profile=BusinessProfile)    → LlmTextResult
    apply_llm_to_diagnosis(diagnosis, result)                          → Diagnosis с summary_ru, llm_*
    triz_idea(hypothesis, snapshot=WheelSnapshot, profile=BusinessProfile) → TrizHypothesis с idea_ru, llm_*
Ч19 сам возвращает шаблон части-владельца при любом сбое и без ключа модели (сеть в тестах не нужна).
Вызываются публичные функции Ч19 (не *_detailed). Исключения здесь не перехватываются: ошибка подписи или контракта должна падать в тестах, а не тихо давать шаблон.
Журнал llm_call_log (без содержимого): задача, провайдер, used_fallback, numbers_verified, время.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Mapping

from sqlalchemy import Connection, insert

from backend import llm as ch19
from backend.reporting import build_report
from backend.triz import build_hypotheses

from ..db import models as m


@dataclass
class Logged:
    provider: str
    used_fallback: bool
    numbers_verified: bool
    latency_ms: int


def log_call(conn: Connection, company_id: str, task: str, lg: Logged) -> None:
    conn.execute(insert(m.llm_call_log).values(company_id=company_id, task=task, provider=lg.provider[:50],
                                               used_fallback=lg.used_fallback, numbers_verified=lg.numbers_verified,
                                               latency_ms=lg.latency_ms))


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


def _logged(used_fallback: bool, numbers_verified: bool, t0: float) -> Logged:
    """Склейка вызывает функции Ч19 без _detailed (README Ч19): имя провайдера — из настроек Ч19."""
    prov = "template" if used_fallback else (ch19.LlmConfig.from_env().provider or "llm")
    return Logged(prov, bool(used_fallback), bool(numbers_verified), _ms(t0))


# ---------------------------------------------------------------- карточка (Ч5 → Ч19)

def propose_card(profile: Mapping[str, Any]) -> tuple[dict, Logged]:
    """profile — BusinessProfile. → (CardProposal, запись журнала)."""
    t0 = time.monotonic()
    card = ch19.propose_card(dict(profile["answers"]), profile["name"], profile["industry"], profile["currency"])
    return ({"card_text": card["card_text"], "card_source": card["card_source"]},
            _logged(card["card_source"] != "llm", True, t0))


# ---------------------------------------------------------------- вывод диагностики (Ч8 → Ч9 → Ч19)

def report(diagnosis: Mapping, currency: str, profile: Mapping | None) -> dict:
    """Report Ч9 (шаблонный, решение координатора 12.12): строится по запросу и не хранится.
    profile_card в отчёте — только если диагностика учитывала профиль и карточку составил шаблон или модель
    (ручная карточка владельца в отчёт не попадает [допущение])."""
    card = None
    if profile is not None and diagnosis.get("profile_version") is not None and profile.get("card_source") != "user":
        card = profile.get("card_text") or None
    return build_report(dict(diagnosis), currency=currency, profile_card=card).data


def summarize(diagnosis: Mapping, currency: str, profile: Mapping | None) -> tuple[dict, Logged]:
    """build_report → report_summary → apply_llm_to_diagnosis: Diagnosis с summary_ru и llm_* (Report не меняется)."""
    rep = report(diagnosis, currency, profile)
    t0 = time.monotonic()
    res = ch19.report_summary(dict(diagnosis), rep, profile=dict(profile) if profile else None, currency=currency)
    diag = ch19.apply_llm_to_diagnosis(diagnosis, res)
    return diag, _logged(res["used_fallback"], res["numbers_verified"], t0)


# ---------------------------------------------------------------- ТРИЗ (Ч17 → Ч18 → Ч19)

def triz(snapshot: Mapping, history: list[Mapping], profile: Mapping | None) -> list[tuple[dict, Logged]]:
    """build_hypotheses Ч18 → triz_idea Ч19 для каждой гипотезы."""
    res = []
    for h in build_hypotheses(dict(snapshot), history=[dict(s) for s in history]):
        t0 = time.monotonic()
        h2 = ch19.triz_idea(h, snapshot=dict(snapshot), profile=dict(profile) if profile else None)
        res.append((h2, _logged(h2["llm_used_fallback"], h2["llm_numbers_verified"], t0)))
    return res
