"""Тесты Ч18 (backend/triz). Запуск из корня репозитория: python -m pytest backend/triz/tests -q
Пути: TRIZ_CONTRACTS (по умолчанию contracts/), WHEEL_RESULTS (по умолчанию experiments/wheel/results/);
без них соответствующие тесты пропускаются."""
import copy
import glob
import json
import os
import re

import pytest

from backend.triz import PRINCIPLES_RU, build_hypotheses, find_contradictions, llm_request, load_library
from backend.triz.library import BLOCKS, BUNDLED, validate
from backend.triz.service import condition_values
from backend.triz.texts import fmt

CONTRACTS = os.environ.get("TRIZ_CONTRACTS", "contracts")
RESULTS = os.environ.get("WHEEL_RESULTS", os.path.join("experiments", "wheel", "results"))
HAS_CONTRACTS = os.path.exists(os.path.join(CONTRACTS, "triz_hypothesis.schema.json"))
need_contracts = pytest.mark.skipif(not HAS_CONTRACTS, reason="нет contracts/ (TRIZ_CONTRACTS)")
LIB = load_library()


def _validator(name):
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012
    reg = Registry()
    for p in glob.glob(os.path.join(CONTRACTS, "*.schema.json")):
        s = json.load(open(p, encoding="utf-8"))
        reg = reg.with_resource(s["$id"], Resource.from_contents(s, default_specification=DRAFT202012))
    schema = json.load(open(os.path.join(CONTRACTS, name + ".schema.json"), encoding="utf-8"))
    return Draft202012Validator(schema, registry=reg, format_checker=FormatChecker())


def _companies():
    out = {}
    for d in sorted(glob.glob(os.path.join(RESULTS, "*", ""))):
        name = os.path.basename(os.path.dirname(d))
        snaps = []
        if os.path.exists(d + "snapshots.json"):
            snaps += json.load(open(d + "snapshots.json", encoding="utf-8"))
        if os.path.exists(d + "preliminary.json"):
            snaps.append(json.load(open(d + "preliminary.json", encoding="utf-8")))
        if snaps:
            out[name] = snaps
    return out


COMPANIES = _companies()
ALL = [(c, s) for c, ss in COMPANIES.items() for s in ss]


def hyps(company, s):
    return build_hypotheses(s, history=COMPANIES[company])
need_data = pytest.mark.skipif(not ALL, reason="нет снимков Ч17 (WHEEL_RESULTS)")


def r8(h):
    """R8: оси различны, pair_code есть в библиотеке, номера приёмов не повторяются."""
    nums = [p["number"] for p in h["principles"]]
    return h["axes"][0] != h["axes"][1] and h["pair_code"] in LIB.codes() and len(nums) == len(set(nums))


def snap(scores, kind="full", sources=None, drivers=None):
    """Синтетический снимок: scores {block: score|None}."""
    sources = sources or {}
    axes = []
    for b in BLOCKS:
        sc = scores.get(b, 6.0)
        src = sources.get(b, "none" if sc is None else ("profile" if kind == "preliminary" else "both"))
        if b == "key_activities" and src in ("both", "profile"):
            src = "data" if kind == "full" else "none"
            if kind == "preliminary":
                sc = None
        axes.append({
            "block": b, "score": sc, "source": src,
            "data_score": sc if src in ("data", "both") else None,
            "profile_score": sc if src in ("profile", "both") else None,
            "drivers": (drivers or {}).get(b, []), "mismatch": None,
            "none_reason_ru": "По данным: нет данных. По анкете: нет ответа." if src == "none" else None,
        })
    return {"snapshot_id": "e74a7a63-927d-509d-8f29-6a03117821e9", "company_id": "a91d20b7-ee20-5dd7-b2f9-272fedb47bbc",
            "period": None if kind == "preliminary" else "2026-10", "kind": kind, "profile_version": 1,
            "axes": axes, "created_at": "2026-12-04T00:00:00Z"}


# ---------- библиотека и справочник ----------

def test_principles_40():
    assert sorted(PRINCIPLES_RU) == list(range(1, 41)) and all(PRINCIPLES_RU.values())


def test_library_valid():
    doc = json.load(open(LIB.path, encoding="utf-8"))
    assert validate(doc) == []
    assert 8 <= len(LIB.pairs) <= 10  # FR-23: 8–10 типовых пар


def test_library_rejects_bad_items():
    doc = json.load(open(BUNDLED, encoding="utf-8"))
    bad = copy.deepcopy(doc)
    bad["items"][0]["principles"] = [2, 2]
    bad["items"][1]["axes"] = ["channels", "channels"]
    bad["items"][2]["idea_ru"] += " за 3 месяца"
    bad["items"][3]["principles"] = [41]
    bad["items"][4]["condition"] = {"axis": "channels", "metric": "x1", "compare": "prev", "min_increase": "3",
                                    "text_ru": "выросла на 5 {delta}"}
    errs = " ".join(validate(bad))
    assert all(k in errs for k in ("condition.axis", "condition.compare", "condition.min_increase", "condition.text_ru"))
    assert "повторяются" in errs and "разными осями" in errs and "число вне подстановок" in errs and "1..40" in errs


@need_contracts
def test_contracts_copy_matches_bundled():
    p = os.path.join(CONTRACTS, "registries", "triz_pairs.json")
    if not os.path.exists(p):
        pytest.skip("triz_pairs.json ещё не принят в contracts/registries (запрос к Ч3)")
    assert json.load(open(p, encoding="utf-8")) == json.load(open(BUNDLED, encoding="utf-8"))


@need_contracts
def test_contract_example_pair_in_library():
    ex = json.load(open(os.path.join(CONTRACTS, "examples", "triz_hypothesis.example.json"), encoding="utf-8"))
    assert r8(ex)
    pair = next(p for p in LIB.pairs if p.code == ex["pair_code"])
    assert ex["axes"] == [pair.strong_axis, pair.weak_axis]


# ---------- снимки Ч17: схема, R8, правила отбора ----------

@need_data
@need_contracts
def test_schema_and_r8_on_all_snapshots():
    v_h, v_w = _validator("triz_hypothesis"), _validator("wheel_snapshot")
    total = 0
    for company, s in ALL:
        assert not list(v_w.iter_errors(s)), (company, s["period"])
        for h in hyps(company, s):
            errs = [e.message for e in v_h.iter_errors(h)]
            assert not errs, (company, s["period"], h["pair_code"], errs)
            assert r8(h), (company, s["period"], h["pair_code"])
            total += 1
    assert total > 0


@need_data
def test_rules_on_all_snapshots():
    for company, s in ALL:
        axes = {a["block"]: a for a in s["axes"]}
        hs = hyps(company, s)
        assert len(hs) <= LIB.max_per_snapshot
        assert len({h["axes"][1] for h in hs}) == len(hs), "одна гипотеза на слабую ось"
        gaps = [axes[h["axes"][0]]["score"] - axes[h["axes"][1]]["score"] for h in hs]
        assert gaps == sorted(gaps, reverse=True), (company, s["period"])
        for h in hs:
            for b in h["axes"]:
                assert axes[b]["source"] != "none" and axes[b]["score"] is not None
            assert h["llm_used_fallback"] is True and h["llm_numbers_verified"] is True
            assert h["snapshot_id"] == s["snapshot_id"]
            if s["kind"] == "preliminary":
                assert h["confidence"] == "low"


@need_data
def test_deterministic():
    for company, s in ALL:
        a = json.dumps(hyps(company, s), ensure_ascii=False, sort_keys=True)
        b = json.dumps(build_hypotheses(copy.deepcopy(s), history=copy.deepcopy(COMPANIES[company])),
                       ensure_ascii=False, sort_keys=True)
        r = copy.deepcopy(s)
        r["axes"] = list(reversed(r["axes"]))  # порядок осей и снимков во входе не влияет
        c = json.dumps(build_hypotheses(r, history=list(reversed(COMPANIES[company]))), ensure_ascii=False, sort_keys=True)
        assert a == b == c, (company, s["period"])


def _numbers(text):
    return set(re.findall(r"−?\d+(?:,\d+)?", text))


@need_data
def test_numbers_only_from_snapshot():
    for company, s in ALL:
        axes = {a["block"]: a for a in s["axes"]}
        for h in hyps(company, s):
            allowed = {"10"} | {fmt(axes[b]["score"]) for b in h["axes"]}
            for d in axes[h["axes"][1]]["drivers"]:
                allowed |= _numbers(d["text_ru"])
            pair = next(p for p in LIB.pairs if p.code == h["pair_code"])
            cond = condition_values(pair, s, COMPANIES[company])
            if cond:
                allowed |= {fmt(cond["value"]), fmt(cond["base_value"])}
            for f in ("contradiction_ru", "idea_ru", "check_ru"):
                assert _numbers(h[f]) <= allowed, (company, s["period"], f, _numbers(h[f]) - allowed)


@need_data
@need_contracts
def test_llm_facts_match_contract():
    v = _validator("llm_text_request")
    card = "Клиенты: частные лица. Выбирают за качество."
    n = 0
    for company, s in ALL:
        for h in hyps(company, s):
            req = llm_request(h, s, card, history=COMPANIES[company])
            assert not [e.message for e in v.iter_errors(req)], (company, s["period"])
            assert req["facts"]["principles"] == [p["number"] for p in h["principles"]]
            req0 = llm_request(h, s, None, history=COMPANIES[company])  # карточки нет
            assert req0["profile_card"] == "" and not list(v.iter_errors(req0))
            n += 1
    assert n > 0


# ---------- синтетические случаи ----------

@need_contracts
def test_no_contradictions_gives_empty_list():
    s = snap({})  # все оси 6,0
    assert not list(_validator("wheel_snapshot").iter_errors(s))
    assert build_hypotheses(s) == [] and find_contradictions(s) == []


def test_axis_without_score_gives_no_hypothesis():
    base = snap({"value_propositions": 9.0, "cost_structure": 2.0})
    assert [h["pair_code"] for h in build_hypotheses(base)] == ["p_value_vs_cost"]
    for blk in ("value_propositions", "cost_structure"):
        s = snap({"value_propositions": 9.0, "cost_structure": 2.0, blk: None})
        assert build_hypotheses(s) == []


def test_confidence_rules():
    full = build_hypotheses(snap({"value_propositions": 9.0, "cost_structure": 2.0}))[0]
    assert full["confidence"] == "medium"
    small_gap = build_hypotheses(snap({"value_propositions": 7.0, "cost_structure": 3.5}))[0]
    assert small_gap["confidence"] == "low"  # разрыв 3,5 < 4
    prof = build_hypotheses(snap({"value_propositions": 9.0, "cost_structure": 2.0},
                                 sources={"cost_structure": "profile"}))[0]
    assert prof["confidence"] == "low"  # слабая ось только по анкете
    pre = build_hypotheses(snap({"value_propositions": 8.0, "cost_structure": 3.0}, kind="preliminary"))
    assert pre and all(h["confidence"] == "low" for h in pre)


def test_limit_and_one_per_weak_axis():
    s = snap({"value_propositions": 9.5, "channels": 9.0, "customer_relationships": 9.0, "revenue_streams": 9.0,
              "cost_structure": 1.0, "key_partners": 2.0, "customer_segments": 2.5, "key_resources": 3.0})
    hs = build_hypotheses(s)
    assert len(hs) == 3
    assert [h["axes"][1] for h in hs] == ["cost_structure", "key_partners", "customer_segments"]
    assert len(build_hypotheses(s, max_n=10)) == 4


def test_weak_driver_in_text():
    drv = {"key_partners": [{"code": "d_key_partners_supplier_dependency",
                             "text_ru": "Крупнейшему поставщику ушло 63,4 % выручки (за 3 месяца)",
                             "effect": "down", "metric": "supplier_dependency", "value": 63.4}]}
    h = build_hypotheses(snap({"value_propositions": 9.5, "key_partners": 2.5}, drivers=drv))[0]
    assert h["pair_code"] == "p_value_vs_partners"
    assert "9,5 из 10" in h["contradiction_ru"] and "2,5 из 10" in h["contradiction_ru"]
    assert "крупнейшему поставщику ушло 63,4 %" in h["contradiction_ru"]


# ---------- условие на драйвер (p_relations_vs_cost) ----------

def _fcs(value):
    return {"cost_structure": [
        {"code": "d_cost_structure_profit_margin", "text_ru": "Прибыль составила −4,3 % выручки (в среднем за 3 месяца)",
         "effect": "down", "metric": "profit_margin", "value": -4.3},
        {"code": "d_cost_structure_fixed_cost_share", "text_ru": f"Постоянные расходы составили {fmt(value)} % расходов (в среднем за 3 месяца)",
         "effect": "up", "metric": "fixed_cost_share", "value": value}]}


def _pair_snap(period, fixed, sid):
    s = snap({"customer_relationships": 10.0, "cost_structure": 2.0}, drivers=_fcs(fixed))
    s["period"], s["snapshot_id"] = period, sid
    return s


def test_fixed_cost_growth_condition():
    cur = _pair_snap("2026-10", 38.5, "11111111-1111-5111-8111-111111111111")
    up = _pair_snap("2025-10", 24.4, "22222222-2222-5222-8222-222222222222")
    flat = _pair_snap("2025-10", 37.0, "33333333-3333-5333-8333-333333333333")
    codes = lambda h: [x["pair_code"] for x in h]
    assert "p_relations_vs_cost" in codes(build_hypotheses(cur, history=[up, cur]))
    h = [x for x in build_hypotheses(cur, history=[up, cur]) if x["pair_code"] == "p_relations_vs_cost"][0]
    assert "выросла с 24,4 до 38,5 %" in h["contradiction_ru"]
    assert "p_relations_vs_cost" not in codes(build_hypotheses(cur, history=[flat, cur]))  # +1,5 п. п. < 3
    assert "p_relations_vs_cost" not in codes(build_hypotheses(cur))  # нет снимка прошлого года
    other = dict(up, company_id="d7192399-7c77-573a-9f14-3202d4bdad9e")
    assert "p_relations_vs_cost" not in codes(build_hypotheses(cur, history=[other, cur]))  # чужая компания
    pre = snap({"customer_relationships": 8.0, "cost_structure": 3.0}, kind="preliminary")
    assert "p_relations_vs_cost" not in codes(build_hypotheses(pre, history=[up]))


@need_data
def test_condition_pair_only_with_growth_on_data():
    pair = next(p for p in LIB.pairs if p.code == "p_relations_vs_cost")
    for company, s in ALL:
        for h in hyps(company, s):
            if h["pair_code"] == pair.code:
                c = condition_values(pair, s, COMPANIES[company])
                assert c["met"] and c["increase"] >= pair.condition.min_increase, (company, s["period"])
