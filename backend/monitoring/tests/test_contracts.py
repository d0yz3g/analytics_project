"""Каждый Indicator, Anomaly и Forecast из run_monitoring проходит JSON Schema из contracts/ (Ч3 v1.2.4).
Путь к контрактам: MONITORING_CONTRACTS, по умолчанию <корень>/contracts."""
import json
import os
from pathlib import Path

import numpy as np
import pytest

from backend.monitoring import Company, run_monitoring

from .helpers import monthly_series, rows_from_monthly

jsonschema = pytest.importorskip("jsonschema")
referencing = pytest.importorskip("referencing")
from referencing.jsonschema import DRAFT202012  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = Path(os.environ.get("MONITORING_CONTRACTS", ROOT / "contracts"))
DATA = Path(os.environ.get("MONITORING_CH4_DATA", ROOT / "data"))
pytestmark = pytest.mark.skipif(not (CONTRACTS / "forecast.schema.json").exists(),
                                reason="нет contracts/*.schema.json (MONITORING_CONTRACTS)")


def _validators():
    reg = referencing.Registry()
    schemas = {}
    for p in sorted(CONTRACTS.glob("*.schema.json")):
        s = json.loads(p.read_text(encoding="utf-8"))
        schemas[p.name[:-len(".schema.json")]] = s
        reg = reg.with_resource(s["$id"], referencing.Resource.from_contents(s, default_specification=DRAFT202012))
    return {n: jsonschema.Draft202012Validator(schemas[n], registry=reg,
                                               format_checker=jsonschema.FormatChecker())
            for n in ("indicator", "anomaly", "forecast")}


V = _validators() if (CONTRACTS / "forecast.schema.json").exists() else {}


def _check_all(res):
    assert res.indicators and res.forecasts
    for name, recs in (("indicator", res.indicators), ("anomaly", res.anomalies), ("forecast", res.forecasts)):
        for r in recs:
            errs = [e.message for e in V[name].iter_errors(r)]
            assert not errs, (name, r, errs[:3])
    for f in res.forecasts:
        _r10(f)
    assert all("expected" in a for a in res.anomalies if a["indicator_key"] != "cash_balance")


def test_methods_are_in_enums():
    """Внутренние имена методов = enums.json → forecast_methods (без таблицы перевода)."""
    from backend.monitoring.forecast import CONTRACT_METHODS
    enums = json.loads((CONTRACTS / "registries" / "enums.json").read_text(encoding="utf-8"))
    assert CONTRACT_METHODS == set(enums["forecast_methods"])


def _r10(f):
    assert f["backtest"]["method"] == f["method"]
    assert f["beats_naive"] == (f["backtest"]["mae"] < f["backtest"]["mae_naive"])
    for p in f["points"]:
        assert p["low"] <= p["value"] <= p["high"]


def test_synthetic_output_matches_schemas():
    periods, rev = monthly_series(n=30, season=0.2, noise=0.02)
    rev[-2] *= 0.5                                       # одно сильное отклонение
    s, m = rows_from_monthly(periods, rev, costs=rev * 0.5, rent=np.full(30, 100.0))
    co = Company(currency="KZT", opening_balance=500.0, opening_balance_date="2024-01-01")
    res = run_monitoring(s, m, co)
    assert res.anomalies
    _check_all(res)


@pytest.mark.skipif(not (DATA / "sets" / "agency" / "canonical" / "sales.csv").exists(), reason="нет данных Ч4")
def test_ch4_agency_output_matches_schemas():
    from experiments.monitoring.ch4_loader import load_set
    d = load_set(DATA, "agency")
    res = run_monitoring(d["sales"], d["money"], d["company"])
    assert any(a["indicator_key"] == "cash_balance" for a in res.anomalies)
    cb = next(f for f in res.forecasts if f["key"] == "cash_balance")
    assert cb["method"].startswith("derived:") and cb["backtest"]["method"] == cb["method"]
    _check_all(res)


@pytest.mark.skipif(not (DATA / "sets" / "agency" / "canonical" / "sales.csv").exists(), reason="нет данных Ч4")
@pytest.mark.parametrize("sid", ["coffee", "stroymat", "mebel", "cosmetics"])
def test_ch4_other_sets_match_schemas(sid):
    from experiments.monitoring.ch4_loader import load_set
    d = load_set(DATA, sid)
    _check_all(run_monitoring(d["sales"], d["money"], d["company"]))
