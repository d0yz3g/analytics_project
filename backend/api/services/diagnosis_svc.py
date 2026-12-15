"""Диагностика (Ч8) в БД: ручной запуск, авто-диагностика по отклонениям, выдача по контракту.

При сохранении диагностика проходит Ч9 build_report → Ч19 report_summary → apply_llm_to_diagnosis
(summary_ru, llm_used_fallback, llm_numbers_verified). Report не хранится: GET …/report строит его заново.
"""
from __future__ import annotations

import datetime as dt
import logging
from decimal import Decimal

from sqlalchemy import Connection, insert, select, text, update

from backend.diagnosis import DiagnosisError, diagnose, prepare_data, problem_type_for_anomaly
from backend.diagnosis.service import ANOMALY_MAP

from ..db import models as m
from ..deps import iso
from ..errors import ApiException
from ..integrations import llm
from . import data_svc

log = logging.getLogger("pulse.diagnosis")
d = m.diagnosis

JSON_FIELDS = ("headline", "decomposition", "hot_spots", "hypotheses", "data_quality", "assessment")
SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2}
AUTO_SEVERITIES = ("medium", "high")
AUTO_WINDOW = 12            # последних полных месяцев (решение координатора 2026-12-12)
YOY_MIN_MONTHS = 13         # база «год назад» при истории ≥ 13 полных месяцев (решение координатора 2026-12-13)
_KEY_ORDER = {k: i for i, k in enumerate(dict.fromkeys(k for k, _ in ANOMALY_MAP))}


def to_contract(r) -> dict:
    return {
        "diagnosis_id": str(r["diagnosis_id"]), "problem_type": r["problem_type"], "period": r["period"],
        "baseline_period": r["baseline_period"], "baseline_kind": r["baseline_kind"], "trigger": r["trigger"],
        "anomaly_id": None if r["anomaly_id"] is None else str(r["anomaly_id"]),
        "profile_version": r["profile_version"], "headline": r["headline"], "decomposition": r["decomposition"],
        "decomposition_target": float(Decimal(r["decomposition_target"])), "hot_spots": r["hot_spots"],
        "hypotheses": r["hypotheses"], "data_quality": r["data_quality"], "assessment": r["assessment"],
        "summary_ru": r["summary_ru"], "llm_used_fallback": r["llm_used_fallback"],
        "llm_numbers_verified": r["llm_numbers_verified"], "created_at": iso(r["created_at"]),
    }


def summary(r) -> dict:
    a = r["assessment"]
    return {"diagnosis_id": str(r["diagnosis_id"]), "problem_type": r["problem_type"], "period": r["period"],
            "baseline_kind": r["baseline_kind"], "trigger": r["trigger"], "headline": r["headline"],
            "decomposition_target": float(Decimal(r["decomposition_target"])),
            "status": a.get("status") if a else None, "created_at": iso(r["created_at"])}


def get(conn: Connection, company_id: str, diagnosis_id: str):
    import uuid
    try:
        uuid.UUID(diagnosis_id)
    except ValueError:
        return None
    return conn.execute(select(d).where(d.c.diagnosis_id == diagnosis_id, d.c.company_id == company_id)).mappings().first()


def _store(conn: Connection, company: dict, diag: dict, profile: dict | None, replace_id: str | None = None) -> dict:
    """Ч9 → Ч19 → запись (новая или на месте replace_id: diagnosis_id и created_at сохраняются).
    Возвращает сохранённый контракт."""
    diag2, lg = llm.summarize(diag, company["currency"], profile if diag.get("profile_version") is not None else None)
    llm.log_call(conn, str(company["company_id"]), "report", lg)
    vals = {k: diag2[k] for k in ("problem_type", "period", "baseline_period", "baseline_kind", "trigger",
                                  "profile_version", "decomposition_target", "summary_ru", "llm_used_fallback",
                                  "llm_numbers_verified")}
    vals.update({k: diag2[k] for k in JSON_FIELDS})
    if replace_id:
        row = conn.execute(update(d).where(d.c.diagnosis_id == replace_id)
                           .values(anomaly_id=diag2["anomaly_id"], **vals).returning(d)).mappings().one()
        return to_contract(row)
    row = conn.execute(insert(d).values(company_id=str(company["company_id"]), anomaly_id=diag2["anomaly_id"],
                                        created_at=dt.datetime.now(dt.timezone.utc), **vals)
                       .returning(d)).mappings().one()
    return to_contract(row)


def _coverage_gap(conn: Connection, company: dict, problem_type: str) -> str | None:
    cid = str(company["company_id"])
    has_sales = conn.execute(text("SELECT EXISTS (SELECT 1 FROM sale_row WHERE company_id = :c)"), {"c": cid}).scalar()
    has_money = conn.execute(text("SELECT EXISTS (SELECT 1 FROM money_row WHERE company_id = :c)"), {"c": cid}).scalar()
    if problem_type in ("sales_drop", "profit_drop") and not has_sales:
        return "Нужны продажи."
    if problem_type != "sales_drop" and not has_money:
        return "Нужно движение денег."
    if problem_type == "cash_gap" and company["opening_balance"] is None:
        return "Нужен начальный остаток денег (настройки компании)."
    return None


def create_manual(conn: Connection, company: dict, req: dict) -> dict:
    cid = str(company["company_id"])
    anomaly_id = req.get("anomaly_id")
    if anomaly_id:
        a = conn.execute(select(m.anomaly.c.period).where(m.anomaly.c.anomaly_id == anomaly_id,
                                                          m.anomaly.c.company_id == cid)).first()
        if a is None:
            raise ApiException("validation_error", "Отклонение, из которого запущена диагностика, не найдено. "
                               "Откройте его заново из списка.", field="anomaly_id")
        if a.period != req["period"]:
            raise ApiException("validation_error", "Месяц диагностики не совпадает с месяцем отклонения.", field="period")
    gap = _coverage_gap(conn, company, req["problem_type"])
    if gap:
        raise ApiException("not_enough_data", f"Недостаточно данных для этой диагностики. {gap}")
    use_profile = req.get("use_profile", True)
    profile = data_svc.current_profile(conn, company) if use_profile else None
    sales, money = data_svc.load_rows(conn, cid)
    data = prepare_data(sales, money, data_svc.company_input(company))
    try:
        res = diagnose(data, req["problem_type"], req["period"], req.get("baseline_kind", "prev_period"),
                       profile_answers=profile["answers"] if profile else None,
                       profile_version=profile["version"] if profile else None, use_profile=profile is not None,
                       trigger="manual", anomaly_id=anomaly_id)
    except DiagnosisError as e:
        code = e.code if e.code in ("validation_error", "not_enough_data") else "not_enough_data"
        raise ApiException(code, f"Недостаточно данных: {e.message_ru}." if code == "not_enough_data" else e.message_ru,
                           field="period" if code == "validation_error" else None)
    return _store(conn, company, res.diagnosis, profile)


def is_alarm(a: dict, better: dict[str, str | None]) -> bool:
    """R20: тревога — отклонение против хорошего направления; better = null — не тревога."""
    b = better.get(a["indicator_key"])
    return b is not None and a["direction"] != b


def auto_candidates(anomalies: list[dict], complete_periods: list[str], better: dict[str, str | None]) -> list[dict]:
    """Тревоги medium/high за последние 12 полных месяцев, по одной на (тип проблемы, месяц):
    самое серьёзное отклонение группы, при равенстве — первый показатель в ANOMALY_MAP Ч8."""
    window = set(sorted(complete_periods)[-AUTO_WINDOW:])
    groups: dict[tuple[str, str], dict] = {}
    for a in anomalies:
        pt = problem_type_for_anomaly(a)
        if pt is None or a["period"] not in window or a["severity"] not in AUTO_SEVERITIES or not is_alarm(a, better):
            continue
        k = (pt, a["period"])
        best = groups.get(k)
        rank = (-SEVERITY_RANK[a["severity"]], _KEY_ORDER.get(a["indicator_key"], 99))
        if best is None or rank < best["_rank"]:
            groups[k] = {**a, "_rank": rank, "_problem_type": pt}
    return sorted(groups.values(), key=lambda x: (x["period"], x["_problem_type"]))


def _shift_year(period: str) -> str:
    return f"{int(period[:4]) - 1}{period[4:]}"


def auto_baseline(period: str, complete_periods: list[str]) -> str:
    """База авто-диагностики (решение координатора 2026-12-13): same_period_last_year, если полных месяцев ≥ 13
    (DataCoverage.seasonality_available) и тот же месяц прошлого года есть среди полных месяцев; иначе prev_period.
    Вторая часть условия [допущение]: защищает ранние месяцы окна, у которых года назад ещё нет данных."""
    if len(complete_periods) >= YOY_MIN_MONTHS and _shift_year(period) in set(complete_periods):
        return "same_period_last_year"
    return "prev_period"


# Содержательные поля: если при пересчёте они изменились (новые строки, карта категорий, остаток, профиль),
# авто-диагностика обновляется на месте; summary_ru и llm_* пересобираются.
CONTENT_FIELDS = ("baseline_period", "baseline_kind", "anomaly_id", "profile_version", "headline", "decomposition",
                  "decomposition_target", "hot_spots", "hypotheses", "data_quality", "assessment")


def _same(old: dict, new: dict) -> bool:
    return all(old.get(k) == new.get(k) for k in CONTENT_FIELDS)


def run_auto(conn: Connection, company: dict, anomalies: list[dict], complete_periods: list[str],
             better: dict[str, str | None], sales, money) -> list[str]:
    """Авто-диагностики по группам-кандидатам (auto_candidates), база — auto_baseline.
    Группы (тип, месяц) без авто-диагностики получают новую; у существующей содержимое пересчитывается и при
    изменении обновляется на месте (тот же diagnosis_id). Авто-диагностики, переставшие быть кандидатами,
    остаются историей. Возвращает id созданных и обновлённых."""
    cid = str(company["company_id"])
    cands = auto_candidates(anomalies, complete_periods, better)
    if not cands:
        return []
    existing = {(r["problem_type"], r["period"]): r for r in conn.execute(
        select(d).where(d.c.company_id == cid, d.c.trigger == "auto")).mappings()}
    profile = data_svc.current_profile(conn, company)
    data = prepare_data(sales, money, data_svc.company_input(company))
    changed = []
    for c in cands:
        try:
            res = diagnose(data, c["_problem_type"], c["period"], auto_baseline(c["period"], complete_periods),
                           profile_answers=profile["answers"] if profile else None,
                           profile_version=profile["version"] if profile else None, use_profile=profile is not None,
                           trigger="auto", anomaly_id=c["anomaly_id"])
        except DiagnosisError as e:
            log.info("авто-диагностика %s %s пропущена: %s", c["_problem_type"], c["period"], e.message_ru)
            continue
        old = existing.get((c["_problem_type"], c["period"]))
        if old is not None:
            prev = to_contract(old)
            if _same(prev, {**res.diagnosis, "decomposition_target": round(float(res.diagnosis["decomposition_target"]), 4)}):
                continue
            changed.append(_store(conn, company, res.diagnosis, profile, replace_id=prev["diagnosis_id"])["diagnosis_id"])
        else:
            changed.append(_store(conn, company, res.diagnosis, profile)["diagnosis_id"])
    return changed
