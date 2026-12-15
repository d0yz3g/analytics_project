"""Оценка осей, предварительное колесо, «недостаточно данных», расхождения, контракт."""
import copy

import pytest

from backend.wheel import BLOCKS, build_full, build_history, build_preliminary, company_data, load_rules
from backend.wheel.scoring import fmt_num, normalize

from .helpers import ANSWERS_FULL, TS, check_rules_r6_r7, company, profile, schema_validator, synth

VALIDATOR = schema_validator()


def _valid(snap):
    errs = check_rules_r6_r7(snap)
    if VALIDATOR is not None:
        errs += [e.message for e in VALIDATOR.iter_errors(snap)]
    assert not errs, errs


def _axis(snap, block):
    return next(a for a in snap["axes"] if a["block"] == block)


# ---------- нормализация и форматирование ----------

def test_normalize_linear_and_clipped():
    assert normalize(40, 40, 10) == 0
    assert normalize(10, 40, 10) == 10
    assert normalize(25, 40, 10) == 5
    assert normalize(100, 40, 10) == 0 and normalize(-5, 40, 10) == 10
    assert normalize(-10, -20, 0) == 5


def test_number_format_ru():
    assert fmt_num(12.345) == "12,3" and fmt_num(7.0) == "7" and fmt_num(-1.25) == "−1,3"


# ---------- предварительное колесо ----------

def test_preliminary_contract_and_profile_only():
    snap = build_preliminary(profile(), created_at=TS)
    _valid(snap)
    assert snap["kind"] == "preliminary" and snap["period"] is None
    assert {a["source"] for a in snap["axes"]} <= {"profile", "none"}
    assert _axis(snap, "key_activities")["source"] == "none"
    assert all(a["data_score"] is None and a["mismatch"] is None for a in snap["axes"])


def test_preliminary_profile_scores():
    snap = build_preliminary(profile(), created_at=TS)
    s = {a["block"]: a["score"] for a in snap["axes"]}
    assert s["customer_segments"] == 4          # b2b
    assert s["value_propositions"] == 3         # только цена
    assert s["channels"] == 5                   # 2 канала
    assert s["customer_relationships"] == 6     # repeat
    assert s["revenue_streams"] == 7            # 2 источника + подписка
    assert s["key_resources"] == 4              # один ключевой ресурс — признак зависимости
    assert s["key_partners"] == 6               # several
    assert s["cost_structure"] == 4             # зарплата и аренда среди крупнейших


def test_q06_null_gives_none():
    ans = dict(ANSWERS_FULL, q06_key_resources=None)
    a = _axis(build_preliminary(profile(ans), created_at=TS), "key_resources")
    assert a["source"] == "none" and a["score"] is None and a["drivers"] == []


def test_q06_without_dependency_gives_none_and_capital_gives_profile():
    a = _axis(build_preliminary(profile(dict(ANSWERS_FULL, q06_key_resources=["staff", "equipment"])),
                                created_at=TS), "key_resources")
    assert a["source"] == "none"
    a = _axis(build_preliminary(profile(dict(ANSWERS_FULL, q06_key_resources=["stock", "capital"])),
                                created_at=TS), "key_resources")
    assert a["source"] == "profile" and a["score"] == 5


def test_unanswered_and_unsure_give_none():
    snap = build_preliminary(profile({"q01_customer_type": None}), created_at=TS)
    _valid(snap)
    assert all(a["source"] == "none" for a in snap["axes"])


# ---------- полное колесо на синтетике ----------

@pytest.fixture(scope="module")
def synth_cd():
    s, m = synth(months=30)
    return company_data(s, m, company())


def test_full_snapshot_contract_and_data_priority(synth_cd):
    snap = build_full(synth_cd, profile(), "2026-06", created_at=TS)
    _valid(snap)
    assert snap["kind"] == "full" and snap["period"] == "2026-06"
    for a in snap["axes"]:
        if a["source"] in ("data", "both"):
            assert a["score"] == a["data_score"]          # данные главнее анкеты, без смешивания
        if a["source"] == "both":
            assert a["profile_score"] is not None
    assert _axis(snap, "key_activities")["source"] in ("data", "none")


def test_every_score_is_explained(synth_cd):
    for snap in [build_full(synth_cd, profile(), p, created_at=TS) for p in synth_cd.complete]:
        for a in snap["axes"]:
            if a["score"] is not None:
                assert a["drivers"], (snap["period"], a["block"])
                assert all(d["code"].startswith(f"d_{a['block']}_") for d in a["drivers"])


def test_short_history_skips_yoy_metrics():
    s, m = synth(months=8)
    cd = company_data(s, m, company())
    snap, met = build_full(cd, profile(), cd.complete[-1], created_at=TS, with_metrics=True)
    _valid(snap)
    for k in ("revenue_yoy", "avg_check_yoy", "cogs_share_yoy", "cost_to_revenue_yoy", "channel_shock"):
        assert met[k] is None, k
    # ключевая деятельность держится только на динамике → недостаточно данных
    assert _axis(snap, "key_activities")["source"] == "none"


def test_no_customers_no_channels():
    s, m = synth(months=20, customers=False, channels=False)
    cd = company_data(s, m, company())
    snap = build_full(cd, profile(), cd.complete[-1], created_at=TS)
    _valid(snap)
    for b in ("customer_segments", "customer_relationships", "channels"):
        assert _axis(snap, b)["data_score"] is None, b
        assert _axis(snap, b)["source"] == "profile", b    # остаётся признак анкеты


def test_no_profile_answers_and_no_customers_gives_none():
    s, m = synth(months=20, customers=False)
    cd = company_data(s, m, company())
    snap = build_full(cd, profile({}), cd.complete[-1], created_at=TS)
    _valid(snap)
    a = _axis(snap, "customer_segments")
    assert a["source"] == "none" and a["score"] is None


def test_one_time_uses_active_customers_only_with_24_months():
    ans = dict(ANSWERS_FULL, q04_relationship="one_time")
    s, m = synth(months=20)
    cd = company_data(s, m, company())
    a = _axis(build_full(cd, profile(ans), cd.complete[-1], created_at=TS), "customer_relationships")
    assert a["data_score"] is None and a["source"] == "profile"
    s, m = synth(months=30)
    cd = company_data(s, m, company())
    a = _axis(build_full(cd, profile(ans), cd.complete[-1], created_at=TS), "customer_relationships")
    assert a["source"] == "both"
    codes = [d["code"] for d in a["drivers"]]
    assert "d_customer_relationships_active_customers_12m_yoy" in codes
    assert "d_customer_relationships_repeat_customer_share" not in codes


def test_mismatch_supplier_and_only_when_both():
    s, m = synth(months=20, supplier_one_share=0.9)
    cd = company_data(s, m, company())
    snap = build_full(cd, profile(dict(ANSWERS_FULL, q08_supplier_dependency="several")), cd.complete[-1],
                      created_at=TS)
    _valid(snap)
    a = _axis(snap, "key_partners")
    assert a["source"] == "both" and a["mismatch"] is not None
    assert "90" in a["mismatch"]["data_says"]
    # тот же ответ при равных поставщиках — расхождения нет
    s, m = synth(months=20, supplier_one_share=0.5)
    cd = company_data(s, m, company())
    a = _axis(build_full(cd, profile(dict(ANSWERS_FULL, q08_supplier_dependency="several")), cd.complete[-1],
                         created_at=TS), "key_partners")
    assert a["mismatch"] is None
    for snap in [build_preliminary(profile(), created_at=TS)]:
        assert all(x["mismatch"] is None for x in snap["axes"])


def test_mismatch_b2c_with_big_customer():
    s, m = synth(months=20)
    s.loc[s.index % 2 == 0, "customer"] = "К-КРУПНЫЙ"        # один клиент ≈ половина выручки
    cd = company_data(s, m, company())
    a = _axis(build_full(cd, profile(dict(ANSWERS_FULL, q01_customer_type="b2c")), cd.complete[-1],
                         created_at=TS), "customer_segments")
    assert a["mismatch"] is not None and a["source"] == "both"


# ---------- воспроизводимость ----------

def test_reproducible_and_order_independent():
    s, m = synth(months=26)
    h1 = build_history(s, m, company(), profile(), created_at=TS)
    h2 = build_history(s.sample(frac=1, random_state=1), m.sample(frac=1, random_state=2), company(), profile(),
                       created_at=TS)
    assert h1 == h2
    assert len({x["snapshot_id"] for x in h1}) == len(h1)


def test_snapshot_id_depends_on_profile_version(synth_cd):
    a = build_full(synth_cd, profile(version=1), "2026-06", created_at=TS)
    b = build_full(synth_cd, profile(version=2), "2026-06", created_at=TS)
    assert a["snapshot_id"] != b["snapshot_id"] and a["axes"] == b["axes"]


def test_full_rejects_unknown_period(synth_cd):
    with pytest.raises(ValueError):
        build_full(synth_cd, profile(), "2030-01", created_at=TS)


def test_axes_order_matches_contract(synth_cd):
    snap = build_full(synth_cd, profile(), "2026-06", created_at=TS)
    assert [a["block"] for a in snap["axes"]] == list(BLOCKS)


# ---------- v1.2.3: metric, value, none_reason_ru ----------

def test_preliminary_none_reasons():
    snap = build_preliminary(profile(dict(ANSWERS_FULL, q06_key_resources=None)), created_at=TS)
    ka = _axis(snap, "key_activities")
    assert "данные ещё не загружены" in ka["none_reason_ru"] and "эта ось не оценивается" in ka["none_reason_ru"]
    kr = _axis(snap, "key_resources")
    assert "Затрудняюсь ответить" in kr["none_reason_ru"]
    snap = build_preliminary(profile({}), created_at=TS)
    assert "нет ответа на вопрос анкеты" in _axis(snap, "channels")["none_reason_ru"]
    for a in snap["axes"]:
        assert a["none_reason_ru"] and len(a["none_reason_ru"]) <= 500


def test_none_reason_short_history_and_no_customer():
    s, m = synth(months=8, customers=False)
    cd = company_data(s, m, company())
    snap = build_full(cd, profile({}), cd.complete[-1], created_at=TS)
    _valid(snap)
    assert "13 месяцев истории, есть 8" in _axis(snap, "key_activities")["none_reason_ru"]
    assert "поле «клиент» заполнено у 0 %" in _axis(snap, "customer_segments")["none_reason_ru"]


def test_none_reason_no_supplier_payments():
    s, m = synth(months=20)
    m = m[m["cost_class"] != "cogs"]
    cd = company_data(s, m, company())
    a = _axis(build_full(cd, profile({}), cd.complete[-1], created_at=TS), "key_partners")
    assert a["source"] == "none" and "нет платежей за товар и сырьё" in a["none_reason_ru"]


def test_drivers_carry_metric_and_shown_value(synth_cd):
    snap = build_full(synth_cd, profile(), "2026-06", created_at=TS)
    _valid(snap)          # в том числе R22: value совпадает с числом в text_ru
    for a in snap["axes"]:
        for d in a["drivers"]:
            if d["code"].endswith("_profile"):
                assert d["metric"] is None and d["value"] is None
            else:
                assert d["code"] == f"d_{a['block']}_{d['metric']}"
                assert d["value"] == round(d["value"], 1)
        assert (a["none_reason_ru"] is None) == (a["source"] != "none")
