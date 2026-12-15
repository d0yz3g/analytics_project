"""Проверка на наборах Ч4 (пропускается, если данных нет: WHEEL_CH4_DATA или data/sets).

Критерии части Ч17: на каждом наборе колесо строится, каждая оценка объяснена, повторный запуск даёт
тот же результат; ожидаемая ось проблемы — по правилу автора (experiments/wheel/ch4.py).
"""
import json

import pytest

from backend.wheel import build_full, build_preliminary, company_data, load_rules
from experiments.wheel.ch4 import (EVENT_AXES, EXPECTED_AXES, NORMAL_EVENT_MAX_DROP, SET_IDS, before_period,
                                   check_problem, data_root, event_periods, load_ground_truth, load_set,
                                   max_axis_drop, prev_month, problem_start)

from .helpers import TS, check_rules_r6_r7, schema_validator

ROOT = data_root()
pytestmark = pytest.mark.skipif(ROOT is None, reason="нет наборов Ч4 (WHEEL_CH4_DATA)")
VALIDATOR = schema_validator()


@pytest.fixture(scope="module")
def built():
    rules = load_rules()
    gt = load_ground_truth(ROOT)
    out = {}
    for sid in SET_IDS:
        s = load_set(ROOT, sid)
        cd = company_data(s["sales"], s["money"], s["company"], s["category_map"])
        snaps = {p: build_full(cd, s["profile"], p, rules, TS) for p in cd.complete}
        out[sid] = {"set": s, "cd": cd, "snaps": snaps}
    return gt, out


def test_all_sets_build_valid_explained_snapshots(built):
    _, out = built
    for sid, v in out.items():
        assert len(v["snaps"]) >= 30, sid
        for p, snap in v["snaps"].items():
            errs = check_rules_r6_r7(snap)
            if VALIDATOR is not None:
                errs += [e.message for e in VALIDATOR.iter_errors(snap)]
            assert not errs, (sid, p, errs[:3])
        pre = build_preliminary(v["set"]["profile"], created_at=TS)
        assert not check_rules_r6_r7(pre)
        if VALIDATOR is not None:
            assert not list(VALIDATOR.iter_errors(pre)), sid


@pytest.mark.parametrize("sid", SET_IDS)
def test_injected_problem_axis(built, sid):
    gt, out = built
    snaps = out[sid]["snaps"]
    for pr in [p for p in gt["problems"] if p["set_id"] == sid]:
        assert pr["problem_id"] in EXPECTED_AXES
        chk = check_problem(pr, snaps[pr["period"]], snaps[before_period(pr)])
        assert chk["passed"], chk
        assert chk["primary_hit"], chk      # основная ось тоже попадает (строже, чем требует правило)


def test_normal_events_do_not_drop_axes(built):
    gt, out = built
    checked = 0
    for ev in gt["normal_events"]:
        v = out[ev["set_id"]]
        months, _ = event_periods(ev, v["set"])
        if ev["period"] is None:
            st = problem_start(gt, ev["set_id"])
            months = [p for p in months if st is None or p < st]
        for p in months:
            if p in v["snaps"] and prev_month(p) in v["snaps"]:
                blk, drop = max_axis_drop(v["snaps"][p], v["snaps"][prev_month(p)], EVENT_AXES.get(ev["code"]))
                assert drop <= NORMAL_EVENT_MAX_DROP, (ev["set_id"], ev["code"], p, blk, drop)
                checked += 1
    assert checked >= 10


def test_rerun_identical(built):
    _, out = built
    rules = load_rules()
    for sid in SET_IDS:
        s = load_set(ROOT, sid)
        s2 = {**s, "sales": s["sales"].sample(frac=1, random_state=3), "money": s["money"].sample(frac=1, random_state=4)}
        cd = company_data(s2["sales"], s2["money"], s2["company"], s2["category_map"])
        for p in (cd.complete[12], cd.complete[-1]):
            again = build_full(cd, s["profile"], p, rules, TS)
            assert json.dumps(again, sort_keys=True) == json.dumps(out[sid]["snaps"][p], sort_keys=True), (sid, p)


def test_coverage_rules_on_sets(built):
    _, out = built
    last = {sid: {a["block"]: a for a in v["snaps"][v["cd"].complete[-1]]["axes"]} for sid, v in out.items()}
    # coffee: клиентов нет → клиентские оси только по анкете
    assert last["coffee"]["customer_segments"]["source"] == "profile"
    assert last["coffee"]["customer_relationships"]["source"] == "profile"
    # mebel: one_time → ось по числу клиентов за 12 месяцев
    codes = [d["code"] for d in last["mebel"]["customer_relationships"]["drivers"]]
    assert "d_customer_relationships_active_customers_12m_yoy" in codes
    assert "d_customer_relationships_repeat_customer_share" not in codes
    # mebel: анкета «несколько поставщиков», по данным у одного 74 % → расхождение
    assert last["mebel"]["key_partners"]["mismatch"] is not None
    # ключевая деятельность никогда не по анкете
    for sid in SET_IDS:
        assert last[sid]["key_activities"]["source"] in ("data", "none")
