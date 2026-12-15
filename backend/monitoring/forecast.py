"""Простой прогноз месячных рядов и его проверка против наивной модели.

Методы-кандидаты:
  naive            последнее значение (эталон «наивной модели»)
  seasonal_naive   значение того же месяца прошлого года
  seasonal_adj     тот же месяц прошлого года с поправкой на изменение уровня (как в anomalies)
  holt_damped      экспоненциальное сглаживание с затухающим трендом (statsmodels), без сезона
  holt_winters     Хольт-Винтерс: затухающий тренд + сезонность 12 (statsmodels), история >= 24 мес.

Проверка: скользящее начало прогноза (rolling origin) по последним 12 месяцам истории,
горизонт 1-3 месяца. Для каждого метода считаются MAE, sMAPE, MAE по горизонту 1 и отношение
MAE метода к MAE наивной модели (rel_mae_naive < 1 значит «лучше наивной»).
Для прогноза выбирается метод с наименьшим MAE на этой проверке [допущение: выбор и оценка
идут на одних и тех же окнах, поэтому оценка выбранного метода немного оптимистична;
таблица в отчёте о качестве даёт ошибки всех методов].
Интервал 80%: эмпирические квантили 10% и 90% ошибок выбранного метода на проверке
для того же горизонта (не меньше 4 ошибок), иначе ±1.28·σ(h=1)·√h.

Внутренний результат forecast_series()/forecast_all() хранит проверку всех методов-кандидатов.
Наружу (контракт Forecast v1.2.4) отдаёт to_forecast_contract(): key, base_period, method
(внутреннее имя метода совпадает с enums.json → forecast_methods; остаток денег — derived:<метод>),
interval_level, history_months, points, backtest {method, mae, mae_naive, smape} выбранного метода
и beats_naive = backtest.mae < backtest.mae_naive (R10). Для derived:<метод> backtest относится
к ряду-источнику net_cash_flow, backtest.method = method.
"""
from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

from .prepare import shift_period
from .registry import FORECAST_KEYS, SIGNED_KEYS


def _naive(y, h):
    return np.repeat(y[-1], h)


def _snaive(y, h):
    return np.array([y[len(y) - 12 + (i % 12)] for i in range(h)], dtype=float)


def _seasonal_adj(y, h):
    L = len(y)
    kmax = min(3, L - 12)
    a = np.array([y[L - k] for k in range(1, kmax + 1)])
    b = np.array([y[L - 12 - k] for k in range(1, kmax + 1)])
    base = _snaive(y, h)
    if np.all(y[-15:] > 0) and np.all(b > 0):
        return base * float(np.median(a / b))
    return base + float(np.median(a - b))


def _holt(y, h):
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        m = ExponentialSmoothing(y, trend="add", damped_trend=True, seasonal=None,
                                 initialization_method="estimated").fit(optimized=True)
        return np.asarray(m.forecast(h), dtype=float)


def _hw(y, h):
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    seasonal = "mul" if np.all(y > 0) else "add"
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        m = ExponentialSmoothing(y, trend="add", damped_trend=True, seasonal=seasonal,
                                 seasonal_periods=12, initialization_method="estimated").fit(optimized=True)
        f = np.asarray(m.forecast(h), dtype=float)
    if not np.all(np.isfinite(f)):
        raise ValueError("nonfinite forecast")
    return f


@dataclass(frozen=True)
class Method:
    name: str
    min_len: int
    fn: Callable[[np.ndarray, int], np.ndarray]


METHODS: tuple[Method, ...] = (
    Method("naive", 1, _naive),
    Method("seasonal_naive", 12, _snaive),
    Method("seasonal_adj", 13, _seasonal_adj),
    Method("holt_damped", 10, _holt),
    Method("holt_winters", 24, _hw),
)


CONTRACT_METHODS: frozenset[str] = frozenset(m.name for m in METHODS)   # = enums.json → forecast_methods


def contract_method(method: str) -> str:
    """Имя метода для контракта: внутреннее имя без перевода; проверка, что оно из списка Ч3."""
    base = method.split(":", 1)[1] if method.startswith("derived:") else method
    if base not in CONTRACT_METHODS or (method != base and not method.startswith("derived:")):
        raise ValueError(f"метод прогноза вне контракта: {method}")
    return method


@dataclass(frozen=True)
class ForecastConfig:
    keys: tuple[str, ...] = FORECAST_KEYS
    horizon: int = 3
    backtest_points: int = 12
    min_train_seasonal: int = 24
    min_train: int = 6
    interval_q: tuple[float, float] = (0.10, 0.90)


def _safe(fn, y, h):
    try:
        f = fn(y, h)
        return f if np.all(np.isfinite(f)) else None
    except Exception:  # noqa: BLE001 — сбой оптимизатора statsmodels не должен ронять мониторинг
        return None


def _smape(a, f):
    d = (np.abs(a) + np.abs(f))
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(d > 0, 2 * np.abs(a - f) / d, 0.0)
    return float(np.mean(r) * 100)


def backtest(y: np.ndarray, cfg: ForecastConfig) -> tuple[dict, dict, list[str]]:
    """Возвращает (метрики по методам, ошибки по методам и горизонтам, список методов)."""
    n = len(y)
    min_train = cfg.min_train_seasonal if n - cfg.min_train_seasonal >= 3 else max(cfg.min_train, 13 if n >= 16 else 3)
    start = max(min_train, n - cfg.backtest_points)
    methods = [m for m in METHODS if m.min_len <= start]
    errs = {m.name: {h: [] for h in range(1, cfg.horizon + 1)} for m in methods}
    pairs = {m.name: ([], []) for m in methods}
    for o in range(start, n):
        train = y[:o]
        H = min(cfg.horizon, n - o)
        for m in methods:
            f = _safe(m.fn, train, H)
            if f is None:
                f = _naive(train, H)  # сбой метода засчитывается как наивный прогноз
            for h in range(1, H + 1):
                a = y[o + h - 1]
                errs[m.name][h].append(a - f[h - 1])
                pairs[m.name][0].append(a)
                pairs[m.name][1].append(f[h - 1])
    metrics = {}
    for m in methods:
        a, f = np.array(pairs[m.name][0]), np.array(pairs[m.name][1])
        if len(a) == 0:
            continue
        metrics[m.name] = {"mae": float(np.mean(np.abs(a - f))),
                           "mae_h1": float(np.mean(np.abs(errs[m.name][1]))) if errs[m.name][1] else None,
                           "smape_pct": _smape(a, f), "n": int(len(a))}
    base = metrics.get("naive", {}).get("mae")
    sbase = metrics.get("seasonal_naive", {}).get("mae")
    for v in metrics.values():
        v["rel_mae_naive"] = None if not base else v["mae"] / base
        v["rel_mae_seasonal_naive"] = None if not sbase else v["mae"] / sbase
    return metrics, errs, [m.name for m in methods]


def _beats(metrics: dict, best: str) -> bool:
    """R10: beats_naive = mae выбранного < mae наивной; сравниваются округлённые (как в контракте) значения."""
    mae, base = metrics[best]["mae"], metrics.get("naive", {}).get("mae")
    return base is not None and round(mae, 4) < round(base, 4)


def forecast_series(key: str, periods: list[str], values: np.ndarray, cfg: ForecastConfig | None = None) -> dict | None:
    cfg = cfg or ForecastConfig()
    y = np.asarray(values, dtype=float)
    if len(y) < cfg.min_train + 3 or not np.all(np.isfinite(y)) or np.all(y == 0):
        return None  # короткий ряд или статья, которой нет (все нули)
    metrics, errs, names = backtest(y, cfg)
    if not metrics:
        return None
    best = min(metrics, key=lambda n: (metrics[n]["mae"], n != "naive"))
    fn = next(m.fn for m in METHODS if m.name == best)
    f = _safe(fn, y, cfg.horizon)
    if f is None:   # метод выбран, но на полной истории не сошёлся: честно отдаём наивный
        best, f = "naive", _naive(y, cfg.horizon)
    sig1 = np.std(errs[best][1], ddof=1) if len(errs[best][1]) >= 2 else float("nan")
    points = []
    for h in range(1, cfg.horizon + 1):
        e = np.array(errs[best].get(h, []), dtype=float)
        if len(e) >= 4:
            lo, hi = f[h - 1] + np.quantile(e, cfg.interval_q[0]), f[h - 1] + np.quantile(e, cfg.interval_q[1])
        elif np.isfinite(sig1):
            w = 1.2816 * sig1 * math.sqrt(h)
            lo, hi = f[h - 1] - w, f[h - 1] + w
        else:
            lo = hi = None
        if lo is not None and key not in SIGNED_KEYS:
            lo = max(lo, 0.0)
        points.append({"period": shift_period(periods[-1], h), "value": round(float(f[h - 1]), 4),
                       "low": None if lo is None else round(float(min(lo, f[h - 1])), 4),
                       "high": None if hi is None else round(float(max(hi, f[h - 1])), 4)})
    return {"indicator_key": key, "method": best, "train_from": periods[0], "train_to": periods[-1],
            "history_months": len(y), "horizon": cfg.horizon, "points": points,
            "backtest": {k: {kk: (None if vv is None else round(vv, 4) if isinstance(vv, float) else vv)
                             for kk, vv in v.items()} for k, v in metrics.items()},
            "beats_naive": _beats(metrics, best)}


def forecast_all(table: pd.DataFrame, periods: list[str], cfg: ForecastConfig | None = None) -> list[dict]:
    cfg = cfg or ForecastConfig()
    t = table.loc[[p for p in periods if p in table.index]]
    out = []
    for key in cfg.keys:
        if key not in t.columns:
            continue
        s = t[key]
        ok = s.notna()
        if not ok.any():
            continue
        # непрерывный хвост без пропусков
        idx = np.where(~ok.to_numpy())[0]
        s = s.iloc[idx.max() + 1:] if len(idx) else s
        fc = forecast_series(key, list(s.index), s.to_numpy(), cfg)
        if fc:
            out.append(fc)
    # остаток денег: последний остаток + накопленный прогноз чистого потока
    if "cash_balance" in t.columns and t["cash_balance"].notna().any():
        ncf = next((f for f in out if f["indicator_key"] == "net_cash_flow"), None)
        last = t["cash_balance"].dropna()
        if ncf and last.index[-1] == ncf["train_to"]:
            b = float(last.iloc[-1]); lo = hi = b; pts = []
            for p in ncf["points"]:
                b += p["value"]
                lo = None if (lo is None or p["low"] is None) else lo + p["low"]
                hi = None if (hi is None or p["high"] is None) else hi + p["high"]
                pts.append({"period": p["period"], "value": round(b, 4),
                            "low": None if lo is None else round(lo, 4), "high": None if hi is None else round(hi, 4)})
            out.append({"indicator_key": "cash_balance", "method": f"derived:{ncf['method']}",
                        "train_from": ncf["train_from"], "train_to": ncf["train_to"],
                        "history_months": ncf["history_months"], "horizon": ncf["horizon"],
                        "points": pts, "backtest": ncf["backtest"], "beats_naive": ncf["beats_naive"],
                        "source_method": ncf["method"]})
    return out


def contract_backtest(fc: dict) -> dict | None:
    """backtest контракта: метрики выбранного метода (для derived — метода ряда-источника)."""
    src = fc.get("source_method", fc["method"])
    m, n = fc["backtest"].get(src), fc["backtest"].get("naive")
    if not m or not n or m.get("mae") is None or n.get("mae") is None or m.get("smape_pct") is None:
        return None
    return {"method": contract_method(fc["method"]), "mae": round(float(m["mae"]), 4),
            "mae_naive": round(float(n["mae"]), 4), "smape": round(min(max(float(m["smape_pct"]), 0.0), 200.0), 4)}


def to_forecast_contract(fc: dict, cfg: ForecastConfig | None = None) -> dict | None:
    """Внутренний прогноз -> запись контракта Forecast v1.2.4 (с backtest и beats_naive).
    Если у какой-то точки нет интервала, запись не выдаётся (low и high в контракте обязательны).
    Если проверки нет (не должно случаться), backtest и beats_naive не выдаются (оба необязательные)."""
    cfg = cfg or ForecastConfig()
    if any(p["low"] is None or p["high"] is None for p in fc["points"]):
        return None
    rec = {"key": fc["indicator_key"], "base_period": fc["train_to"],
           "method": contract_method(fc["method"]),
           "interval_level": round(cfg.interval_q[1] - cfg.interval_q[0], 4),
           "history_months": int(fc["history_months"]),
           "points": [{"period": p["period"], "value": p["value"], "low": p["low"], "high": p["high"]}
                      for p in fc["points"]]}
    bt = contract_backtest(fc)
    if bt is not None:
        rec["backtest"] = bt
        rec["beats_naive"] = bt["mae"] < bt["mae_naive"]
    return rec
