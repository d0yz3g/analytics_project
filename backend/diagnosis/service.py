"""Точка входа диагностики.

    data = prepare_data(sales_rows, money_rows, company)          # один раз
    res = diagnose(data, "sales_drop", "2026-08", "prev_period", profile_answers, profile_version=3)
    res.diagnosis      # контракт Diagnosis v1.2.2 (assessment, decomposition_target, hot_spots.measure;
                       # summary_ru = null: тексты делает Ч9)
    res.assessment     # внутренняя оценка: всё из diagnosis.assessment плюс status_ru, dimensions_used,
                       # profile_used, dimension_scores, hypotheses_detail, expected_without_seasonality
    res.facts          # числа сценария для Ч9 / LLM (названия здесь реальные)

diagnose_from_anomaly(data, anomaly, ...) — запуск по отклонению мониторинга (trigger = auto).
"""
from __future__ import annotations

import copy
import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping

from .config import DiagnosisConfig
from .data import DiagnosisData, shift_period
from .hypotheses import build_hypotheses
from .profile_ctx import ProfileContext, build_context
from .scenarios import RUNNERS, ScenarioResult, measure_for
from .seasonal import Expectation

PROBLEM_TYPES = tuple(RUNNERS)
BASELINE_KINDS = ("prev_period", "same_period_last_year")
STATUS_RU = {
    "confirmed": "Ухудшение подтверждено: оно больше обычного разброса с учётом сезона",
    "expected_change": "Изменение похоже на обычное для сезона или объёма продаж",
    "not_significant": "Изменение в пределах обычного разброса",
    "no_deterioration": "Показатель не ухудшился",
    "insufficient_history": "Истории мало, чтобы отличить проблему от обычного разброса: показаны только разложение и точки",
}
# отклонение мониторинга → сценарий: (indicator_key, direction) -> problem_type
ANOMALY_MAP = {
    ("revenue", "down"): "sales_drop", ("units_sold", "down"): "sales_drop",
    ("sales_count", "down"): "sales_drop", ("avg_check", "down"): "sales_drop",
    ("active_customers", "down"): "sales_drop",
    ("profit", "down"): "profit_drop", ("gross_margin_pct", "down"): "profit_drop",
    ("profit_margin_pct", "down"): "profit_drop", ("cogs", "up"): "profit_drop",
    ("cash_balance", "down"): "cash_gap", ("net_cash_flow", "down"): "cash_gap",
    ("cash_in", "down"): "cash_gap", ("months_of_cash", "down"): "cash_gap",
    ("opex", "up"): "cost_growth", ("cash_out", "up"): "cost_growth",
    ("cost_to_revenue_pct", "up"): "cost_growth",
}


class DiagnosisError(ValueError):
    """code совпадает с api_error_codes контракта: validation_error | not_enough_data."""
    def __init__(self, code: str, message_ru: str):
        super().__init__(message_ru)
        self.code = code
        self.message_ru = message_ru


@dataclass
class DiagnosisResult:
    diagnosis: dict
    assessment: dict
    facts: dict = field(repr=False, default_factory=dict)
    hypotheses_meta: list[dict] = field(repr=False, default_factory=list)

    def to_dict(self) -> dict:
        return {"diagnosis": self.diagnosis, "assessment": self.assessment}


def _r(x, nd=2):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return None
    return round(float(x), nd)


def baseline_for(period: str, kind: str) -> str:
    if kind not in BASELINE_KINDS:
        raise DiagnosisError("validation_error", f"Неизвестный вид базы: {kind}")
    return shift_period(period, -1 if kind == "prev_period" else -12)


def _clean(o):
    """JSON-совместимые числа (без numpy) для facts."""
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if hasattr(o, "item"):
        o = o.item()
    if isinstance(o, float):
        return None if not math.isfinite(o) else round(o, 4)
    return o


def diagnose(data: DiagnosisData, problem_type: str, period: str, baseline_kind: str = "prev_period",
             profile_answers: Mapping[str, Any] | None = None, profile_version: int | None = None,
             use_profile: bool = True, trigger: str = "manual", anomaly_id: str | None = None,
             config: DiagnosisConfig | None = None, diagnosis_id: str | None = None,
             created_at: str | None = None) -> DiagnosisResult:
    cfg = config or DiagnosisConfig()
    if problem_type not in RUNNERS:
        raise DiagnosisError("validation_error", f"Неизвестный тип проблемы: {problem_type}")
    if trigger not in ("auto", "manual"):
        raise DiagnosisError("validation_error", f"Неизвестный trigger: {trigger}")
    b = baseline_for(period, baseline_kind)
    if not data.has(period) or not data.has(b):
        raise DiagnosisError("not_enough_data", f"Нет данных за период {period} или базу {b}")
    if problem_type in ("sales_drop", "profit_drop", "cost_growth") and data.sales.empty and problem_type != "cost_growth":
        raise DiagnosisError("not_enough_data", "Нет строк продаж")
    if problem_type != "sales_drop" and data.money.empty:
        raise DiagnosisError("not_enough_data", "Нет денежных строк")
    ctx: ProfileContext = build_context(profile_answers, use_profile)
    res: ScenarioResult = RUNNERS[problem_type](data, period, b, baseline_kind, ctx, cfg)
    hyps = build_hypotheses(res, ctx)

    notes = list(data.notes) + list(res.notes)
    if period not in data.complete:
        notes.append(f"Период {period} неполный: данные обрываются раньше конца месяца, выводы предварительные")
    e = res.expectation
    year_window = problem_type == "cash_gap" and res.facts.get("L") == 12
    if year_window:
        notes.append("Окно 12 месяцев: ожидание = прошлогоднее окно, приведённое к объёму продаж, без поправки "
                     "на тренд последних месяцев; отклонение в оценке совпадает с суммой разложения")
    elif e is None or e.is_flat:
        notes.append("Сезонная модель не выбрана (мало истории или без неё разброс меньше): ожидание = база" + (", приведённая к объёму продаж" if e is not None and e.method.startswith("activity") else ""))
    if e is not None and e.z is None:
        notes.append(f"Прошлых месяцев для оценки разброса меньше {cfg.min_residuals}: значимость не оценивается")
    elif e is not None and not e.seasonal_reference:
        notes.append("Нет того же месяца год назад: сезонность не проверена, пороги значимости строже")
    if problem_type == "cash_gap":
        notes.append("Разложение cash_gap: отклонение чистого потока окна от ожидаемого (база, приведённая к объёму продаж)")
    if problem_type == "sales_drop":
        notes.append("Фактор avg_check: изменение цен за единицу при прежней структуре продаж")

    change_abs = _r(res.change_abs)
    # R4 (б): для sales_drop, profit_drop, cost_growth цель = headline.change_abs; для cash_gap —
    # отклонение чистого потока окна от ожидаемого (facts.dev)
    target = change_abs if problem_type != "cash_gap" else _r(res.facts["dev"])
    contract_assessment = {
        "status": res.status,
        "severity": res.severity if res.status == "confirmed" else None,
        "headline_value": _r(res.actual), "headline_baseline_value": _r(res.base),
        "expected": expected_contract(e),
        "profile_dimensions": [d for d in ctx.profile_dimensions(problem_type) if d in res.all_deltas],
        "hot_spots_detail": [h.detail() for h in res.hot_spots],
    }
    diag = {
        "diagnosis_id": diagnosis_id or str(uuid.uuid4()),
        "problem_type": problem_type,
        "period": period,
        "baseline_period": b,
        "baseline_kind": baseline_kind,
        "trigger": trigger,
        "anomaly_id": anomaly_id,
        "profile_version": profile_version if ctx.used else None,
        "headline": {"metric": res.metric, "change_abs": change_abs, "change_pct": _r(res.change_pct)},
        "decomposition": res.decomposition,
        "decomposition_target": target,
        "hot_spots": [h.contract(measure_for(problem_type, h.dimension)) for h in res.hot_spots],
        "hypotheses": [{k: h[k] for k in ("code", "text_ru", "evidence", "confidence")} for h in hyps],
        "data_quality": {"rows_used": int(data.rows_used), "rows_dropped": int(data.rows_dropped),
                         "notes": [n[:500] for n in dict.fromkeys(notes)]},
        "assessment": contract_assessment,
        "summary_ru": None,
        "llm_used_fallback": None,
        "llm_numbers_verified": None,
        "created_at": created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    assessment = {   # внутренний результат: контрактные поля + служебные (в контракт не выводятся)
        **copy.deepcopy(contract_assessment),
        "status_ru": STATUS_RU[res.status],
        "expected": e.to_dict() if e else None,
        "expected_without_seasonality": res.flat_expectation.to_dict() if res.flat_expectation else None,
        "dimensions_used": list(res.all_deltas),
        "profile_used": ctx.used,
        "dimension_scores": res.facts.get("dimension_scores", {}),
        "hot_spots_detail": [h.to_dict() for h in res.hot_spots],
        "hypotheses_detail": [{"code": h["code"], "strength": h["_strength"], "profile_boost": h["_boost"],
                               "member": h["_member"]} for h in hyps],
    }
    return DiagnosisResult(diag, assessment, _clean({k: v for k, v in res.facts.items()}), hyps)


def expected_contract(e: Expectation | None) -> dict | None:
    """assessment.expected по схеме v1.2.2 (R19): expected и dev_abs в единицах показателя,
    dev_abs = actual − expected, dev_pct = dev_abs / |expected| × 100; scale log | diff."""
    if e is None:
        return None
    exp = _r(e.expected)
    act = _r(e.actual)
    if exp is None or act is None:
        return None
    dev = round(act - exp, 2)
    return {"expected": exp, "sigma": _r(e.sigma, 6), "z": _r(e.z, 4), "method": e.method, "scale": e.scale,
            "dev_abs": dev, "dev_pct": _r(dev / abs(exp) * 100, 4) if exp else None}


def problem_type_for_anomaly(anomaly: Mapping[str, Any]) -> str | None:
    return ANOMALY_MAP.get((anomaly.get("indicator_key"), anomaly.get("direction")))


def diagnose_from_anomaly(data: DiagnosisData, anomaly: Mapping[str, Any], baseline_kind: str = "prev_period",
                          **kw) -> DiagnosisResult | None:
    """Автоматический запуск по Anomaly (контракт v1.2). Возвращает None, если отклонение не ведёт
    ни к одному сценарию (например, рост выручки)."""
    pt = problem_type_for_anomaly(anomaly)
    if pt is None:
        return None
    return diagnose(data, pt, anomaly["period"], baseline_kind, trigger="auto",
                    anomaly_id=anomaly.get("anomaly_id"), **kw)
