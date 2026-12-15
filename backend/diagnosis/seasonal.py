"""Ожидаемое значение показателя и значимость изменения.

Единая схема для всех сценариев. Для каждого месяца t есть базовое ожидание eₜ
(значение базы: s[t−1] или s[t−12]; для расходов и денег — база, приведённая к объёму
продаж) и остаток rₜ = log(sₜ/eₜ) (положительные ряды) или rₜ = sₜ − eₜ (прибыль, поток).
Модели остатка (кандидаты):
  * none     — прогноз остатка 0 (ожидание = базовое);
  * seasonal — только для базы «прошлый месяц»: медиана остатков того же перехода год и
               два года назад (rₜ₋₁₂, rₜ₋₂₄) — сезонность;
  * drift    — только для базы «год назад»: медиана остатков трёх предыдущих месяцев
               (тренд год к году, например инфляция).
σ модели = 1,4826 · медиана |ошибок| на всех прошлых месяцах (только история до периода;
отсчёт от нуля, поэтому систематическое смещение не завышает z). Выбирается модель
с наименьшим σ — так сезонность определяется данными, а не анкетой. Если ошибок меньше
min_residuals, σ не оценивается (z = None, значимость решает только существенность ×3).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import numpy as np

from backend.monitoring.prepare import shift_period

MAD_K = 1.4826
RECURRING_Z = 2.5


@dataclass
class Expectation:
    actual: float
    base: float
    expected: float
    method: str            # none | seasonal | drift (+ «activity:» для ожидания по объёму продаж)
    scale: str             # log | diff
    sigma: float | None
    z: float | None
    n_residuals: int
    seasonal_reference: bool = True   # есть ли история для сезонной модели (переход год назад)

    @property
    def dev_abs(self) -> float:
        return self.actual - self.expected

    @property
    def dev_pct(self) -> float | None:
        if not self.expected or not math.isfinite(self.expected):
            return None
        return (self.actual - self.expected) / abs(self.expected) * 100

    @property
    def is_flat(self) -> bool:
        return self.method.endswith("none")

    def to_dict(self) -> dict:
        r = lambda x: None if x is None or not math.isfinite(x) else round(float(x), 4)
        return {"actual": r(self.actual), "base": r(self.base), "expected": r(self.expected),
                "method": self.method, "scale": self.scale, "sigma": r(self.sigma), "z": r(self.z),
                "dev_abs": r(self.dev_abs), "dev_pct": r(self.dev_pct), "n_residuals": self.n_residuals,
                "seasonal_reference": self.seasonal_reference}


def _resid(a: float | None, e: float | None, scale: str) -> float | None:
    if a is None or e is None or not math.isfinite(a) or not math.isfinite(e):
        return None
    if scale == "log":
        return math.log(a / e) if a > 0 and e > 0 else None
    return a - e


def _pred(model: str, r: dict[str, float], t: str) -> float | None:
    if model == "none":
        return 0.0
    if model == "seasonal":
        v = [r[q] for q in (shift_period(t, -12), shift_period(t, -24)) if q in r]
        return float(np.median(v)) if v else None
    if model == "drift":
        v = [r[q] for q in (shift_period(t, -1), shift_period(t, -2), shift_period(t, -3)) if q in r]
        return float(np.median(v)) if len(v) >= 2 else None
    raise ValueError(model)


def fit(periods: list[str], actual: Callable[[str], float | None], base_expect: Callable[[str], float | None],
        period: str, kind: str, scale: str, use_seasonality: bool, min_residuals: int = 6,
        sigma_floor: float = 0.0, base_value: float | None = None, prefix: str = "") -> tuple[Expectation, Expectation] | None:
    """Возвращает (выбранная модель, модель none). base_expect(t) — базовое ожидание для t."""
    a_p, e_p = actual(period), base_expect(period)
    if a_p is None or e_p is None:
        return None
    r: dict[str, float] = {}
    for t in periods:
        if t > period:
            break
        v = _resid(actual(t), base_expect(t), scale)
        if v is not None:
            r[t] = v
    models = ["none"]
    if use_seasonality:
        models.append("seasonal" if kind == "prev_period" else "drift")
    fits = {}
    for mdl in models:
        pp = _pred(mdl, r, period)
        if pp is None:
            continue
        errs = []
        for t, v in r.items():
            if t >= period:
                continue
            q = _pred(mdl, r, t)
            if q is not None:
                errs.append(v - q)
        sg = None
        if len(errs) >= min_residuals:
            sg = max(float(MAD_K * np.median(np.abs(errs))), sigma_floor, 1e-12)
        fits[mdl] = (pp, sg, len(errs))

    def make(mdl: str) -> Expectation:
        pp, sg, n = fits[mdl]
        exp = e_p * math.exp(pp) if scale == "log" else e_p + pp
        rp = _resid(a_p, e_p, scale)
        z = None
        if sg is not None:
            if rp is None:
                z = -math.inf if a_p < exp else math.inf
            else:
                z = (rp - pp) / sg
        return Expectation(actual=a_p, base=base_value if base_value is not None else e_p, expected=exp,
                           method=prefix + mdl, scale=scale, sigma=sg, z=z, n_residuals=n,
                           seasonal_reference=seas_ref)
    seas_ref = (not use_seasonality) or any(m != "none" for m in fits)
    flat = make("none")
    cands = [m for m in fits if m != "none" and fits[m][1] is not None]
    best = flat
    if cands:
        m = min(cands, key=lambda x: fits[x][1])
        if flat.sigma is None or fits[m][1] < flat.sigma:
            best = make(m)
        elif (m == "seasonal" and flat.sigma and abs(fits[m][0]) >= RECURRING_Z * flat.sigma):
            # тот же переход год назад сам был выбросом: повторяющийся годовой всплеск
            # (премия, праздник) — это сезонность, а не проблема [допущение]
            best = make(m)
    return best, flat


def series_fit(series, period: str, baseline: str, kind: str, scale: str, use_seasonality: bool,
               min_residuals: int, min_sigma_rel: float) -> tuple[Expectation, Expectation] | None:
    """Ожидание для ряда, где базовое ожидание = значение базы (s[t−1] или s[t−12])."""
    s = series.astype(float)
    idx = list(s.index)
    pos = set(idx)
    lag = 1 if kind == "prev_period" else 12

    def get(t):
        if t not in pos:
            return None
        v = s.loc[t]
        return None if not math.isfinite(v) else float(v)
    if scale == "auto":
        hist = s[s.index <= period].dropna()
        scale = "log" if len(hist) and (hist > 0).all() else "diff"
    return fit(idx, get, lambda t: get(shift_period(t, -lag)), period, kind, scale, use_seasonality,
               min_residuals, min_sigma_rel if scale == "log" else 0.0)
