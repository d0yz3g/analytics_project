"""Настоящие наборы Ч4 (data/sets/): сверка показателей с эталоном и сквозной прогон качества.
Путь к данным: MONITORING_CH4_DATA, по умолчанию <корень>/data. Без данных тесты пропускаются."""
import json
import math
import os
from pathlib import Path

import pytest

from backend.monitoring import run_monitoring
from experiments.monitoring import ch4_loader, run_quality

DATA = Path(os.environ.get("MONITORING_CH4_DATA", Path(__file__).resolve().parents[3] / "data"))
pytestmark = pytest.mark.skipif(not (ch4_loader.sets_dir(DATA) / "ground_truth.json").exists(),
                                reason="нет данных Ч4 (data/sets)")


@pytest.fixture(scope="module")
def results():
    out = {}
    for sid in ch4_loader.available_sets(DATA):
        d = ch4_loader.load_set(DATA, sid)
        out[sid] = (d, run_monitoring(d["sales"], d["money"], d["company"], with_forecast=False))
    return out


def test_all_five_sets_present(results):
    assert set(results) == set(ch4_loader.SET_IDS)


@pytest.mark.parametrize("sid", ch4_loader.SET_IDS)
def test_indicators_match_reference(results, sid):
    """Все 29 ключей: значения в допуске 0,01; пустая ячейка эталона = показатель не выдан."""
    d, res = results[sid]
    cmp = run_quality.compare_reference(run_quality.issued_table(res.indicators, res.periods),
                                        d["reference"], d["money"])
    assert cmp["registry_keys_missing_in_reference"] == []
    assert cmp["registry_keys_compared"] == 29
    assert not cmp["not_compared"]
    assert cmp["all_pass"], {k: v for k, v in cmp["keys"].items() if not v["pass"]}


def test_cogs_source_per_set(results):
    src = {sid: res.data_quality["cogs_source"] for sid, (_, res) in results.items()}
    assert src == {"coffee": "unit_cost", "stroymat": "unit_cost", "agency": "money",
                   "mebel": "unit_cost", "cosmetics": "unit_cost"}


def test_sales_count_source_per_set(results):
    src = {sid: res.data_quality["sales_count_source"] for sid, (_, res) in results.items()}
    assert src == {"coffee": "rows", "stroymat": "order_id", "agency": "order_id",
                   "mebel": "order_id", "cosmetics": "order_id"}


def test_low_volume_only_agency(results):
    lv = {sid: res.low_volume["applies"] for sid, (_, res) in results.items()}
    assert lv == {"coffee": False, "stroymat": False, "agency": True, "mebel": False, "cosmetics": False}
    agency = results["agency"][1]
    assert all(a["severity"] == "low" for a in agency.anomalies if a["indicator_key"] != "cash_balance")


def test_stroymat_control_point(results):
    t = results["stroymat"][1].table.loc["2026-06"]
    assert math.isclose(t["cogs"], 121_877_588.10, abs_tol=0.01)
    assert math.isclose(t["tax"], 1_343_745.30, abs_tol=0.01)
    rec = next(r for r in results["stroymat"][1].indicators if r["key"] == "tax" and r["period"] == "2026-06")
    assert math.isclose(rec["value"], 1_343_745.30, abs_tol=0.01)
    assert math.isclose(t["profit"], 16_506_406.21, abs_tol=0.01)
    assert math.isclose(t["gross_margin_pct"], 19.7809, abs_tol=1e-4)
    assert math.isclose(t["cost_to_revenue_pct"], 89.1356, abs_tol=1e-4)


def test_quality_runner_end_to_end(tmp_path):
    rep = run_quality.run(DATA, tmp_path, only=["agency", "mebel"])
    assert set(rep["sets"]) == {"agency", "mebel"}
    ag = rep["sets"]["agency"]["anomalies"]["problems"][0]
    assert ag["problem_id"] == "agency_cash_gap_client_nonpayment" and ag["found_exact"]
    for sid in ("agency", "mebel"):
        assert (tmp_path / sid / "forecasts.json").exists()
        assert rep["sets"][sid]["forecast"]["clean"]
    assert (tmp_path / "quality_summary.md").exists()
    json.loads((tmp_path / "quality.json").read_text(encoding="utf-8"))
