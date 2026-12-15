import numpy as np

from backend.monitoring import Company, ForecastConfig, forecast_series, run_monitoring, to_forecast_contract
import pytest

from backend.monitoring.forecast import CONTRACT_METHODS, METHODS, contract_method

from .helpers import monthly_series, rows_from_monthly


def test_seasonal_series_beats_naive():
    periods, y = monthly_series(n=30, season=0.3, noise=0.02, seed=2)
    fc = forecast_series("revenue", periods, y)
    assert fc["method"] != "naive" and fc["beats_naive"]
    assert fc["backtest"][fc["method"]]["rel_mae_naive"] < 0.8
    assert [p["period"] for p in fc["points"]] == ["2026-07", "2026-08", "2026-09"]
    for p in fc["points"]:
        assert p["low"] <= p["value"] <= p["high"]
    assert set(fc["backtest"]) >= {"naive", "seasonal_naive", "seasonal_adj", "holt_damped", "holt_winters"}


def test_random_walk_does_not_pretend():
    rng = np.random.default_rng(0)
    y = 1000 + np.cumsum(rng.normal(0, 20, 30))
    periods = monthly_series(n=30)[0]
    fc = forecast_series("revenue", periods, y)
    # на случайном блуждании выбранный метод не может быть заметно лучше наивного
    assert fc["backtest"][fc["method"]]["rel_mae_naive"] > 0.6


def test_short_series_and_negative_values():
    periods, y = monthly_series(n=11, season=0.0)
    fc = forecast_series("profit", periods, y - 1000)   # около нуля и отрицательные
    assert fc is not None and "holt_winters" not in fc["backtest"]
    assert forecast_series("revenue", periods[:5], y[:5]) is None
    assert forecast_series("cogs", periods, np.zeros(11)) is None


def test_service_forecasts_and_cash_balance():
    periods, rev = monthly_series(n=26, season=0.2, noise=0.02)
    s, m = rows_from_monthly(periods, rev, costs=rev * 0.5)
    co = Company(currency="KZT", opening_balance=500.0, opening_balance_date="2024-01-01")
    res = run_monitoring(s, m, co, forecast_config=ForecastConfig(horizon=2))
    keys = {f["key"] for f in res.forecasts}
    assert {"revenue", "net_cash_flow", "cash_balance"} <= keys
    cb = next(f for f in res.forecasts if f["key"] == "cash_balance")
    ncf = next(f for f in res.forecasts if f["key"] == "net_cash_flow")
    last = res.table["cash_balance"].iloc[-1]
    assert abs(cb["points"][0]["value"] - (last + ncf["points"][0]["value"])) < 1e-3
    assert len(cb["points"]) == 2
    assert cb["base_period"] == periods[-1] and cb["history_months"] == ncf["history_months"]
    # метод в контракте = внутреннее имя; для остатка — derived:<метод потока>, backtest потока (R10)
    assert cb["method"] == f"derived:{ncf['method']}"
    assert cb["backtest"] == {**ncf["backtest"], "method": cb["method"]}
    assert cb["beats_naive"] == ncf["beats_naive"]
    for f in res.forecasts:
        assert set(f) == {"key", "base_period", "method", "interval_level", "history_months", "points",
                          "backtest", "beats_naive"}
        assert f["interval_level"] == 0.8
        bt = f["backtest"]
        assert set(bt) == {"method", "mae", "mae_naive", "smape"} and 0 <= bt["smape"] <= 200
        assert f["beats_naive"] == (bt["mae"] < bt["mae_naive"])


def test_contract_method_is_internal_name():
    for m in ("naive", "seasonal_naive", "seasonal_adj", "holt_damped", "holt_winters"):
        assert contract_method(m) == m
    assert contract_method("derived:holt_winters") == "derived:holt_winters"
    assert {m.name for m in METHODS} == CONTRACT_METHODS
    with pytest.raises(ValueError):
        contract_method("ets")
    with pytest.raises(ValueError):
        contract_method("derived:ets")


def test_backtest_of_selected_method_and_naive_series():
    periods, y = monthly_series(n=30, season=0.3, noise=0.02, seed=2)
    fc = forecast_series("revenue", periods, y)
    rec = to_forecast_contract(fc)
    bt = fc["backtest"]
    assert rec["method"] == fc["method"] and rec["backtest"]["method"] == fc["method"]
    assert rec["backtest"]["mae"] == round(bt[fc["method"]]["mae"], 4)
    assert rec["backtest"]["mae_naive"] == round(bt["naive"]["mae"], 4)
    assert rec["beats_naive"] is True
    flat = np.full(20, 100.0)                       # ровный ряд: лучше наивной быть нельзя
    rec = to_forecast_contract(forecast_series("revenue", monthly_series(n=20)[0], flat))
    assert rec["method"] == "naive" and rec["beats_naive"] is False
    assert rec["backtest"]["mae"] == rec["backtest"]["mae_naive"] == 0.0


def test_forecast_without_interval_is_not_issued():
    periods, y = monthly_series(n=20)
    fc = forecast_series("revenue", periods, y)
    fc["points"][0]["low"] = None
    assert to_forecast_contract(fc) is None
