import json
import re

from backend.diagnosis import (ANOMALY_MAP, DiagnosisError, diagnose, diagnose_from_anomaly, library,
                               problem_type_for_anomaly, schema_errors)
from backend.diagnosis.tests.helpers import PROFILE_B2B, data

P = "2026-03"


def test_library_codes_match_contract_pattern():
    pat = re.compile(r"^h_(sales_drop|profit_drop|cash_gap|cost_growth)_[a-z0-9_]{1,60}$")
    for code, h in library().items():
        assert pat.match(code), code
        assert code.startswith(f"h_{h['problem_type']}_")


def test_all_profile_boost_codes_are_used():
    from backend.profile import default_rules
    codes = set()

    def walk(o):
        if isinstance(o, dict):
            if o.get("type") == "boost_hypothesis":
                for pt in o["problem_types"]:
                    codes.add((pt, o["hypothesis_code"]))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(default_rules())
    mapped = {(h["problem_type"], c) for h in library().values() for c in h["profile_codes"]}
    assert codes <= mapped, sorted(codes - mapped)


def test_profile_adds_dimensions():
    dd = data(shock={"period": P, "kind": "channel"})
    a = diagnose(dd, "sales_drop", P, "prev_period")
    b = diagnose(dd, "sales_drop", P, "prev_period", PROFILE_B2B, 2)
    assert "customer" not in a.assessment["dimensions_used"]
    assert "customer" in b.assessment["dimensions_used"]
    assert a.diagnosis["profile_version"] is None and b.diagnosis["profile_version"] == 2
    c = diagnose(dd, "sales_drop", P, "prev_period", PROFILE_B2B, 2, use_profile=False)
    assert c.assessment["dimensions_used"] == a.assessment["dimensions_used"]


def test_profile_boost_raises_confidence():
    dd = data(shock={"period": P, "kind": "unit_cost"})
    no = {h["code"]: h["confidence"] for h in diagnose(dd, "profit_drop", P, "prev_period").diagnosis["hypotheses"]}
    yes = {h["code"]: h for h in diagnose(dd, "profit_drop", P, "prev_period", PROFILE_B2B, 1).diagnosis["hypotheses"]}
    order = ["low", "medium", "high"]
    code = "h_profit_drop_purchase_price_growth"
    assert order.index(yes[code]["confidence"]) >= order.index(no[code])
    assert any("Анкета" in e for e in yes[code]["evidence"])


def test_hypotheses_have_evidence_and_no_profile_only():
    dd = data()
    d = diagnose(dd, "sales_drop", P, "prev_period", PROFILE_B2B, 1).diagnosis
    for h in d["hypotheses"]:
        assert any("Анкета" not in e for e in h["evidence"])


def test_errors():
    dd = data()
    try:
        diagnose(dd, "sales_drop", "2030-01", "prev_period")
        raise AssertionError
    except DiagnosisError as e:
        assert e.code == "not_enough_data"
    try:
        diagnose(dd, "unknown", P, "prev_period")
        raise AssertionError
    except DiagnosisError as e:
        assert e.code == "validation_error"


def test_from_anomaly():
    dd = data(shock={"period": P, "kind": "channel"})
    an = {"indicator_key": "revenue", "period": P, "direction": "down", "severity": "high",
          "expected_low": 1, "expected_high": 2, "actual": 0, "anomaly_id": "22222222-2222-4222-8222-222222222222"}
    r = diagnose_from_anomaly(dd, an, profile_answers=PROFILE_B2B, profile_version=1)
    assert r.diagnosis["trigger"] == "auto" and r.diagnosis["anomaly_id"] == an["anomaly_id"]
    assert not schema_errors(r.diagnosis)
    assert diagnose_from_anomaly(dd, {**an, "direction": "up"}) is None
    assert problem_type_for_anomaly({"indicator_key": "opex", "direction": "up"}) == "cost_growth"
    assert set(ANOMALY_MAP.values()) == {"sales_drop", "profit_drop", "cash_gap", "cost_growth"}


def test_result_is_json_serializable():
    dd = data(shock={"period": P, "kind": "mix"})
    for pt in ("sales_drop", "profit_drop", "cash_gap", "cost_growth"):
        r = diagnose(dd, pt, P, "prev_period", PROFILE_B2B, 1)
        json.dumps({**r.to_dict(), "facts": r.facts}, ensure_ascii=False)
