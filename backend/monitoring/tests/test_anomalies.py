import numpy as np

from backend.monitoring import AnomalyConfig, Company, run_monitoring

from .helpers import check_anomaly, monthly_series, rows_from_monthly

CO = Company(currency="KZT", opening_balance=10_000.0, opening_balance_date="2024-01-01")


def run(rev, costs=None, rent=None, periods=None, **cfg):
    """В синтетике одна продажа в месяц: правило малого объёма здесь выключено (проверяется отдельно)."""
    periods = periods or monthly_series(n=len(rev))[0]
    s, m = rows_from_monthly(periods, rev, costs, rent)
    cfg.setdefault("low_volume_sales", None)
    return run_monitoring(s, m, CO, anomaly_config=AnomalyConfig(**cfg), with_forecast=False)


def found(res, key, period=None):
    return [a for a in res.anomalies if a["indicator_key"] == key and (period is None or a["period"] == period)]


def test_drop_is_detected_with_direction_and_band():
    periods, rev = monthly_series(n=30, season=0.25, noise=0.02, seed=3)
    rev[27] *= 0.70
    res = run(rev, periods=periods)
    a = found(res, "revenue", periods[27])
    assert len(a) == 1 and a[0]["direction"] == "down" and a[0]["severity"] in ("medium", "high")
    assert a[0]["actual"] < a[0]["expected_low"]
    for x in res.anomalies:
        check_anomaly(x)


def test_seasonal_peaks_are_not_anomalies():
    periods, rev = monthly_series(n=30, season=0.35, noise=0.02, seed=5)
    res = run(rev, periods=periods)
    # с 13-го месяца сезон уже виден: ни одного отклонения выручки
    assert [a for a in found(res, "revenue") if a["period"] >= periods[13]] == []


def test_seasonality_matters_ablation():
    """Без сезонного предсказателя внесённый спад в «высокий» месяц хуже заметен."""
    periods, rev = monthly_series(n=30, season=0.35, noise=0.02, seed=7)
    i = next(k for k in range(24, 30) if rev[k] > np.median(rev))
    rev[i] *= 0.82
    with_s = found(run(rev, periods=periods), "revenue", periods[i])
    without = found(run(rev, periods=periods, use_seasonal=False), "revenue", periods[i])
    assert with_s and with_s[0]["direction"] == "down"
    assert not without or ["low", "medium", "high"].index(without[0]["severity"]) <= \
        ["low", "medium", "high"].index(with_s[0]["severity"])


def test_step_in_fixed_cost_is_detected():
    periods, rev = monthly_series(n=30, season=0.1, noise=0.02, seed=9)
    rent = np.full(30, 300.0)
    rent[26:] *= 2.1
    res = run(rev, costs=rev * 0.4, rent=rent, periods=periods)
    a = found(res, "opex", periods[26])
    assert a and a[0]["direction"] == "up" and a[0]["severity"] == "high"


def test_small_noise_below_materiality_is_ignored():
    periods = monthly_series(n=30)[0]
    rev = np.full(30, 1000.0)
    rev[25] = 1030.0                      # +3%: z большой (ряд ровный), но ниже порога существенности 5%
    assert found(run(rev, periods=periods), "revenue") == []


def test_negative_cash_balance_rule():
    periods, rev = monthly_series(n=20, season=0.0, noise=0.01)
    costs = rev * 0.5
    costs[18] += 30_000                   # разовый крупный платёж уводит остаток в минус
    res = run(rev, costs=costs, periods=periods)
    a = found(res, "cash_balance", periods[18])
    assert a and a[0]["severity"] == "high" and a[0]["actual"] < 0 and a[0]["expected_low"] == 0.0


def test_short_history_no_crash_and_stricter():
    periods, rev = monthly_series(n=8, season=0.0, noise=0.02)
    rev[7] *= 0.88                        # -12%: в первый год порог существенности удвоен (10% -> 20% для medium)
    res = run(rev, periods=periods)
    assert all(a["severity"] == "low" for a in found(res, "revenue"))


def test_thresholds_are_configurable():
    periods, rev = monthly_series(n=30, season=0.2, noise=0.02, seed=11)
    rev[28] *= 0.9
    strict = found(run(rev, periods=periods, z_levels=(10.0, 11.0, 12.0)), "revenue", periods[28])
    assert strict == []


def test_expected_center_inside_band():
    periods, rev = monthly_series(n=30, season=0.25, noise=0.02, seed=3)
    rev[27] *= 0.70
    a = found(run(rev, periods=periods), "revenue", periods[27])[0]
    assert a["expected_low"] <= a["expected"] <= a["expected_high"]
    assert a["expected"] > a["actual"]


def _orders(periods, revenue, n_orders):
    """n_orders чеков в месяц, выручка месяца делится поровну; деньги — один приход."""
    sales, money = [], []
    for i, p in enumerate(periods):
        for k in range(n_orders):
            sales.append({"date": f"{p}-10", "product": "A", "quantity": 1, "amount": float(revenue[i]) / n_orders,
                          "order_id": f"{p}-{k}"})
        money.append({"date": f"{p}-28", "amount": float(revenue[i]), "direction": "in", "category": "Выручка",
                      "cost_class": "revenue"})
    return sales, money


def test_low_volume_caps_severity_at_low():
    periods, rev = monthly_series(n=30, season=0.1, noise=0.02, seed=3)
    rev[27] *= 0.5                                       # сильный спад: без ограничения high
    for n, capped in ((10, True), (40, False)):
        s, m = _orders(periods, rev, n)
        res = run_monitoring(s, m, CO, with_forecast=False)
        a = found(res, "revenue", periods[27])
        assert a and a[0]["direction"] == "down"
        assert res.low_volume["applies"] is capped
        assert (a[0]["severity"] == "low") is capped
        assert all(x["severity"] == "low" for x in res.anomalies) or not capped
        if capped:
            assert any("не выше low" in n for n in res.data_quality["notes"])
            d = next(x for x in res.anomaly_details if x["indicator_key"] == "revenue" and x["period"] == periods[27])
            assert d["severity_before_cap"] == "high"
    # правило можно выключить
    s, m = _orders(periods, rev, 10)
    res = run_monitoring(s, m, CO, anomaly_config=AnomalyConfig(low_volume_sales=None), with_forecast=False)
    assert found(res, "revenue", periods[27])[0]["severity"] == "high"


def test_low_volume_does_not_cap_negative_balance_rule():
    periods, rev = monthly_series(n=20, season=0.0, noise=0.01)
    costs = rev * 0.5
    costs[18] += 30_000
    s, m = rows_from_monthly(periods, rev, costs)     # одна продажа в месяц: малый объём
    res = run_monitoring(s, m, CO, with_forecast=False)
    assert res.low_volume["applies"]
    assert found(res, "cash_balance", periods[18])[0]["severity"] == "high"
