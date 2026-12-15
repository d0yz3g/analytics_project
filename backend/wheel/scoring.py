"""Оценка осей колеса и сборка WheelSnapshot (контракт v1.2.3: драйверы с metric и value, none_reason_ru)."""
from __future__ import annotations

import uuid
from decimal import ROUND_HALF_UP, Decimal
from datetime import datetime, timezone
from typing import Any, Mapping

from .rules import (BLOCKS, COMPARE_OPS, eval_condition, metric_driver_code, profile_driver_code)

NAMESPACE = uuid.UUID("5b0f6f0e-6a3c-4c1e-9d7e-17c0a17e0017")  # пространство имён для snapshot_id


def fmt_num(x: float, digits: int = 1) -> str:
    """Число для текста: один знак после запятой, запятая как разделитель, минус «−»."""
    q = Decimal(1).scaleb(-digits)
    s = str(Decimal(repr(abs(x))).quantize(q, rounding=ROUND_HALF_UP)).replace(".", ",")
    if s.endswith(",0"):
        s = s[:-2]
    if x < 0 and s not in ("0",):
        s = "−" + s
    return s


def fmt_signed(x: float) -> str:
    s = fmt_num(x)
    return s if s.startswith("−") or s == "0" else "+" + s


def normalize(value: float, bad: float, good: float) -> float:
    t = (value - bad) / (good - bad)
    return max(0.0, min(1.0, t)) * 10.0


def _round(x: float, digits: int) -> float:
    """Округление половины вверх от десятичной записи (как в текстах драйверов)."""
    return float(Decimal(repr(x)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def shown_value(x: float, digits: int = 1) -> float:
    """Число, которое стоит в text_ru вместо {value} (R22): округление половины вверх, без «−0»."""
    return _round(x, digits) + 0.0


def _metric_text(template: str, metric_id: str, value: float) -> str:
    signed = metric_id.endswith("_yoy") or metric_id in ("channel_shock", "supplier_payments_vs_revenue")
    return template.replace("{value}", fmt_signed(value) if signed else fmt_num(value))


def _answer_text(question: str, answer: Any, labels: Mapping[str, Mapping[str, str]]) -> str:
    vals = answer if isinstance(answer, list) else [answer]
    return ", ".join(labels.get(question, {}).get(v, str(v)) for v in vals)


def _metric_applies(m: Mapping[str, Any], answers: Mapping[str, Any]) -> bool:
    if "only_profile" in m:
        c = m["only_profile"]
        return answers.get(c["question"]) == c["equals"]
    if "unless_profile" in m:
        c = m["unless_profile"]
        return answers.get(c["question"]) != c["equals"]
    return True


def profile_score(block: str, ax: Mapping[str, Any], answers: Mapping[str, Any]) -> float | None:
    prof = ax.get("profile")
    if not prof:
        return None
    ans = answers.get(prof["question"])  # нет ключа или null → нет признака
    if ans is None or (isinstance(ans, list) and not ans):
        return None
    score = None
    for r in prof["rules"]:
        if eval_condition(r["when"], ans):
            score = float(r["score"])
            break
    if score is None:
        return None
    b = prof.get("bonus")
    if b and eval_condition(b["when"], ans):
        score = min(float(b["max"]), score + float(b["add"]))
    return score


def score_axis_data(block: str, ax: Mapping[str, Any], metrics: Mapping[str, float | None],
                    answers: Mapping[str, Any], params: Mapping[str, Any]) -> tuple[float | None, list[dict]]:
    """Балл оси по данным и драйверы показателей."""
    applicable = [m for m in ax["metrics"] if _metric_applies(m, answers)]
    total_w = sum(float(m["weight"]) for m in applicable)
    acc, used_w, drivers = 0.0, 0.0, []
    for m in applicable:
        v = metrics.get(m["id"])
        if v is None:
            continue
        pts = normalize(v, float(m["bad"]), float(m["good"]))
        acc += pts * float(m["weight"])
        used_w += float(m["weight"])
        drivers.append({"code": metric_driver_code(block, m["id"]),
                        "text_ru": _metric_text(m["text_ru"], m["id"], v),
                        "effect": "up" if pts >= float(params["driver_up_min_points"]) else "down",
                        "metric": m["id"], "value": shown_value(v),
                        "_points": pts, "_weight": float(m["weight"])})
    if total_w <= 0 or used_w < float(params["min_weight_share"]) * total_w:
        return None, []
    # сначала то, что сильнее всего тянет балл вниз
    drivers.sort(key=lambda d: (d["_points"] - 5.0) * d["_weight"])
    return acc / used_w, drivers


def find_mismatch(ax: Mapping[str, Any], answers: Mapping[str, Any],
                  metrics: Mapping[str, float | None]) -> dict | None:
    prof = ax.get("profile")
    if not prof:
        return None
    ans = answers.get(prof["question"])
    if ans is None:
        return None
    for mm in ax.get("mismatch") or []:
        if not eval_condition(mm["when_profile"], ans):
            continue
        ok = True
        for c in mm["checks"]:
            v = metrics.get(c["metric"])
            if v is None or not COMPARE_OPS[c["op"]](v, float(c["value"])):
                ok = False
                break
        if ok:
            data_says = mm["data_says"]
            for c in mm["checks"]:
                data_says = data_says.replace("{" + c["metric"] + "}", fmt_num(metrics[c["metric"]]))
            return {"profile_says": mm["profile_says"], "data_says": data_says}
    return None


def _profile_missing_reason(ax: Mapping[str, Any], answers: Mapping[str, Any]) -> str:
    prof = ax.get("profile")
    if not prof:
        return "эта ось не оценивается"
    q = prof["question"]
    if q not in answers:
        return "нет ответа на вопрос анкеты"
    if answers[q] is None or answers[q] == []:
        return "в анкете выбран ответ «Затрудняюсь ответить»"
    return prof.get("no_signal_ru") or "ответ анкеты не даёт признака для оценки"


def none_reason(ax: Mapping[str, Any], answers: Mapping[str, Any], metrics: Mapping[str, float | None] | None,
                reasons: Mapping[str, str] | None) -> str:
    """Текст для none_reason_ru: чего не хватает по данным и по анкете (до 500 знаков)."""
    if metrics is None:
        data = "данные ещё не загружены"
    else:
        applicable = [m for m in ax["metrics"] if _metric_applies(m, answers)]
        items: list[str] = []
        for m in applicable:
            if metrics.get(m["id"]) is None:
                r = (reasons or {}).get(m["id"], "показатель не рассчитан")
                if r not in items:
                    items.append(r)
        if items:
            data = "; ".join(items)
        else:  # показатели есть, но их вес меньше порога (сейчас при текущих правилах не встречается)
            data = "рассчитана только небольшая часть показателей оси"
    text = f"По данным: {data}. По анкете: {_profile_missing_reason(ax, answers)}."
    return text if len(text) <= 500 else text[:497] + "..."


def build_axis(block: str, ax: Mapping[str, Any], rules: Mapping[str, Any], answers: Mapping[str, Any],
               metrics: Mapping[str, float | None] | None, reasons: Mapping[str, str] | None = None) -> dict:
    params = rules["params"]
    nd = int(params["round_digits"])
    ds, drivers = (None, [])
    if metrics is not None:
        ds, drivers = score_axis_data(block, ax, metrics, answers, params)
    ps = profile_score(block, ax, answers)
    if ps is not None:
        prof = ax["profile"]
        drivers = drivers + [{
            "code": profile_driver_code(block),
            "text_ru": prof["text_ru"].replace("{answer}", _answer_text(prof["question"],
                                                                         answers[prof["question"]],
                                                                         rules["answer_labels_ru"])),
            "effect": "up" if ps >= float(params["driver_up_min_points"]) else "down",
            "metric": None, "value": None}]
    drivers = [{k: d[k] for k in ("code", "text_ru", "effect", "metric", "value")} for d in drivers]

    if ds is not None and ps is not None:
        source = "both"
    elif ds is not None:
        source = "data"
    elif ps is not None:
        source = "profile"
    else:
        source = "none"
    ds_r = _round(ds, nd) if ds is not None else None
    ps_r = _round(ps, nd) if ps is not None else None
    axis = {
        "block": block,
        "score": ds_r if ds is not None else ps_r,   # данные главнее анкеты (R6)
        "source": source,
        "data_score": ds_r,
        "profile_score": ps_r if source == "both" or source == "profile" else None,
        "drivers": drivers if source != "none" else [],
        "mismatch": find_mismatch(ax, answers, metrics) if source == "both" and metrics is not None else None,
        "none_reason_ru": none_reason(ax, answers, metrics, reasons) if source == "none" else None,
    }
    return axis


def snapshot_id(company_id: str, kind: str, period: str | None, profile_version: int, rules_hash: str) -> str:
    key = f"{company_id}|{kind}|{period or '-'}|{profile_version}|{rules_hash}"
    return str(uuid.uuid5(NAMESPACE, key))


def iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def assemble(company_id: str, kind: str, period: str | None, profile_version: int, axes: list[dict],
             rules: Mapping[str, Any], created_at: str | None) -> dict:
    assert [a["block"] for a in axes] == list(BLOCKS)
    return {
        "snapshot_id": snapshot_id(company_id, kind, period, profile_version, rules["_hash"]),
        "company_id": company_id,
        "period": period,
        "kind": kind,
        "profile_version": int(profile_version),
        "created_at": created_at or iso_now(),
        "axes": axes,
    }
