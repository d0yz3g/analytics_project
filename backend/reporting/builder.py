"""Сборка отчёта из Diagnosis по шаблонам (базовый и запасной режим, Ч9).

    rep = build_report(diagnosis, currency="KZT")
    rep.data            # словарь Report (contracts/report.schema.json, schema_version "1.0")
    rep.verification    # сверка чисел текста с фактами
    apply_to_diagnosis(diagnosis, rep)  # копия Diagnosis с summary_ru и llm_* полями

Правила:
- Числа в текст попадают только через FactSheet (facts.py); после сборки весь текст
  проверяется verify_report в строгом режиме. Непроверенное число — ошибка генератора.
- Новых чисел генератор не вычисляет: ни сумм, ни разностей, ни долей. Только округление
  и модуль (знак передаётся словами).
- Работа только по контракту Diagnosis v1.2.2: оценка значимости берётся из
  Diagnosis.assessment, смысл сумм по разрезам — из hot_spots[].measure, тексты гипотез —
  из contracts/registries/hypotheses.json. Внутренние поля Ч8 (status_ru, hypotheses_detail,
  dimension_scores и т. п.) не читаются.
- Вход проверяется по contracts/diagnosis.schema.json, выход — по contracts/report.schema.json.
- При Diagnosis.assessment = null нет блока «насколько это необычно» и графика «было / стало».
"""
from __future__ import annotations

import copy
import json
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from . import contracts as C
from . import vocab as V
from .facts import FactSheet, Para
from .verify import Verification, verify_report

GENERATOR_VERSION = "1.1.0"
SCHEMA_VERSION = "1.0"
NS = uuid.UUID("6f1c2a3e-9b0d-4c55-8e21-3a7d0c9b1f42")
PHRASES_PATH = Path(__file__).with_name("phrases.json")
_FROM_DIAGNOSIS = object()     # assessment по умолчанию: Diagnosis.assessment


class ReportError(ValueError):
    pass


@dataclass
class ReportConfig:
    max_hot_spots_per_dimension: int = 3
    max_checks: int = 7
    short_money_in_summary: bool = True
    strict_verification: bool = True     # ошибка, если в тексте есть непроверенное число
    validate_input: bool = True           # Diagnosis по contracts/diagnosis.schema.json
    validate_output: bool = True          # Report по contracts/report.schema.json


@dataclass
class Report:
    data: dict
    facts: FactSheet
    verification: Verification

    @property
    def ok(self) -> bool:
        return self.verification.ok


# ------------------------------------------------------------------ справочники
@lru_cache(maxsize=1)
def phrases() -> dict:
    return json.loads(PHRASES_PATH.read_text(encoding="utf-8"))


def library() -> dict[str, dict]:
    """Реестр гипотез contracts/registries/hypotheses.json (код → запись)."""
    return C.hypotheses()


def quoted_names(text: str) -> list[str]:
    """Названия в «ёлочках» с учётом вложенных кавычек: «Завод «ЦементСнаб»»."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "«":
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == "»" and depth:
            depth -= 1
            if depth == 0:
                out.append(text[start:i])
    return out


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


# ------------------------------------------------------------------ факты
def register_facts(diag: Mapping, currency: str = "KZT") -> FactSheet:
    """Реестр фактов по одному Diagnosis (оценка — из Diagnosis.assessment).
    Ч19 использует его для LlmTextRequest.facts и сверки текста модели."""
    fs = FactSheet(currency)
    h = diag.get("headline") or {}
    fs.add("headline.change_abs", h.get("change_abs"), "diagnosis.headline.change_abs", "money")
    fs.add("headline.change_pct", h.get("change_pct"), "diagnosis.headline.change_pct", "pct")
    fs.add("period.year", diag["period"][:4], "diagnosis.period", "year")
    fs.add("baseline.year", diag["baseline_period"][:4], "diagnosis.baseline_period", "year")
    fs.add("dec.target", diag.get("decomposition_target"), "diagnosis.decomposition_target", "money")
    for i, d in enumerate(diag.get("decomposition") or []):
        f = d["factor"]
        fs.add(f"dec.{f}.abs", d.get("contribution_abs"), f"diagnosis.decomposition[{i}].contribution_abs", "money")
        fs.add(f"dec.{f}.pct", d.get("contribution_pct"), f"diagnosis.decomposition[{i}].contribution_pct", "pct")
    for i, s in enumerate(diag.get("hot_spots") or []):
        fs.add_literal(s.get("member"))
        fs.add(f"hs.{i}.abs", s.get("contribution_abs"), f"diagnosis.hot_spots[{i}].contribution_abs", "money")
        fs.add(f"hs.{i}.share", s.get("share_pct"), f"diagnosis.hot_spots[{i}].share_pct", "pct")
    dq = diag.get("data_quality") or {}
    fs.add("dq.rows_used", dq.get("rows_used"), "diagnosis.data_quality.rows_used", "count")
    fs.add("dq.rows_dropped", dq.get("rows_dropped"), "diagnosis.data_quality.rows_dropped", "count")
    # сначала все названия, потом разбор строк: цифры в названиях не должны стать фактами
    for hyp in diag.get("hypotheses") or []:
        for s in [hyp.get("text_ru", "")] + list(hyp.get("evidence") or []):
            for name in quoted_names(s):
                fs.add_literal(name)
    for i, hyp in enumerate(diag.get("hypotheses") or []):
        for j, e in enumerate(hyp.get("evidence") or []):
            fs.add_text_numbers(f"hyp.{i}.ev.{j}", e, f"diagnosis.hypotheses[{i}].evidence[{j}]")
    for i, n in enumerate(dq.get("notes") or []):
        fs.add_text_numbers(f"note.{i}", n, f"diagnosis.data_quality.notes[{i}]")

    a = diag.get("assessment")
    if a:
        fs.add("a.value", a.get("headline_value"), "diagnosis.assessment.headline_value", "money")
        fs.add("a.base_value", a.get("headline_baseline_value"), "diagnosis.assessment.headline_baseline_value", "money")
        e = a.get("expected") or {}
        fs.add("a.expected", e.get("expected"), "diagnosis.assessment.expected.expected", "money")
        sigma = e.get("sigma")
        if e.get("scale") == "log" and sigma is not None:
            # σ в логарифмах ≈ относительный разброс; ×100 — перевод в проценты, как в доводах Ч8 [допущение]
            fs.add("a.sigma_pct", sigma * 100, "diagnosis.assessment.expected.sigma*100", "pct")
        elif e.get("scale") == "diff" and sigma is not None:
            fs.add("a.sigma", sigma, "diagnosis.assessment.expected.sigma", "money")
        # детали горячих точек сопоставляем с hot_spots по (разрез, участник), R17
        idx = {(s["dimension"], s["member"]): i for i, s in enumerate(diag.get("hot_spots") or [])}
        for j, d in enumerate(a.get("hot_spots_detail") or []):
            i = idx.get((d.get("dimension"), d.get("member")))
            if i is not None:
                fs.add(f"hs.{i}.value", d.get("value"), f"diagnosis.assessment.hot_spots_detail[{j}].value", "money")
                fs.add(f"hs.{i}.base", d.get("baseline_value"),
                       f"diagnosis.assessment.hot_spots_detail[{j}].baseline_value", "money")
    return fs


# ------------------------------------------------------------------ контекст
class Ctx:
    def __init__(self, diag: Mapping, fs: FactSheet, cfg: ReportConfig):
        self.d, self.a, self.fs, self.cfg = diag, diag.get("assessment"), fs, cfg
        self.pt = diag["problem_type"]
        if self.pt not in V.PROBLEM_TITLE:
            raise ReportError(f"Неизвестный тип проблемы: {self.pt}")
        metric = diag["headline"]["metric"]
        self.metric_nom, self.metric_gen, self.gender = V.METRIC.get(metric, (metric, metric, "m"))
        ch = fs.get("headline.change_abs") or 0.0
        self.direction = 0 if ch == 0 else (1 if ch > 0 else -1)
        self.worse = self.direction == V.BAD_SIGN[self.pt]
        self.change_noun = {"sales_drop": "падения", "profit_drop": "снижения", "cash_gap": "ухудшения",
                            "cost_growth": "роста"}[self.pt] if self.worse else "изменения"
        self.status = (self.a or {}).get("status")
        # cash_gap: доли разложения считаются от decomposition_target — отклонения чистого
        # потока окна от ожидаемого (R4), а не от headline.change_abs
        self.share_noun = "отклонения движения денег от ожидаемого" if self.pt == "cash_gap" else self.change_noun
        # окно cash_gap (R4): месяц при prev_period, двенадцать месяцев при same_period_last_year
        self.window = "двенадцать месяцев" if diag.get("baseline_kind") == "same_period_last_year" else "месяц"
        self.short_metric = {"sales_drop": "выручка", "profit_drop": "прибыль", "cash_gap": "денег",
                             "cost_growth": "расходы"}[self.pt]

    def period(self, p: Para, case: str, base: bool = False) -> Para:
        word, _ = V.month_word(self.d["baseline_period" if base else "period"], case)
        return p.t(word + " ").year("baseline.year" if base else "period.year")

    def money(self, p: Para, fid: str, short: bool = False) -> Para:
        return p.money(fid, short=short and self.cfg.short_money_in_summary, absolute=True)

    def verb(self, sign: int) -> str:
        down, up = V.VERB[self.gender]
        return down if sign < 0 else up

    def share_ok(self, fid: str) -> bool:
        v = self.fs.get(fid)
        return v is not None and 0 < v <= 100


# ------------------------------------------------------------------ блоки
def _headline_para(c: Ctx, pid: str, short: bool) -> Para:
    p = Para(c.fs, pid).t("В ")
    c.period(p, "prep")
    if c.direction == 0:
        p.t(f" {c.metric_nom} не изменил{'ась' if c.gender == 'f' else 'ись' if c.gender == 'p' else 'ся'}")
    else:
        p.t(f" {c.metric_nom} {c.verb(c.direction)} на ")
        c.money(p, "headline.change_abs", short=short)
        if c.fs.has("headline.change_pct"):
            p.t(" (").pct("headline.change_pct", signed=True).t(")")
    p.t(" по сравнению с ")
    c.period(p, "instr", base=True)
    p.t(".")
    return p


STATUS_SHORT = {
    "confirmed": "Это больше обычных колебаний показателя: ухудшение подтверждено.",
    "expected_change": "Изменение похоже на обычное для сезона или объёма продаж: скорее всего, это не проблема.",
    "not_significant": "Изменение в пределах обычных колебаний: делать вывод о проблеме рано.",
    "no_deterioration": "Показатель не ухудшился: проблема данными не подтверждается.",
    "insufficient_history": "Истории мало, чтобы отличить проблему от обычных колебаний: вывод предварительный.",
}


def _status_short_para(c: Ctx, pid: str) -> Para | None:
    if not c.status or c.status not in STATUS_SHORT:
        return None
    return Para(c.fs, pid).t(STATUS_SHORT[c.status])


def _decomposition(c: Ctx) -> list[dict]:
    return [d for d in (c.d.get("decomposition") or []) if c.fs.has(f"dec.{d['factor']}.abs")]


def _factor_name(c: Ctx, factor: str) -> str:
    if c.pt == "cost_growth" and factor == "revenue":
        return "изменение продаж"
    return V.FACTOR.get(factor, (factor.replace("_", " "), ""))[0]


def _main_factor_para(c: Ctx, pid: str) -> Para | None:
    dec = [d for d in _decomposition(c) if c.fs.has(f"dec.{d['factor']}.pct")]
    if not dec or c.direction == 0:
        return None
    top = max(dec, key=lambda d: c.fs.value(f"dec.{d['factor']}.pct"))
    f = top["factor"]
    pv = c.fs.value(f"dec.{f}.pct")
    if pv <= 0:
        return None
    p = Para(c.fs, pid)
    name = _factor_name(c, f)
    if pv <= 100:
        p.t(f"Главный фактор {c.change_noun} — «{name}»: на него приходится ").pct(f"dec.{f}.pct").t(f" {c.share_noun}")
        if c.pt == "cash_gap" and c.fs.has("dec.target") and c.fs.value("dec.target") != 0:
            # база долей — decomposition_target, её и показываем
            t = c.fs.value("dec.target")
            p.t(f" (всего за {c.window} денег {'меньше' if t < 0 else 'больше'} ожидаемого на ")
            c.money(p, "dec.target", short=True)
            p.t(")")
        p.t(".")
    else:
        # доля больше 100 %: другие факторы работали в обратную сторону; показываем суммы, а не доли
        v = c.fs.value(f"dec.{f}.abs")
        p.t(f"Главный фактор {c.change_noun} — «{name}»: из-за него {c.short_metric} {'меньше' if v < 0 else 'больше'} на ")
        c.money(p, f"dec.{f}.abs", short=True)
        opp = [d for d in dec if c.fs.value(f"dec.{d['factor']}.pct") < 0 and c.fs.value(f"dec.{d['factor']}.abs") != 0]
        if opp:
            p.t(". Часть этого перекрыл" + ("и факторы " if len(opp) > 1 else " фактор "))
            for k, d in enumerate(opp):
                if k:
                    p.t(" и " if k == len(opp) - 1 else ", ")
                p.t(f"«{_factor_name(c, d['factor'])}» (")
                p.money(f"dec.{d['factor']}.abs", short=True, signed=True)
                p.t(")")
        p.t(".")
    return p


# ------------------------------------------------------------------ горячие точки (по measure)
def _dim_plural(dim: str) -> str:
    return V.DIMENSION.get(dim, (dim, dim))[1]


def _measure(measure: str, pt: str | None = None) -> tuple[str, str, str, str]:
    """Подпись по hot_spots[].measure; для cash_gap cost — «выплаты» (описание схемы v1.2.4)."""
    if (pt, measure) in V.MEASURE_BY_PROBLEM:
        return V.MEASURE_BY_PROBLEM[(pt, measure)]
    return V.MEASURE.get(measure, (measure, "изменение на", "изменение на", "изменения в этом разрезе"))


def _spot_phrase(measure: str, sign: float, pt: str | None = None) -> str:
    _, neg, pos, _ = _measure(measure, pt)
    return neg if sign < 0 else pos


def _spot_groups(c: Ctx) -> list[tuple[str, str, str, list[int]]]:
    """Горячие точки по (разрез, measure) в порядке Diagnosis: (id, подпись, measure, индексы)."""
    spots = c.d.get("hot_spots") or []
    groups: dict[tuple[str, str], list[int]] = {}
    for i, s in enumerate(spots):
        if c.fs.has(f"hs.{i}.abs"):
            groups.setdefault((s["dimension"], s["measure"]), []).append(i)
    dims = [d for d, _ in groups]
    out = []
    for (dim, meas), idxs in groups.items():
        gid = dim if dims.count(dim) == 1 else f"{dim}_{meas}"
        out.append((gid, f"{_cap(_dim_plural(dim))} — {_measure(meas, c.pt)[0]}", meas, idxs))
    return out


def _top_spot_para(c: Ctx, pid: str) -> Para | None:
    spots = c.d.get("hot_spots") or []
    if not spots or not c.fs.has("hs.0.abs") or c.direction == 0:
        return None
    s = spots[0]
    v = c.fs.value("hs.0.abs")
    p = Para(c.fs, pid).t(f"Сильнее всего изменение заметно в разрезе «{_dim_plural(s['dimension'])}»: ").quoted(s["member"])
    p.t(f" — {_spot_phrase(s['measure'], v, c.pt)} ")
    c.money(p, "hs.0.abs", short=True)
    if c.share_ok("hs.0.share"):
        p.t(" (").pct("hs.0.share").t(f" {_measure(s['measure'], c.pt)[3]})")
    p.t(".")
    return p


def _method_words(method: str | None, baseline_kind: str | None = None) -> str | None:
    if method == "none":
        # ожидание без поправок = значение базы
        return ("уровень того же месяца прошлого года" if baseline_kind == "same_period_last_year"
                else "уровень прошлого месяца")
    return {"seasonal": "с учётом сезона", "drift": "с учётом тенденции последних месяцев",
            "activity:none": "с учётом объёма продаж", "activity:seasonal": "с учётом объёма продаж и сезона",
            "activity:drift": "с учётом объёма продаж и тенденции последних месяцев"}.get(method or "")


def _status_paras(c: Ctx) -> list[Para]:
    """Блок «Насколько это необычно» — только по Diagnosis.assessment.
    cash_gap: headline_value и headline_baseline_value — остаток денег, а expected и dev_abs —
    чистый поток окна; в тексте они не сравниваются."""
    if not c.a:
        return []
    out: list[Para] = []
    st = c.status
    e = c.a.get("expected") or {}
    scale = e.get("scale")
    words = _method_words(e.get("method"), c.d.get("baseline_kind"))
    in_model = st in ("confirmed", "expected_change", "not_significant")
    show_expected = c.pt != "cash_gap" and words and c.fs.has("a.expected", "a.value") and in_model
    p = Para(c.fs, "status.0")
    if show_expected:
        if e.get("method") == "none":
            p.t(f"Ожидался {words} — около ")
        else:
            p.t(_cap(words) + " ожидалось около ")
        c.money(p, "a.expected", short=True)
        p.t(f", а {c.metric_nom} составил{'а' if c.gender == 'f' else 'и' if c.gender == 'p' else ''} ")
        c.money(p, "a.value", short=True)
        p.t(". ")
    if c.pt != "cash_gap" and in_model:
        # «±…%» только для шкалы log; для diff разброс в деньгах
        if scale == "log" and c.fs.has("a.sigma_pct"):
            p.t("Обычный разброс показателя — около ±").pct("a.sigma_pct").t(". ")
        elif scale == "diff" and c.fs.has("a.sigma"):
            p.t("Обычный разброс показателя — около ±")
            c.money(p, "a.sigma", short=True)
            p.t(". ")
    if st == "confirmed":
        p.t("Это больше обычных колебаний показателя, поэтому ухудшение считается подтверждённым.")
        sev = c.a.get("severity")
        if sev in V.SEVERITY:
            p.t(f" Серьёзность: {V.SEVERITY[sev]}.")
    elif st == "expected_change":
        p.t("Изменение похоже на обычное для этого времени года или объёма продаж. Скорее всего, это не проблема, "
            "но возможные причины ниже стоит просмотреть.")
    elif st == "not_significant":
        p.t("Изменение в пределах обычных колебаний этого показателя: это может быть случайностью.")
    elif st == "no_deterioration":
        p.t(f"{_cap(c.metric_nom)} не ухудшил{'ась' if c.gender == 'f' else 'ись' if c.gender == 'p' else 'ся'}.")
    elif st == "insufficient_history":
        p.t("Истории пока мало, чтобы отличить проблему от обычных колебаний. Ниже показано, из чего сложилось "
            "изменение и где оно заметнее всего, но вывод о проблеме предварительный.")
    out.append(p)
    if c.pt == "cash_gap" and c.fs.has("a.value", "a.base_value"):
        q = Para(c.fs, "status.1").t("Остаток денег на конец ")
        c.period(q, "gen").t(": ")
        q.money("a.value")
        q.t("; на конец ")
        c.period(q, "gen", base=True).t(": ").money("a.base_value").t(".")
        if c.fs.value("a.value") < 0:
            q.t(" Остаток отрицательный: платежей больше, чем было денег.")
        out.append(q)
    dims = c.a.get("profile_dimensions") or []
    if dims:
        names = ", ".join(f"«{_dim_plural(x)}»" for x in dims)
        word = "проверен разрез" if len(dims) == 1 else "проверены разрезы"
        out.append(Para(c.fs, "status.profile").t(f"По ответам анкеты дополнительно {word} {names}."))
    elif c.d.get("profile_version") is None:
        out.append(Para(c.fs, "status.profile").t("Ответы анкеты при этом расчёте не учитывались."))
    return out


def _breakdown_paras(c: Ctx) -> list[Para]:
    dec = _decomposition(c)
    if not dec:
        return []
    short_metric = c.short_metric
    out = []
    intro = Para(c.fs, "breakdown.intro")
    if c.pt == "cash_gap":
        intro.t("Из чего сложилось отклонение движения денег от ожидаемого")
        if c.fs.has("dec.target") and c.fs.value("dec.target") != 0:
            t = c.fs.value("dec.target")
            intro.t(f": за {c.window} денег {'меньше' if t < 0 else 'больше'} ожидаемого на ").money("dec.target", absolute=True)
            intro.t(". Доли факторов посчитаны от этой суммы, а не от изменения остатка.")
        else:
            intro.t(":")
    else:
        intro.t(f"Из чего сложилось изменение {c.metric_gen}:")
    out.append(intro)
    for k, d in enumerate(dec):
        f = d["factor"]
        v = c.fs.value(f"dec.{f}.abs")
        p = Para(c.fs, f"breakdown.{k}").t(_cap(_factor_name(c, f)) + " — ")
        if v == 0:
            p.t("без изменений.")
        else:
            p.t(f"{short_metric} {'меньше' if v < 0 else 'больше'} на ").money(f"dec.{f}.abs", absolute=True)
            if c.share_ok(f"dec.{f}.pct"):
                p.t(" (").pct(f"dec.{f}.pct").t(f" {c.share_noun})")
            elif c.fs.has(f"dec.{f}.pct") and c.fs.value(f"dec.{f}.pct") < 0:
                p.t(" (в обратную сторону)")
            p.t(".")
        out.append(p)
    return out


def _detail_pair(c: Ctx, p: Para, i: int, meas: str) -> Para:
    """value и baseline_value участника по описанию diagnosis.schema.json v1.2.4 (R17):
    unpaid — ожидаемая и фактическая оплата; cash_gap с окном 12 месяцев — суммы за окно и
    за такое же окно годом раньше; иначе — значения в месяце базы и в месяце периода."""
    if meas == "unpaid":
        return p.t("ожидалась оплата ").money(f"hs.{i}.base").t(", фактически оплачено ").money(f"hs.{i}.value")
    if c.pt == "cash_gap" and c.d.get("baseline_kind") == "same_period_last_year":
        return (p.t("годом раньше ").money(f"hs.{i}.base")
                .t(", за последние двенадцать месяцев ").money(f"hs.{i}.value"))
    p.t("в ")
    c.period(p, "prep", base=True).t(" — ").money(f"hs.{i}.base").t(", в ")
    return c.period(p, "prep").t(" — ").money(f"hs.{i}.value")


def _hot_spot_paras(c: Ctx) -> list[Para]:
    spots = c.d.get("hot_spots") or []
    out = []
    for gid, label, meas, idxs in _spot_groups(c):
        p = Para(c.fs, f"hot_spots.{gid}").t(label + ": ")
        share_noun = "всех недоплат" if meas == "unpaid" else "изменения в разрезе"
        for k, i in enumerate(idxs[: c.cfg.max_hot_spots_per_dimension]):
            if k:
                p.t("; ")
            v = c.fs.value(f"hs.{i}.abs")
            p.quoted(spots[i]["member"]).t(f" — {_spot_phrase(meas, v, c.pt)} ").money(f"hs.{i}.abs", absolute=True)
            extra = []
            if c.share_ok(f"hs.{i}.share"):
                extra.append(lambda q, i=i: q.pct(f"hs.{i}.share").t(f" {share_noun}"))
            if c.fs.has(f"hs.{i}.base", f"hs.{i}.value"):
                extra.append(lambda q, i=i, meas=meas: _detail_pair(c, q, i, meas))
            if extra:
                p.t(" (")
                for n, fn in enumerate(extra):
                    if n:
                        p.t("; ")
                    fn(p)
                p.t(")")
        p.t(".")
        out.append(p)
    return out


# ------------------------------------------------------------------ гипотезы
_ANKETA_RE = re.compile(r"^Анкета:.*в первую очередь.*$")
_PRIORITY_RE = re.compile(r"\s*\(приоритет [a-z]+\)")
_HYPHEN_MINUS_RE = re.compile(r"(?<![\w])-(?=\d)")
_SPREAD_RE = re.compile(r"\s*при обычном разбросе\s*±\s*(?:н/д|[\d\s ,.]*\d)?(?:\s*%)?")


def _clean_evidence(s: str, scale: str | None) -> str:
    if _ANKETA_RE.match(s):
        return "Анкета: для бизнеса с вашими ответами эту причину стоит проверить в первую очередь."
    s = _PRIORITY_RE.sub("", s)
    # «обычный разброс ±…%» — только при шкале log (R19 v1.2): при diff σ не в процентах
    if scale != "log" or "±н/д" in s.replace(" ", ""):
        s = _SPREAD_RE.sub("", s)
    return _HYPHEN_MINUS_RE.sub("−", s)


def _template_member(template: str, text: str) -> str | None:
    """Название, подставленное Ч8 вместо {member} в шаблон реестра: шаблон сопоставляется
    с Diagnosis.hypotheses[].text_ru целиком."""
    parts = template.split("{member}")
    rx = re.escape(parts[0]) + "(?P<m>.+?)" + "".join(re.escape(x) if k == 0 else "(?P=m)" + re.escape(x)
                                                       for k, x in enumerate(parts[1:]))
    m = re.fullmatch(rx, text.strip(), flags=re.S)
    return m.group("m") if m else None


def hypothesis_texts(code: str, diag_text: str) -> dict:
    """Тексты гипотезы из contracts/registries/hypotheses.json:
    {title_ru, text_ru, member, checks_ru, from_registry}."""
    lib = library().get(code)
    if not lib:
        # кода нет в реестре (нарушение R5): показываем текст из Diagnosis как есть
        names = quoted_names(diag_text)
        return {"title_ru": "Возможная причина", "text_ru": diag_text, "member": names[0] if names else None,
                "checks_ru": [], "from_registry": False}
    tmpl, member = lib.get("text_ru") or diag_text, None
    if "{member}" in tmpl:
        member = _template_member(tmpl, diag_text)
        if member is None:
            names = quoted_names(diag_text)
            member = names[0] if names else None
        text = tmpl.replace("{member}", member) if member else diag_text
    else:
        text = tmpl
    checks = [lib["check_ru"]] if lib.get("check_ru") else []
    checks = [ch.replace("{member}", member) if member else ch for ch in checks]
    checks = [ch for ch in checks if "{member}" not in ch]
    return {"title_ru": lib.get("title_ru") or "Возможная причина", "text_ru": text, "member": member,
            "checks_ru": checks, "from_registry": True}


def _hypotheses(c: Ctx) -> list[dict]:
    scale = ((c.a or {}).get("expected") or {}).get("scale")
    out = []
    for i, hyp in enumerate(c.d.get("hypotheses") or []):
        code = hyp["code"]
        tx = hypothesis_texts(code, hyp.get("text_ru") or "")
        ev_ids = [f for f in c.fs.facts if f.startswith(f"hyp.{i}.ev.")]
        conf = hyp.get("confidence")
        out.append({
            "code": code,
            "title_ru": tx["title_ru"],
            "text_ru": tx["text_ru"],
            "member": tx["member"],
            "evidence_ru": [_clean_evidence(e, scale) for e in (hyp.get("evidence") or [])],
            "confidence": conf,
            "confidence_ru": V.CONFIDENCE.get(conf, "не указана"),
            "confidence_hint_ru": V.CONFIDENCE_HINT.get(conf, ""),
            "checks_ru": tx["checks_ru"],
            "fact_ids": ev_ids,
            "source": f"diagnosis.hypotheses[{i}]",
        })
        for f in ev_ids:
            c.fs.facts[f].used_in.append(f"hyp.{i}")
    return out


def _hyp_para(c: Ctx, hyps: list[dict], pid: str) -> Para:
    p = Para(c.fs, pid)
    if not hyps:
        return p.t("Данные не указали на конкретную причину: начните с общих шагов проверки ниже.")
    h = hyps[0]
    p.t(f"Первая гипотеза для проверки: {h['title_ru'][:1].lower() + h['title_ru'][1:]} (уверенность {h['confidence_ru']}).")
    if len(hyps) > 1:
        p.t(" Остальные гипотезы и шаги проверки — ниже.")
    return p


def _data_note_paras(c: Ctx) -> list[Para]:
    dq = c.d.get("data_quality") or {}
    out = []
    if c.fs.has("dq.rows_used"):
        p = Para(c.fs, "data.rows").t("В расчёте использовано строк данных: ").num("dq.rows_used")
        if c.fs.has("dq.rows_dropped") and c.fs.value("dq.rows_dropped") > 0:
            p.t("; отброшено при проверке: ").num("dq.rows_dropped")
        out.append(p.t("."))
    for i, n in enumerate(dq.get("notes") or []):
        pid = f"data.note.{i}"
        m = re.match(r"^Разрез «(\w+)» не построен", n)
        if m:
            dim = V.DIMENSION.get(m.group(1), (m.group(1), m.group(1)))[1]
            out.append(Para(c.fs, pid).t(f"Разрез «{dim}» не построен: в файле это поле заполнено слишком редко."))
        elif n.startswith("Период ") and "неполный" in n:
            q = Para(c.fs, pid).t("Данные за ")
            c.period(q, "nom")
            out.append(q.t(" неполные: месяц ещё не закончился или файл обрывается раньше. Выводы предварительные."))
        elif n.startswith("Нет того же месяца год назад"):
            out.append(Para(c.fs, pid).t("Нет данных за тот же месяц прошлого года, поэтому сезонность не проверена."))
        elif n.startswith("Прошлых месяцев для оценки разброса меньше"):
            out.append(Para(c.fs, pid).t("Прошлых месяцев мало, поэтому система не оценивает, насколько изменение необычно."))
        elif n.startswith(("Фактор avg_check", "Налоги включены", "Разложение cash_gap", "Сезонная модель не выбрана")):
            continue   # методические заметки: объяснены в словаре терминов и блоке статуса
        else:
            ids = [f for f in c.fs.facts if f.startswith(f"note.{i}#")]
            out.append(Para(c.fs, pid).raw(n, ids))
    return out


def _checks(c: Ctx, hyps: list[dict]) -> list[dict]:
    ph = phrases()
    out: list[dict] = []
    seen: set[str] = set()

    def add(text: str, code: str | None = None):
        if text and text not in seen and len(out) < c.cfg.max_checks:
            seen.add(text)
            out.append({"text_ru": text, "hypothesis_code": code, "fact_ids": []})

    if c.status and c.status != "confirmed":
        add(ph["status_checks"].get(c.status, ""))
    for h in hyps:              # шаги гипотез по порядку гипотез
        for ch in h["checks_ru"]:
            add(ch, h["code"])
    for ch in ph["generic_checks"].get(c.pt, []):
        add(ch)
    if any(n.startswith("Период ") and "неполный" in n for n in (c.d.get("data_quality") or {}).get("notes", [])):
        add("Повторите диагностику, когда будут загружены данные за весь месяц.")
    return out


def _charts(c: Ctx) -> list[dict]:
    charts = []
    cur = c.fs.currency

    def pt(label: str, fid: str) -> dict:
        c.fs.facts[fid].used_in.append("charts")
        return {"label_ru": label, "value": c.fs.value(fid), "fact_id": fid}

    pm, py = V.month_word(c.d["period"], "nom")
    bm, by = V.month_word(c.d["baseline_period"], "nom")
    plabel, blabel = f"{_cap(pm)} {py}", f"{_cap(bm)} {by}"
    if c.fs.has("a.base_value", "a.value"):
        points = [pt(blabel, "a.base_value"), pt(plabel, "a.value")]
        # cash_gap: expected — поток окна, а столбцы — остаток; на одном графике не показываем
        if c.pt != "cash_gap" and c.fs.has("a.expected") and _method_words((c.a.get("expected") or {}).get("method"), c.d.get("baseline_kind")):
            points.append(pt("Ожидалось", "a.expected"))
        charts.append({"id": "headline", "kind": "bar", "title_ru": f"{_cap(c.metric_nom)}: было и стало",
                       "unit": "money", "currency": cur, "points": points})
    dec = _decomposition(c)
    if dec:
        waterfall = c.pt != "cash_gap" and c.fs.has("a.base_value", "a.value")
        points = [pt(blabel, "a.base_value")] if waterfall else []
        points += [pt(_cap(_factor_name(c, d["factor"])), f"dec.{d['factor']}.abs") for d in dec]
        if waterfall:
            points.append(pt(plabel, "a.value"))
        charts.append({"id": "decomposition", "kind": "waterfall" if waterfall else "bar",
                       "title_ru": "Из чего сложилось изменение" if c.pt != "cash_gap"
                       else "Отклонение движения денег от ожидаемого",
                       "unit": "money", "currency": cur, "points": points})
    spots = c.d.get("hot_spots") or []
    for gid, label, _meas, idxs in _spot_groups(c):
        charts.append({"id": f"hot_spots_{gid}", "kind": "bar_horizontal", "title_ru": f"Где изменение: {label[:1].lower() + label[1:]}",
                       "unit": "money", "currency": cur,
                       "points": [pt(spots[i]["member"], f"hs.{i}.abs") for i in idxs]})
    return charts


# ------------------------------------------------------------------ сборка
def _check_input(diag: Mapping, cfg: ReportConfig) -> None:
    for k in ("problem_type", "period", "baseline_period", "headline"):
        if k not in diag:
            raise ReportError(f"В Diagnosis нет поля {k}")
    if cfg.validate_input:
        errs = C.errors("diagnosis", diag)
        if errs:
            raise ReportError("Diagnosis не соответствует contracts/diagnosis.schema.json: " + "; ".join(errs))


def build_report(diagnosis: Mapping, *, assessment: Any = _FROM_DIAGNOSIS, currency: str = "KZT",
                 profile_card: str | None = None, config: ReportConfig | None = None,
                 created_at: str | None = None) -> Report:
    """Отчёт по одному Diagnosis (контракт v1.2.2).

    assessment — только для отладки: подменяет Diagnosis.assessment в копии входа
    (None — отчёт без оценки). Подменённый вход проверяется схемой так же, как обычный.
    profile_card в текст шаблона не вставляется: он передаётся дальше для Ч19
    (LlmTextRequest.profile_card). Числа карточки в отчёт не попадают."""
    cfg = config or ReportConfig()
    if assessment is not _FROM_DIAGNOSIS:
        diagnosis = dict(copy.deepcopy(dict(diagnosis)), assessment=copy.deepcopy(assessment))
    _check_input(diagnosis, cfg)
    fs = register_facts(diagnosis, currency)
    c = Ctx(diagnosis, fs, cfg)
    a = c.a

    hyps = _hypotheses(c)
    head = [_headline_para(c, "conclusion.0", short=True), _status_short_para(c, "conclusion.status"),
            _main_factor_para(c, "conclusion.1"), _top_spot_para(c, "conclusion.2")]
    head = [p for p in head if p is not None]
    concl = head + [_hyp_para(c, hyps, "conclusion.3")]
    status_paras = _status_paras(c)
    sections = [{"id": "conclusion", "kind": "conclusion", "title_ru": "Главный вывод",
                 "paragraphs": [p.to_dict() for p in concl]}]
    if status_paras:
        sections.append({"id": "status", "kind": "status", "title_ru": "Насколько это необычно",
                         "paragraphs": [p.to_dict() for p in status_paras]})
    bd = _breakdown_paras(c)
    if bd:
        sections.append({"id": "breakdown", "kind": "breakdown", "title_ru": "Из чего сложилось изменение",
                         "paragraphs": [p.to_dict() for p in bd]})
    hs = _hot_spot_paras(c)
    if hs:
        sections.append({"id": "hot_spots", "kind": "hot_spots", "title_ru": "Где именно",
                         "paragraphs": [p.to_dict() for p in hs]})
    dn = _data_note_paras(c)
    if dn:
        sections.append({"id": "data", "kind": "data_notes", "title_ru": "О данных",
                         "paragraphs": [p.to_dict() for p in dn]})

    method_words = _method_words(((a or {}).get("expected") or {}).get("method"), diagnosis.get("baseline_kind"))
    key_numbers = []
    for kid, label, fid, unit in (("baseline_value", None, "a.base_value", "money"),
                                  ("value", None, "a.value", "money"),
                                  ("change_abs", "Изменение", "headline.change_abs", "money"),
                                  ("change_pct", "Изменение, %", "headline.change_pct", "pct"),
                                  ("expected", "Ожидалось", "a.expected", "money"),
                                  ("decomposition_target", "Движение денег: отклонение от ожидаемого",
                                   "dec.target", "money")):
        if not fs.has(fid):
            continue
        if kid == "expected":
            if c.pt == "cash_gap" or not method_words:
                continue
            label = f"Ожидалось ({method_words})"
        if kid == "decomposition_target" and c.pt != "cash_gap":
            continue      # для остальных типов совпадает с change_abs (R4)
        if label is None:
            pr = Para(fs, f"key.{kid}").t(_cap(c.metric_nom) + ", ")
            c.period(pr, "nom", base=(kid == "baseline_value"))
            label = pr.text
        disp = Para(fs, f"key.{kid}")
        if unit == "money":
            disp.money(fid, signed=kid in ("change_abs", "decomposition_target"))
        else:
            disp.pct(fid, signed=True)
        key_numbers.append({"id": kid, "label_ru": label, "value": fs.value(fid), "unit": unit,
                            "display_ru": disp.text, "fact_id": fid})

    pm, py = V.month_word(diagnosis["period"], "nom")
    bm, by = V.month_word(diagnosis["baseline_period"], "instr")
    title = f"{V.PROBLEM_TITLE[c.pt]}: {pm} {py} (сравнение с {bm} {by})"
    summary_paras = head
    factors = [d["factor"] for d in _decomposition(c)]
    did = str(diagnosis.get("diagnosis_id") or "")
    report = {
        "schema_version": SCHEMA_VERSION,
        "report_id": str(uuid.uuid5(NS, f"{did}|{c.pt}|{diagnosis['period']}|{GENERATOR_VERSION}")),
        "diagnosis_id": diagnosis.get("diagnosis_id"),
        "problem_type": c.pt,
        "period": diagnosis["period"],
        "baseline_period": diagnosis["baseline_period"],
        "baseline_kind": diagnosis.get("baseline_kind"),
        "currency": currency,
        "generator": {"mode": "template", "version": GENERATOR_VERSION, "used_assessment": bool(a)},
        "title_ru": title,
        "summary_ru": " ".join(p.text for p in summary_paras),
        "summary_fact_ids": list(dict.fromkeys(f for p in summary_paras for f in p.fact_ids)),
        "status": ({"code": c.status, "label_ru": V.STATUS.get(c.status, c.status),
                    "severity": (a or {}).get("severity")} if c.status else None),
        "key_numbers": key_numbers,
        "sections": sections,
        "hypotheses": hyps,
        "checks": _checks(c, hyps),
        "charts": _charts(c),
        "glossary": [V.GLOSSARY[k] for k in (f"{c.pt}.{f}" if f"{c.pt}.{f}" in V.GLOSSARY else f for f in factors)
                     if k in V.GLOSSARY],
        "disclaimer_ru": V.DISCLAIMER,
        "profile_card": profile_card,
        "created_at": created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    ver = verify_report(report, fs, strict=True)
    report["trace"] = fs.trace()
    report["verification"] = ver.to_dict()
    if cfg.strict_verification and not ver.ok:
        raise ReportError("В тексте отчёта есть числа без источника: "
                          + "; ".join(f"{u.block_id}: {u.token}" for u in ver.unverified))
    if cfg.validate_output:
        errs = C.errors("report", report)
        if errs:
            raise ReportError("Report не соответствует contracts/report.schema.json: " + "; ".join(errs))
    return Report(report, fs, ver)


def build_report_from(result: Any, **kw) -> Report:
    """Принимает DiagnosisResult Ч8, словарь {"diagnosis": ...} или сам Diagnosis.
    Внутренний результат Ч8 (result.assessment, facts) не читается: только контракт."""
    if isinstance(result, Mapping):
        return build_report(result["diagnosis"] if "diagnosis" in result else result, **kw)
    return build_report(result.diagnosis, **kw)


def apply_to_diagnosis(diagnosis: Mapping, report: Report) -> dict:
    """Копия Diagnosis с заполненными полями текста (вход не меняется).
    llm_used_fallback = True: текст сделан шаблоном, без языковой модели."""
    out = copy.deepcopy(dict(diagnosis))
    out["summary_ru"] = report.data["summary_ru"]
    out["llm_used_fallback"] = True
    out["llm_numbers_verified"] = report.ok
    return out
