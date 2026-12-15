"""Проверка на наборах Ч4 (data/sets). Пропускается, если данных нет рядом с репозиторием."""
import os
from pathlib import Path

import pytest

DATA = Path(os.environ.get("DIAGNOSIS_CH4_DATA", Path(__file__).resolve().parents[3] / "data"))
pytestmark = pytest.mark.skipif(not (DATA / "sets" / "ground_truth.json").exists(), reason="нет данных Ч4")


def _gt():
    from experiments.diagnosis.ch4_sets import load_ground_truth
    return load_ground_truth(str(DATA))


def test_every_injected_problem_found_on_primary_baseline():
    from backend.diagnosis import DiagnosisConfig
    from experiments.diagnosis.run_quality import eval_positive
    gt = _gt()
    for pr in gt["problems"]:
        ch = next(c for c in pr["checks"] if c["baseline_kind"] == pr["primary_baseline"]["baseline_kind"])
        r = eval_positive(str(DATA), pr, ch, "full", DiagnosisConfig())
        assert r["headline_matches_gt"], r
        assert not r["schema_errors"] and not r["rule_errors"], r
        assert r["found"], r
        assert r["hypothesis_rank"] == 1, r


def test_false_alarm_rate_on_clean_months():
    from backend.diagnosis import DiagnosisConfig
    from experiments.diagnosis.run_quality import eval_negatives
    neg = eval_negatives(str(DATA), _gt(), "full", DiagnosisConfig())
    assert neg["schema_failures"] == 0 and neg["rule_failures"] == 0
    assert neg["false_alarm_rate"] <= 0.03, neg["false_alarm_list"]
