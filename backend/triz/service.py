"""Ч18: ТРИЗ-гипотезы по снимку колеса баланса (WheelSnapshot → [TrizHypothesis]).

Правила отбора:
* ось участвует, только если у неё есть score (source = none пропускается);
* пара срабатывает: score сильной ≥ strong_min, score слабой ≤ weak_max, разрыв ≥ gap_min;
* если у пары есть condition — дополнительно показатель драйвера оси вырос к тому же месяцу
  прошлого года не меньше чем на min_increase (снимок прошлого года берётся из history; без него,
  без показателя или в предварительном колесе пара не срабатывает);
* сила противоречия = разрыв (сильная − слабая); порядок: разрыв ↓, балл слабой оси ↑, порядок в библиотеке;
* на одну слабую ось — одна гипотеза (самая сильная пара), всего не больше max_per_snapshot (3);
* confidence: medium — полный снимок, обе оси оценены по данным (source data или both) и разрыв ≥ medium_gap_min;
  иначе low; предварительный снимок — всегда low;
* id = uuid5(snapshot_id, pair_code, хеш библиотеки); created_at по умолчанию = created_at снимка,
  поэтому одинаковый вход даёт побайтно одинаковый выход.
"""
import uuid

from . import texts
from .library import load_library
from .principles import principle

NAMESPACE = uuid.UUID("6f1c0d2e-8b0a-5c1e-9a57-7d1e3c5b2a18")
DATA_SOURCES = {"data", "both"}
LLM_STUB = {"llm_used_fallback": True, "llm_numbers_verified": True}  # до подключения Ч19


def _scored(snapshot):
    return {a["block"]: a for a in snapshot["axes"] if a.get("source") != "none" and a.get("score") is not None}


def _year_ago(period):
    y, m = period.split("-")
    return f"{int(y) - 1}-{m}"


def _metric_value(snapshot, axis, metric):
    for a in snapshot["axes"]:
        if a["block"] == axis:
            for d in a.get("drivers", []):
                if d.get("metric") == metric and d.get("value") is not None:
                    return d["value"]
    return None


def _index(history):
    """Снимки той же компании по периоду (полные)."""
    return {s["period"]: s for s in (history or []) if s.get("kind") == "full" and s.get("period")}


def condition_values(pair, snapshot, history):
    """Значения условия пары: dict(value, base_value, base_period, increase, met) или None, если условия нет."""
    c = pair.condition
    if c is None:
        return None
    res = {"metric": c.metric, "value": None, "base_value": None, "base_period": None, "increase": None, "met": False}
    if snapshot.get("kind") != "full" or not snapshot.get("period"):
        return res
    base = _index(history).get(_year_ago(snapshot["period"]))
    if base is not None and base.get("company_id") != snapshot.get("company_id"):
        base = None
    v = _metric_value(snapshot, c.axis, c.metric)
    b = _metric_value(base, c.axis, c.metric) if base else None
    res.update(value=v, base_value=b, base_period=base["period"] if base else None)
    if v is not None and b is not None:
        res["increase"] = round(v - b, 6)
        res["met"] = res["increase"] >= c.min_increase
    return res


def find_contradictions(snapshot, library=None, history=None):
    """Все сработавшие пары с силой, отсортированные; без ограничения числа (для отладки и тестов).
    history — снимки той же компании (нужны для пар с condition)."""
    lib = library or load_library()
    axes = _scored(snapshot)
    found = []
    for p in lib.pairs:
        s, w = axes.get(p.strong_axis), axes.get(p.weak_axis)
        if not s or not w:
            continue
        gap = round(s["score"] - w["score"], 6)
        if not (s["score"] >= p.strong_min and w["score"] <= p.weak_max and gap >= p.gap_min):
            continue
        cond = condition_values(p, snapshot, history)
        if cond is not None and not cond["met"]:
            continue
        found.append({"pair": p, "strong": s, "weak": w, "gap": gap, "condition": cond})
    found.sort(key=lambda f: (-f["gap"], f["weak"]["score"], f["pair"].order))
    return found


def select(found, max_n):
    out, weak_used = [], set()
    for f in found:
        if f["pair"].weak_axis in weak_used:
            continue
        weak_used.add(f["pair"].weak_axis)
        out.append(f)
        if len(out) == max_n:
            break
    return out


def confidence(snapshot, f, lib):
    if snapshot["kind"] == "preliminary":
        return "low"
    both_data = f["strong"]["source"] in DATA_SOURCES and f["weak"]["source"] in DATA_SOURCES
    return "medium" if both_data and f["gap"] >= lib.medium_gap_min else "low"


def build_hypotheses(snapshot, library=None, created_at=None, max_n=None, history=None):
    """history — снимки той же компании (список или итерируемое); нужен для пар с condition.
    Без history такие пары не срабатывают."""
    lib = library or load_library()
    n = lib.max_per_snapshot if max_n is None else max_n
    ts = created_at or snapshot["created_at"]
    out = []
    for f in select(find_contradictions(snapshot, lib, history), n):
        p = f["pair"]
        out.append({
            "id": str(uuid.uuid5(NAMESPACE, f"{snapshot['snapshot_id']}|{p.code}|{lib.rules_hash}")),
            "snapshot_id": snapshot["snapshot_id"],
            "pair_code": p.code,
            "axes": [p.strong_axis, p.weak_axis],
            "contradiction_ru": texts.contradiction(p, f["strong"], f["weak"], f["condition"]),
            "principles": [principle(k) for k in p.principles],
            "idea_ru": texts.idea(p),
            "check_ru": texts.check(p),
            "confidence": confidence(snapshot, f, lib),
            **LLM_STUB,
            "created_at": ts,
        })
    return out


def build_for_history(snapshots, library=None):
    """Гипотезы для всех снимков компании: {snapshot_id: [TrizHypothesis]}."""
    lib = library or load_library()
    snaps = list(snapshots)
    return {s["snapshot_id"]: build_hypotheses(s, lib, history=snaps) for s in snaps}
