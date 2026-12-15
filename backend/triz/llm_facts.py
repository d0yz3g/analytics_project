"""Факты для Ч19: LlmTextRequest(task = "triz"). Только коды, числа и периоды — без текста:
схема LlmTextRequest не пропускает строки, кроме кодов, периодов, валют и псевдонимов.

При склейке системы запрос собирает функция Ч19 backend.llm.triz_idea.triz_request; llm_request здесь —
эталон набора facts от Ч18 и запасной путь для тестов."""
from .library import load_library
from .service import condition_values
from .texts import weak_driver


def _driver_facts(axis):
    return [{"code": d["code"], "effect": d["effect"], "metric": d.get("metric"), "value": d.get("value")}
            for d in axis.get("drivers", [])]


def triz_facts(hypothesis, snapshot, library=None, history=None):
    lib = library or load_library()
    pair = next(p for p in lib.pairs if p.code == hypothesis["pair_code"])
    ax = {a["block"]: a for a in snapshot["axes"]}
    s, w = ax[pair.strong_axis], ax[pair.weak_axis]
    wd = weak_driver(w)
    cond = condition_values(pair, snapshot, history)
    return {
        "pair_code": pair.code,
        "period": snapshot["period"],
        "snapshot_kind": snapshot["kind"],
        "confidence": hypothesis["confidence"],
        "strong_axis": pair.strong_axis,
        "strong_score": s["score"],
        "strong_source": s["source"],
        "weak_axis": pair.weak_axis,
        "weak_score": w["score"],
        "weak_source": w["source"],
        "scale_max": 10,
        "gap": round(s["score"] - w["score"], 1),
        "principles": [p["number"] for p in hypothesis["principles"]],
        "weak_driver": None if wd is None else {"code": wd["code"], "metric": wd.get("metric"), "value": wd.get("value")},
        "condition": None if cond is None else {
            "metric": cond["metric"], "value": cond["value"], "base_value": cond["base_value"],
            "base_period": cond["base_period"],
            "increase": None if cond["increase"] is None else round(cond["increase"], 1), "met": cond["met"]},
        "strong_drivers": _driver_facts(s),
        "weak_drivers": _driver_facts(w),
    }


def llm_request(hypothesis, snapshot, profile_card=None, library=None, history=None):
    """LlmTextRequest для формулировки одной гипотезы.
    profile_card — карточка без названия компании (R14); None (карточки нет) → пустая строка."""
    card = (profile_card or "")[:800]
    return {"task": "triz", "facts": triz_facts(hypothesis, snapshot, library, history),
            "profile_card": card, "language": "ru"}
