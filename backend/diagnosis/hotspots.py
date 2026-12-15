"""Горячие точки: вклад участников разреза в изменение показателя.

contribution_abs = значение участника в периоде − в базе (как в эталоне Ч4);
share_pct = contribution_abs / сумма вкладов всех участников разреза × 100.
Порядок: внутри разреза по вкладу в сторону ухудшения; между разрезами по
«непропорциональности» lift = доля в ухудшении − доля участника в базе
(разрез из двух каналов не выигрывает только потому, что участников мало).
Если включена сезонность, для порядка вклад поправляется на сезонное изменение
участника год назад (коэффициент ограничен member_ratio_clip); числа в контракте не меняются.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

UNKNOWN = "(не указан)"


@dataclass
class MemberDelta:
    dimension: str
    member: str
    value: float
    base: float
    contribution: float
    share_pct: float
    adj_contribution: float      # для порядка: с поправкой на сезон / выручку
    lift: float
    worse_share_pct: float       # доля в суммарном ухудшении (по поправленным вкладам)

    def contract(self, measure: str) -> dict:
        """Строка Diagnosis.hot_spots (v1.1+): measure по R17 задаёт сценарий."""
        return {"dimension": self.dimension, "member": self.member[:300],
                "contribution_abs": round(self.contribution, 2), "share_pct": round(self.share_pct, 2),
                "measure": measure}

    def detail(self) -> dict:
        """Строка Diagnosis.assessment.hot_spots_detail."""
        return {"dimension": self.dimension, "member": self.member[:300],
                "value": round(self.value, 2), "baseline_value": round(self.base, 2)}

    def to_dict(self) -> dict:
        return {"dimension": self.dimension, "member": self.member[:300],
                "contribution_abs": round(self.contribution, 2), "share_pct": round(self.share_pct, 2),
                "value": round(self.value, 2), "baseline_value": round(self.base, 2),
                "adj_contribution": round(self.adj_contribution, 2), "lift": round(self.lift, 4),
                "worse_share_pct": round(self.worse_share_pct, 2)}


def coverage(df: pd.DataFrame, key: str, weight: str) -> float:
    if df.empty or key not in df:
        return 0.0
    w = df[weight].abs()
    tot = w.sum()
    return float(w[df[key].notna()].sum() / tot) if tot > 0 else 0.0


def member_deltas(df: pd.DataFrame, key: str, value: str, period: str, baseline: str, dimension: str,
                  worse_is_up: bool, adjust: dict[str, float] | None = None,
                  periods_p: list[str] | None = None, periods_b: list[str] | None = None) -> list[MemberDelta]:
    """df: строки с колонками period, key, value. periods_p/periods_b — окна вместо одного месяца.
    adjust: ожидаемое «нормальное» изменение участника (вычитается для порядка)."""
    pp = periods_p or [period]
    pb = periods_b or [baseline]
    d = df[[key, value, "period"]].copy()
    d[key] = d[key].fillna(UNKNOWN)
    a = d[d["period"].isin(pp)].groupby(key)[value].sum()
    b = d[d["period"].isin(pb)].groupby(key)[value].sum()
    t = pd.DataFrame({"value": a, "base": b}).fillna(0.0)
    if t.empty:
        return []
    t["c"] = t["value"] - t["base"]
    total = t["c"].sum()
    t["share"] = t["c"] / total * 100 if total else 0.0
    adj = pd.Series(adjust or {}, dtype=float).reindex(t.index).fillna(0.0)
    t["adj"] = t["c"] - adj
    sign = 1.0 if worse_is_up else -1.0
    worse = (t["adj"] * sign).clip(lower=0)
    wtot = worse.sum()
    t["wshare"] = worse / wtot * 100 if wtot > 0 else 0.0
    btot = t["base"].abs().sum()
    t["bshare"] = t["base"].abs() / btot * 100 if btot > 0 else 0.0
    t["lift"] = (t["wshare"] - t["bshare"]) / 100
    t = t.sort_values("adj", ascending=not worse_is_up)
    return [MemberDelta(dimension, str(m), float(r.value), float(r.base), float(r.c), float(r.share),
                        float(r.adj), float(r.lift), float(r.wshare)) for m, r in t.iterrows()]


def pick(deltas: list[MemberDelta], worse_is_up: bool, k: int) -> list[MemberDelta]:
    sign = 1.0 if worse_is_up else -1.0
    # участник должен ухудшать показатель и по сырым числам, и с поправкой на сезон/объём
    out = [m for m in deltas if m.adj_contribution * sign > 0 and m.contribution * sign > 0
           and m.member != UNKNOWN]
    return out[:k]


def dimension_score(deltas: list[MemberDelta], worse_is_up: bool, total: float) -> float:
    """Насколько разрез «объясняет» изменение: max lift участника × доля ухудшения разреза
    в общем изменении (не больше 1). Маленький разрез с одним растущим участником
    не выходит наверх, если его вклад мал."""
    if not deltas or not total:
        return 0.0
    sign = 1.0 if worse_is_up else -1.0
    worse = sum(max(0.0, m.adj_contribution * sign) for m in deltas)
    mass = min(1.0, worse / abs(total))
    return max(0.0, max(m.lift for m in deltas)) * mass


PROFILE_DIM_WEIGHT = 0.9  # разрез, добавленный профилем, не вытесняет базовый при близкой силе [допущение]


def order_dimensions(deltas: dict[str, list[MemberDelta]], worse_up: dict[str, bool], total: float, k: int,
                     priority: set[str] | None = None, base_dims: tuple[str, ...] = ()
                     ) -> tuple[list[MemberDelta], dict[str, float]]:
    """Разрезы по убыванию dimension_score (для разрезов профиля × 0,9); внутри разреза —
    по вкладу в ухудшение (приоритетные статьи профиля с долей >= 20 % — первыми)."""
    pr = priority or set()
    scores = {d: dimension_score(lst, worse_up[d], total) for d, lst in deltas.items()}
    w = {d: (1.0 if (not base_dims or d in base_dims) else PROFILE_DIM_WEIGHT) for d in deltas}
    out: list[MemberDelta] = []
    for d in sorted(deltas, key=lambda x: -scores[x] * w[x]):
        chosen = pick(deltas[d], worse_up[d], k)
        chosen = sorted(chosen, key=lambda m: -(1 if (m.member in pr and m.worse_share_pct >= 20) else 0))
        out += chosen
    return out, scores
