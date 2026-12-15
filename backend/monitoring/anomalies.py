"""Поиск отклонений (контракт Anomaly v1.2.4; expected — центр ожидания, R2).

Для каждого периода t ожидаемое значение строится только по истории до t (без заглядывания
вперёд). Два предсказателя:
  * seasonal: значение того же месяца прошлого года, поправленное на изменение уровня за
    последние 1-3 месяца год к году (медиана отношений или разностей). Нужна история >= 13 мес.
  * level: медиана трёх последних месяцев (без сезонности). Нужна история >= 3 мес.
Разброс σ: робастная оценка (1.4826·MAD) ошибок того же предсказателя на прошлых месяцах.
Выбирается предсказатель с меньшим σ; так сезонность определяется по данным, а не по анкете.
Ряды, которые не могут быть отрицательными, считаются в логарифмах (отклонения в долях);
прибыль, денежный поток и проценты считаются в разностях.

Пока истории меньше 13 месяцев (сезон ещё не виден), пороги z и существенности умножаются
на short_history_z_factor и short_history_mat_factor.
Порог: отклонение выдаётся, если одновременно |z| >= z_levels[0] и существенность
(относительная для денег и штук, в процентных пунктах для процентов) >= порога уровня.
Уровень severity = старший уровень, для которого выполнены оба условия.
Правило-порог: остаток денег ниже нуля всегда даёт отклонение уровня high.
Малый объём (решение автора от 2026-12-04): если в среднем за последние 12 полных месяцев
компании меньше 30 продаж в месяц (sales_count по R18), severity статистических отклонений
компании не выше low. Правило «остаток < 0» под ограничение не попадает [допущение].
Детектор не зависит от better реестра (R20): оценка «лучше/хуже ожидаемого» — дело интерфейса.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .registry import ANOMALY_KEYS, BY_KEY, SIGNED_KEYS

LEVELS = ("low", "medium", "high")


@dataclass(frozen=True)
class AnomalyConfig:
    keys: tuple[str, ...] = ANOMALY_KEYS
    z_levels: tuple[float, float, float] = (3.0, 4.0, 5.0)
    rel_levels: tuple[float, float, float] = (0.05, 0.10, 0.20)   # деньги и штуки: доля от масштаба
    pp_levels: tuple[float, float, float] = (1.0, 2.0, 4.0)       # проценты: процентные пункты
    min_history: int = 6
    seasonal_min_history: int = 13
    min_residuals: int = 6
    sigma_floor_rel: float = 0.02
    sigma_floor_pp: float = 0.3
    use_seasonal: bool | None = None   # None: решают данные; False: только level; True: seasonal, если хватает истории
    cash_negative_rule: bool = True
    # Пока нет года истории, сезон от сдвига уровня не отличить: пороги строже [допущение]
    short_history_z_factor: float = 1.5
    short_history_mat_factor: float = 2.0
    count_sigma_floor: float = 1.0      # штуки: σ не меньше одной единицы
    # Решение автора: при малом числе продаж severity не выше low
    low_volume_sales: float | None = 30.0   # None — правило выключено
    low_volume_window: int = 12
    low_volume_cap: str = "low"
    low_volume_cap_rule: bool = False       # применять ли ограничение к правилу «остаток < 0» [допущение: нет]


MAD_K = 1.4826


def _robust_sigma(res: np.ndarray) -> float:
    res = res[np.isfinite(res)]
    if len(res) == 0:
        return float("nan")
    med = np.median(res)
    return float(MAD_K * np.median(np.abs(res - med)))


def _pred_seasonal(h: np.ndarray, mult: bool) -> float | None:
    L = len(h)
    if L < 13:
        return None
    kmax = min(3, L - 12)
    a = np.array([h[L - k] for k in range(1, kmax + 1)])
    b = np.array([h[L - 12 - k] for k in range(1, kmax + 1)])
    base = h[L - 12]
    if mult:
        if np.any(b <= 0) or base <= 0:
            return None
        return float(base * np.median(a / b))
    return float(base + np.median(a - b))


def _pred_level(h: np.ndarray, mult: bool) -> float | None:
    if len(h) < 3:
        return None
    return float(np.median(h[-3:]))


PREDICTORS = {"seasonal": _pred_seasonal, "level": _pred_level}


def _residual(actual: float, pred: float, mult: bool) -> float:
    if mult:
        if actual <= 0 or pred <= 0:
            return float("nan")
        return math.log(actual / pred)
    return actual - pred


def _past_residuals(y: np.ndarray, name: str, mult: bool) -> np.ndarray:
    f = PREDICTORS[name]
    out = []
    for j in range(len(y)):
        p = f(y[:j], mult)
        if p is not None:
            out.append(_residual(y[j], p, mult))
    return np.array(out, dtype=float)


def expected_for(y_hist: np.ndarray, key: str, cfg: AnomalyConfig) -> dict | None:
    """Ожидание и σ для следующего месяца по истории y_hist. None, если истории мало."""
    if len(y_hist) < cfg.min_history:
        return None
    unit = BY_KEY[key].unit
    mult = key not in SIGNED_KEYS and unit != "pct" and bool(np.all(y_hist[-15:] > 0))
    names = ["level"]
    if cfg.use_seasonal is not False and len(y_hist) >= cfg.seasonal_min_history:
        names.insert(0, "seasonal")
    cand = {}
    for n in names:
        pred = PREDICTORS[n](y_hist, mult)
        if pred is None:
            continue
        res = _past_residuals(y_hist, n, mult)
        cand[n] = (pred, res)
    if not cand:
        return None
    usable = {n: v for n, v in cand.items() if np.isfinite(v[1]).sum() >= cfg.min_residuals}
    if cfg.use_seasonal is True and "seasonal" in cand:
        method = "seasonal"
    elif len(usable) == 2:
        method = min(usable, key=lambda n: _robust_sigma(usable[n][1]))
    elif "seasonal" in cand:
        method = "seasonal"   # σ берётся у level, если своих ошибок мало (порог шире)
    else:
        method = "level"
    pred = cand[method][0]
    res = cand[method][1]
    if np.isfinite(res).sum() < cfg.min_residuals:
        other = cand.get("level")
        if other is None or np.isfinite(other[1]).sum() < cfg.min_residuals:
            return None
        res = other[1]
    sigma = _robust_sigma(res)
    scale = float(np.median(np.abs(y_hist[-12:])))
    if unit == "count":
        scale = max(scale, 1.0)
    if mult:
        sigma = max(sigma, cfg.sigma_floor_rel)
        if unit == "count":  # малые счётчики шумят как пуассоновские: σ(log) >= 1/√λ
            sigma = max(sigma, 1.0 / math.sqrt(max(pred, 1.0)))
    elif unit == "pct":
        sigma = max(sigma, cfg.sigma_floor_pp)
    else:
        sigma = max(sigma, cfg.sigma_floor_rel * max(scale, abs(pred), 1e-9))
        if unit == "count":
            sigma = max(sigma, cfg.count_sigma_floor)
    short = method == "level" and len(y_hist) < cfg.seasonal_min_history
    return {"expected": pred, "sigma": sigma, "mult": mult, "method": method, "scale": scale, "unit": unit,
            "short_history": short}


def _band(e: dict, z: float) -> tuple[float, float]:
    if e["mult"]:
        return e["expected"] * math.exp(-z * e["sigma"]), e["expected"] * math.exp(z * e["sigma"])
    return e["expected"] - z * e["sigma"], e["expected"] + z * e["sigma"]


def classify(actual: float, e: dict, cfg: AnomalyConfig) -> tuple[str | None, float, float]:
    """Возвращает (severity|None, z, существенность)."""
    pred = e["expected"]
    if e["mult"]:
        z = math.inf if actual <= 0 else abs(math.log(actual / pred)) / e["sigma"]
    else:
        z = abs(actual - pred) / e["sigma"]
    if e["unit"] == "pct":
        mat, levels = abs(actual - pred), cfg.pp_levels
    else:
        mat, levels = abs(actual - pred) / max(abs(pred), e["scale"], 1e-9), cfg.rel_levels
    zf, mf = (cfg.short_history_z_factor, cfg.short_history_mat_factor) if e.get("short_history") else (1.0, 1.0)
    sev = None
    for name, zl, ml in zip(LEVELS, cfg.z_levels, levels):
        if z >= zl * zf and mat >= ml * mf:
            sev = name
    return sev, z, mat


def low_volume(t: pd.DataFrame, cfg: AnomalyConfig) -> dict:
    """Среднее sales_count за последние low_volume_window полных месяцев и признак малого объёма.
    Без продаж (sales_count не вычисляется) правило не применяется."""
    if cfg.low_volume_sales is None or "sales_count" not in t.columns:
        return {"applies": False, "mean_sales_count": None, "months": 0}
    s = t["sales_count"].dropna().iloc[-cfg.low_volume_window:]
    if s.empty:
        return {"applies": False, "mean_sales_count": None, "months": 0}
    mean = float(s.mean())
    return {"applies": mean < cfg.low_volume_sales, "mean_sales_count": round(mean, 4), "months": int(len(s))}


def _cap(sev: str, cap: str) -> str:
    return LEVELS[min(LEVELS.index(sev), LEVELS.index(cap))]


def detect(table: pd.DataFrame, periods: list[str], cfg: AnomalyConfig | None = None
           ) -> tuple[list[dict], list[dict]]:
    """Отклонения по таблице показателей. periods: полные месяцы (неполный последний исключён).

    Возвращает (записи Anomaly, подробности для отчёта о качестве)."""
    cfg = cfg or AnomalyConfig()
    t = table.loc[[p for p in periods if p in table.index]]
    anomalies, details = [], []
    lv = low_volume(t, cfg)
    for key in cfg.keys:
        if key not in t.columns:
            continue
        s = t[key]
        for i, p in enumerate(t.index):
            hist = s.iloc[:i].to_numpy(dtype=float)
            actual = s.iloc[i]
            if not np.isfinite(actual):
                continue
            # история: только непрерывный хвост без пропусков
            finite = np.isfinite(hist)
            if not finite.all():
                last_gap = np.where(~finite)[0].max()
                hist = hist[last_gap + 1:]
            e = expected_for(hist, key, cfg)
            if e is None:
                continue
            sev, z, mat = classify(float(actual), e, cfg)
            raw = sev
            if sev is not None and lv["applies"]:
                sev = _cap(sev, cfg.low_volume_cap)
            lo, hi = _band(e, cfg.z_levels[0] * (cfg.short_history_z_factor if e["short_history"] else 1.0))
            details.append({"indicator_key": key, "period": p, "actual": float(actual), "expected": e["expected"],
                            "sigma": e["sigma"], "method": e["method"], "log_scale": e["mult"],
                            "z": z, "materiality": mat, "severity": sev, "severity_before_cap": raw})
            if sev is None:
                continue
            anomalies.append({
                "indicator_key": key, "period": p,
                "direction": "up" if actual > e["expected"] else "down",
                "severity": sev,
                "expected_low": round(lo, 4), "expected_high": round(hi, 4),
                "actual": round(float(actual), 4),
                # R2: expected_low <= expected <= expected_high и после округления
                "expected": min(max(round(e["expected"], 4), round(lo, 4)), round(hi, 4)),
            })
    if cfg.cash_negative_rule and "cash_balance" in t.columns:
        bal = t["cash_balance"]
        for i, p in enumerate(t.index):
            v = bal.iloc[i]
            if np.isfinite(v) and v < 0:
                prev = bal.iloc[i - 1] if i > 0 else np.nan
                hi = float(prev) if np.isfinite(prev) and prev > 0 else 0.0
                sev = _cap("high", cfg.low_volume_cap) if (lv["applies"] and cfg.low_volume_cap_rule) else "high"
                # expected не задаётся: у правила нет статистического центра ожидания [допущение]
                anomalies.append({"indicator_key": "cash_balance", "period": p, "direction": "down",
                                  "severity": sev, "expected_low": 0.0, "expected_high": round(hi, 4),
                                  "actual": round(float(v), 4)})
                details.append({"indicator_key": "cash_balance", "period": p, "actual": float(v),
                                "expected": None, "sigma": None, "method": "rule_negative_balance",
                                "log_scale": False, "z": None, "materiality": None, "severity": sev,
                                "severity_before_cap": "high"})
    anomalies.sort(key=lambda a: (a["period"], a["indicator_key"]))
    return anomalies, details
