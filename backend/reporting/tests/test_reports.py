"""Отчёт из Diagnosis v1.2.2: только контракт, каждое число текста прослеживается к данным."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from backend.reporting import (ReportError, apply_to_diagnosis, build_report, build_report_from, to_markdown,
                               verify_report)
from backend.reporting import builder as B
from backend.reporting import contracts as C
from backend.reporting import vocab as V

from .conftest import EXAMPLES, ch8_diagnoses, load
from .helpers import resolve

TS = "2026-11-23T00:00:00Z"
REPORT_V = C.validator("report")
DIAG_V = C.validator("diagnosis")


def _build(d, **kw):
    return build_report(d, created_at=TS, **kw)


def _texts(r: dict) -> list[str]:
    out = [r["summary_ru"]] + [p["text_ru"] for s in r["sections"] for p in s["paragraphs"]]
    for h in r["hypotheses"]:
        out += [h["text_ru"], *h["evidence_ru"], *h["checks_ru"]]
    return out


# ------------------------------------------------------------------ контракт
def test_contract_schema_is_used_and_local_copy_removed():
    assert not (Path(B.__file__).with_name("report.schema.json")).exists()
    assert B.SCHEMA_VERSION == "1.0" == C.schema_const("report", "schema_version")


def test_fixtures_are_valid_diagnosis_and_cover_four_types():
    kinds = set()
    for n in EXAMPLES:
        d = load(n)
        assert not list(DIAG_V.iter_errors(d)), n
        kinds.add(d["problem_type"])
    assert kinds == {"sales_drop", "profit_drop", "cash_gap", "cost_growth"}


def test_report_valid_and_every_number_traced(example):
    name, d = example
    rep = _build(d)
    errs = [e.message for e in REPORT_V.iter_errors(rep.data)]
    assert not errs, errs
    assert rep.data["schema_version"] == "1.0"
    v = rep.data["verification"]
    assert v["ok"] and v["numbers_total"] == v["numbers_verified"] > 10, v
    for t in rep.data["trace"]:
        assert t["source"].startswith("diagnosis."), t
        assert resolve(t["source"], d, rep.facts) == pytest.approx(t["value"]), t
    traced = {t["fact_id"] for t in rep.data["trace"]}
    for s in rep.data["sections"]:
        for p in s["paragraphs"]:
            assert set(p["fact_ids"]) <= traced, p
    for ch in rep.data["charts"]:
        for pt in ch["points"]:
            assert pt["fact_id"] in traced


@pytest.mark.skipif(not ch8_diagnoses(), reason="нет experiments/diagnosis/results/examples Ч8")
def test_acceptance_all_ch8_diagnoses():
    """Приёмка: отчёты по всем Diagnosis из выхода Ч8 проходят схему Report, verification.ok."""
    items = ch8_diagnoses()
    assert len(items) >= 5
    for fname, d in items:
        rep = _build(d)
        assert not list(REPORT_V.iter_errors(rep.data)), fname
        assert rep.data["verification"]["ok"], fname


def test_contract_examples_of_diagnosis():
    for p in sorted((C.contracts_dir() / "examples").glob("diagnosis*.example.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        rep = _build(d)
        assert REPORT_V.is_valid(rep.data) and rep.ok, p.name


def test_invalid_input_is_rejected():
    d = load("coffee_sales_drop_delivery")
    del d["decomposition_target"]
    with pytest.raises(ReportError, match="diagnosis.schema.json"):
        _build(d)
    d = load("coffee_sales_drop_delivery")
    d["assessment"]["status_ru"] = "внутреннее поле Ч8"
    with pytest.raises(ReportError):
        _build(d)


# ------------------------------------------------------------------ только контракт
def test_report_structure(example):
    name, d = example
    r = _build(d).data
    kinds = [s["kind"] for s in r["sections"]]
    assert kinds[0] == "conclusion" and "status" in kinds and "breakdown" in kinds and "hot_spots" in kinds
    assert r["summary_ru"] and len(r["summary_ru"]) <= 800
    assert len(r["hypotheses"]) == len(d["hypotheses"])
    assert r["checks"] and r["charts"]
    assert {c["id"] for c in r["charts"]} >= {"headline", "decomposition"}
    assert r["generator"]["used_assessment"] is True
    assert r["status"]["code"] == d["assessment"]["status"]
    assert "гипотез" in r["disclaimer_ru"] and "не утверждает" in r["disclaimer_ru"]
    md = to_markdown(r)
    assert "Что проверить" in md and "Возможные причины" in md


def test_assessment_null_in_diagnosis(example):
    name, d = example
    d["assessment"] = None
    rep = _build(d)
    assert rep.ok and REPORT_V.is_valid(rep.data)
    assert not any(t["source"].startswith("diagnosis.assessment") for t in rep.data["trace"])
    assert rep.data["status"] is None and rep.data["generator"]["used_assessment"] is False
    assert not any(s["kind"] == "status" for s in rep.data["sections"])


def test_assessment_override_for_debugging():
    d = load("coffee_sales_drop_delivery")
    a = copy.deepcopy(d["assessment"])
    a["status"] = "not_significant"
    r = _build(d, assessment=a).data
    assert r["status"]["code"] == "not_significant"
    assert d["assessment"]["status"] == "confirmed"           # вход не меняется
    assert _build(d, assessment=None).data["status"] is None
    with pytest.raises(TypeError):
        build_report(d, a)                                     # второй позиционный аргумент убран


def test_internal_ch8_result_is_ignored():
    """DiagnosisResult Ч8: внутренний assessment (status_ru, hypotheses_detail…) не читается."""
    d = load("coffee_sales_drop_delivery")

    class Result:
        diagnosis = d
        assessment = {"status": "no_deterioration", "status_ru": "чужой текст",
                      "hypotheses_detail": [{"code": "h_sales_drop_channel_drop", "member": "Чужое имя"}]}

    a = build_report_from(Result(), created_at=TS).data
    b = build_report_from({"diagnosis": d, "assessment": Result.assessment}, created_at=TS).data
    c = _build(d).data
    for r in (a, b):
        assert json.dumps(r, ensure_ascii=False, sort_keys=True) == json.dumps(c, ensure_ascii=False, sort_keys=True)
    assert "чужой текст" not in json.dumps(a, ensure_ascii=False) and "Чужое имя" not in json.dumps(a, ensure_ascii=False)


@pytest.mark.parametrize("status", ["confirmed", "expected_change", "not_significant", "no_deterioration",
                                    "insufficient_history"])
def test_status_wording_from_assessment_status(status):
    d = load("stroymat_profit_drop_supplier_price")
    d["assessment"]["status"] = status
    r = _build(d).data
    concl = " ".join(p["text_ru"] for p in r["sections"][0]["paragraphs"])
    assert B.STATUS_SHORT[status] in concl
    assert r["status"] == {"code": status, "label_ru": V.STATUS[status], "severity": d["assessment"]["severity"]}
    if status != "confirmed":
        assert "подтверждено" not in r["summary_ru"]
        assert r["checks"][0]["hypothesis_code"] is None


def test_profile_wording_from_contract():
    d = load("cosmetics_sales_drop_premium_mix")
    r = _build(d).data
    st = " ".join(p["text_ru"] for s in r["sections"] if s["kind"] == "status" for p in s["paragraphs"])
    assert "проверен разрез «клиенты»" in st
    d["assessment"]["profile_dimensions"] = []
    d["profile_version"] = None
    st = " ".join(p["text_ru"] for s in _build(d).data["sections"] if s["kind"] == "status" for p in s["paragraphs"])
    assert "Ответы анкеты при этом расчёте не учитывались" in st


# ------------------------------------------------------------------ measure, tax, cash_gap, ±%
def test_hot_spot_wording_by_measure(example):
    name, d = example
    r = _build(d).data
    hs = next(s for s in r["sections"] if s["kind"] == "hot_spots")
    text = " ".join(p["text_ru"] for p in hs["paragraphs"])
    for s in d["hot_spots"]:
        label = B._measure(s["measure"], d["problem_type"])[0]
        assert f"— {label}:" in text, (s["measure"], text[:200])
    assert not hasattr(V, "HOT_SPOT_MEANING")


def test_measure_drives_wording_not_table():
    d = load("agency_cash_gap_client_nonpayment")
    for s in d["hot_spots"]:
        if s["dimension"] == "counterparty":
            s["measure"] = "cost"           # допустимо для cash_gap по схеме
    r = _build(d).data
    p = next(p for s in r["sections"] if s["kind"] == "hot_spots" for p in s["paragraphs"]
             if p["id"] == "hot_spots.counterparty")
    assert p["text_ru"].startswith("Контрагенты — выплаты:") and "выплаты снизились на" in p["text_ru"]


def test_unpaid_wording():
    r = _build(load("agency_cash_gap_client_nonpayment")).data
    assert "недополучено" in r["summary_ru"] and "всех недоплат" in r["summary_ru"]
    p = next(p for s in r["sections"] if s["kind"] == "hot_spots" for p in s["paragraphs"]
             if p["id"] == "hot_spots.customer")
    assert "ожидалась оплата" in p["text_ru"] and "фактически оплачено" in p["text_ru"] and "было " not in p["text_ru"]


def test_tax_factor_label():
    r = _build(load("stroymat_profit_drop_supplier_price")).data
    bd = " ".join(p["text_ru"] for s in r["sections"] if s["kind"] == "breakdown" for p in s["paragraphs"])
    assert "Налоги — прибыль" in bd and "Операционные расходы — прибыль" in bd
    assert "операционные расходы и налоги" not in json.dumps(r, ensure_ascii=False)
    assert V.FACTOR["tax"][0] == "налоги"
    wf = next(c for c in r["charts"] if c["id"] == "decomposition")
    assert wf["kind"] == "waterfall" and "Налоги" in [p["label_ru"] for p in wf["points"]]


def test_cash_gap_shares_from_decomposition_target():
    d = load("agency_cash_gap_client_nonpayment")
    rep = _build(d)
    r = rep.data
    assert d["decomposition_target"] != d["headline"]["change_abs"]
    intro = next(p for s in r["sections"] if s["kind"] == "breakdown" for p in s["paragraphs"]
                 if p["id"] == "breakdown.intro")
    assert intro["fact_ids"] == ["dec.target"] and "от этой суммы" in intro["text_ru"]
    main = next(p for p in r["sections"][0]["paragraphs"] if p["id"] == "conclusion.1")
    assert "dec.target" in main["fact_ids"] and "headline.change_abs" not in main["fact_ids"]
    assert any(k["id"] == "decomposition_target" for k in r["key_numbers"])
    # остаток (headline_value, headline_baseline_value) и поток окна (expected, dev_abs) не сравниваются
    balance, flow = {"a.value", "a.base_value"}, {"a.expected", "a.sigma", "a.sigma_pct"}
    every = [p["fact_ids"] for s in r["sections"] for p in s["paragraphs"]] + \
            [[pt["fact_id"] for pt in c["points"]] for c in r["charts"]] + [[k["fact_id"]] for k in r["key_numbers"]]
    assert not any(set(ids) & flow for ids in every)
    assert not any(t["source"].endswith(("expected.expected", "dev_abs")) for t in r["trace"])
    # доли в тексте — contribution_pct из Diagnosis (R4: от decomposition_target)
    for x in d["decomposition"]:
        assert x["contribution_pct"] == pytest.approx(x["contribution_abs"] / d["decomposition_target"] * 100, abs=0.05)


def _spread_pct_phrase(r: dict) -> bool:
    return any(re.search(r"разброс\w*[^.]*±[\d\s,]+%", t) for t in _texts(r))


def test_spread_percent_only_for_log_scale():
    coffee = load("coffee_sales_drop_delivery")
    assert coffee["assessment"]["expected"]["scale"] == "log"
    assert _spread_pct_phrase(_build(coffee).data)
    profit = load("stroymat_profit_drop_supplier_price")
    assert profit["assessment"]["expected"]["scale"] == "diff"
    r = _build(profit).data
    assert not _spread_pct_phrase(r)
    assert any("разброс показателя — около ±" in t and "₸" in t for t in _texts(r))
    coffee["assessment"]["expected"]["scale"] = "diff"
    coffee["assessment"]["expected"]["sigma"] = 650000.0
    assert not _spread_pct_phrase(_build(coffee).data)
    cash = _build(load("agency_cash_gap_client_nonpayment")).data
    assert not any("разброс" in t for t in _texts(cash))


def test_spread_in_evidence_dropped_unless_log():
    d = load("stroymat_profit_drop_supplier_price")
    d["hypotheses"][0]["evidence"].append("Отклонение от ожидания: -42,1 % при обычном разбросе ±11,4 %")
    r = _build(d).data
    ev = r["hypotheses"][0]["evidence_ru"][-1]
    assert ev == "Отклонение от ожидания: −42,1 %" and r["verification"]["ok"]
    d = load("coffee_sales_drop_delivery")
    d["hypotheses"][0]["evidence"].append("Отклонение от ожидания: -16,2 % при обычном разбросе ±5,7 %")
    r = _build(d).data
    assert r["hypotheses"][0]["evidence_ru"][-1].endswith("при обычном разбросе ±5,7 %")


# ------------------------------------------------------------------ гипотезы из реестра
def test_hypothesis_texts_from_contract_registry(example):
    name, d = example
    lib = C.hypotheses()
    r = _build(d).data
    for h, src in zip(r["hypotheses"], d["hypotheses"]):
        item = lib[h["code"]]
        assert h["title_ru"] == item["title_ru"]
        assert h["text_ru"] == item["text_ru"].replace("{member}", h["member"] or "{member}")
        assert h["text_ru"] == src["text_ru"]              # Ч8 подставляет тот же шаблон
        assert h["checks_ru"] == [item["check_ru"]]


def test_registry_has_no_digits_and_no_local_copy():
    lib = B.library()
    assert len(lib) == 36 and lib is C.hypotheses()
    for h in lib.values():
        for k in ("title_ru", "text_ru", "check_ru"):
            assert not re.search(r"\d", h.get(k) or ""), (h["code"], k)
    assert "hypotheses" not in B.phrases()


def test_member_from_registry_template():
    r = _build(load("agency_cash_gap_client_nonpayment")).data
    h = r["hypotheses"][0]
    assert h["member"] == "ТОО «Альфа Ритейл Групп»"
    assert "{member}" not in h["text_ru"] and "«ТОО «Альфа Ритейл Групп»»" in h["text_ru"]
    assert B._template_member("Канал «{member}» и снова «{member}».", "Канал «A» и снова «A».") == "A"
    assert B._template_member("Канал «{member}».", "Другой текст") is None


def test_unknown_hypothesis_code_falls_back_to_diagnosis_text():
    d = load("coffee_sales_drop_delivery")
    d["hypotheses"][0]["code"] = "h_sales_drop_something_new"
    rep = _build(d)
    h = rep.data["hypotheses"][0]
    assert rep.ok and h["text_ru"] == d["hypotheses"][0]["text_ru"] and h["title_ru"] == "Возможная причина"


def test_no_hypotheses_gives_generic_checks():
    d = load("mebel_cost_growth_logistics")
    d["hypotheses"] = []
    r = _build(d).data
    assert r["hypotheses"] == []
    assert any("не указали на конкретную причину" in p["text_ru"] for p in r["sections"][0]["paragraphs"])
    assert [c["text_ru"] for c in r["checks"]] == B.phrases()["generic_checks"]["cost_growth"]


# ------------------------------------------------------------------ защита от выдумок и прочее
def test_improvement_is_not_called_drop():
    d = load("coffee_sales_drop_delivery")
    d["headline"]["change_abs"] *= -1
    d["headline"]["change_pct"] *= -1
    d["decomposition_target"] *= -1
    for x in d["decomposition"]:
        x["contribution_abs"] *= -1
    d["assessment"]["status"] = "no_deterioration"
    rep = _build(d)
    assert rep.ok
    assert "выручка выросла на" in rep.data["summary_ru"]
    assert "падени" not in rep.data["summary_ru"]


def test_zero_change():
    d = load("coffee_sales_drop_delivery")
    d["headline"]["change_abs"] = 0.0
    rep = _build(d, assessment=None)
    assert rep.ok and "не изменилась" in rep.data["summary_ru"]


def test_invented_number_is_caught(example):
    name, d = example
    rep = _build(d)
    bad = copy.deepcopy(rep.data)
    bad["sections"][0]["paragraphs"][0]["text_ru"] += " Прибыль вырастет на 123 456 ₸."
    v = verify_report(bad, rep.facts)
    assert not v.ok and any(u.token.startswith("123") for u in v.unverified)
    other = rep.data["key_numbers"][0]["display_ru"]
    bad2 = copy.deepcopy(rep.data)
    bad2["glossary"] = ["Пример: " + other]
    assert not verify_report(bad2, rep.facts, strict=True).ok
    assert verify_report(bad2, rep.facts, strict=False).ok


def test_generator_refuses_unverified_text(monkeypatch):
    lib = copy.deepcopy(C.hypotheses())
    lib["h_sales_drop_channel_drop"]["title_ru"] = "Канал потерял 77 % клиентов"
    monkeypatch.setattr(B, "library", lambda: lib)
    with pytest.raises(ReportError):
        _build(load("coffee_sales_drop_delivery"))
    rep = _build(load("coffee_sales_drop_delivery"), config=B.ReportConfig(strict_verification=False))
    assert not rep.ok


def test_digits_in_names_are_not_numbers():
    rep = _build(load("stroymat_profit_drop_supplier_price"))
    text = to_markdown(rep.data)
    assert "Цемент М500, мешок 50 кг" in text and "600×300×200" in text
    assert rep.ok


def test_vocab_and_phrases_have_no_digits():
    ph = B.phrases()
    blob = json.dumps({k: v for k, v in ph.items() if k not in ("schema_version", "description_ru")}, ensure_ascii=False)
    assert not re.search(r"\d", blob)
    for s in [V.DISCLAIMER, *V.GLOSSARY.values(), *V.STATUS.values(), *B.STATUS_SHORT.values(),
              *V.CONFIDENCE_HINT.values(), *(x for m in V.MEASURE.values() for x in m),
              *(x for f in V.FACTOR.values() for x in f)]:
        assert not re.search(r"\d", s), s


def test_apply_to_diagnosis_does_not_mutate_and_stays_valid():
    d = load("coffee_sales_drop_delivery")
    before = copy.deepcopy(d)
    rep = _build(d)
    out = apply_to_diagnosis(d, rep)
    assert d == before
    assert out["summary_ru"] == rep.data["summary_ru"]
    assert out["llm_used_fallback"] is True and out["llm_numbers_verified"] is True
    assert not list(DIAG_V.iter_errors(out))


def test_deterministic():
    d = load("cosmetics_sales_drop_premium_mix")
    a, b = _build(d).data, _build(copy.deepcopy(d)).data
    assert json.dumps(a, ensure_ascii=False, sort_keys=True) == json.dumps(b, ensure_ascii=False, sort_keys=True)


def test_currency_sign():
    rep = _build(load("coffee_sales_drop_delivery"), currency="RUB")
    assert "₽" in rep.data["summary_ru"] and "₸" not in rep.data["summary_ru"]


def test_incomplete_period_note():
    d = load("coffee_sales_drop_delivery")
    d["data_quality"]["notes"].append(
        "Период 2026-08 неполный: данные обрываются раньше конца месяца, выводы предварительные")
    d["data_quality"]["notes"].append("Новая заметка: заполнено 42 % строк")
    r = _build(d).data
    data = next(s for s in r["sections"] if s["id"] == "data")
    texts = [p["text_ru"] for p in data["paragraphs"]]
    assert any("неполные" in t for t in texts)
    assert any("42" in t for t in texts)
    assert any("весь месяц" in c["text_ru"] for c in r["checks"])
    assert r["verification"]["ok"]


# ------------------------------------------------------------------ решения автора v1.2.4
def test_round_half_up_in_format_and_strict_check():
    from backend.reporting.facts import FactSheet
    from backend.reporting.numfmt import money, money_short, number, pct
    from backend.reporting.verify import verify_text
    assert money(7861964.5) == "7\u00a0861\u00a0965\u00a0₸"
    assert money(-7861964.5) == "−7\u00a0861\u00a0965\u00a0₸"
    assert money_short(2250000) == "2,3\u00a0млн\u00a0₸" and money_short(2249999.99) == "2,2\u00a0млн\u00a0₸"
    assert pct(2.25) == "2,3\u00a0%" and number(2.675, 2) == "2,68" and number(0.5) == "1" and number(0.4) == "0"
    fs = FactSheet("KZT")
    fs.add("x", 7861964.5, "diagnosis.x", "money")
    assert verify_text("на 7 861 965 ₸", fs, candidates=["x"], exact=True).ok
    assert not verify_text("на 7 861 964 ₸", fs, candidates=["x"], exact=True).ok      # строгий: только HALF_UP
    assert not verify_text("на 7 861 966 ₸", fs, candidates=["x"], exact=True).ok
    assert verify_text("на 7 861 964 ₸", fs).ok and verify_text("на 7 861 965 ₸", fs).ok  # LLM: оба округления
    assert verify_text("около 7,9 млн ₸", fs, candidates=["x"], exact=True).ok


def test_exact_half_in_report():
    d = load("stroymat_profit_drop_supplier_price")
    assert d["hot_spots"][0]["contribution_abs"] == 7861964.5
    rep = _build(d)
    assert rep.ok and "7\u00a0861\u00a0965\u00a0₸" in to_markdown(rep.data)
    bad = copy.deepcopy(rep.data)
    p = next(p for s in bad["sections"] if s["kind"] == "hot_spots" for p in s["paragraphs"]
             if "7\u00a0861\u00a0965" in p["text_ru"])
    p["text_ru"] = p["text_ru"].replace("7\u00a0861\u00a0965", "7\u00a0861\u00a0964", 1)
    assert not verify_report(bad, rep.facts).ok


def test_method_none_wording():
    d = load("coffee_sales_drop_delivery")
    assert d["assessment"]["expected"]["method"] == "none"
    r = _build(d).data
    st = " ".join(p["text_ru"] for s in r["sections"] if s["kind"] == "status" for p in s["paragraphs"])
    assert st.startswith("Ожидался уровень прошлого месяца — около ")
    assert any(k["label_ru"] == "Ожидалось (уровень прошлого месяца)" for k in r["key_numbers"])
    d["baseline_kind"], d["baseline_period"] = "same_period_last_year", "2025-08"
    st = " ".join(p["text_ru"] for s in _build(d).data["sections"] if s["kind"] == "status" for p in s["paragraphs"])
    assert "Ожидался уровень того же месяца прошлого года" in st


def test_cash_gap_main_value_both_windows():
    d = load("agency_cash_gap_client_nonpayment")
    assert d["baseline_kind"] == "same_period_last_year"
    assert d["assessment"]["expected"]["dev_abs"] == pytest.approx(d["decomposition_target"], abs=0.01)   # R19 v1.2.4
    r = _build(d).data
    assert "за двенадцать месяцев денег меньше ожидаемого на 30,9" in r["summary_ru"]
    # окно 1 месяц: dev_abs отличается и как главная величина не выводится
    m = copy.deepcopy(d)
    m["baseline_kind"], m["baseline_period"] = "prev_period", "2026-08"
    m["assessment"]["expected"]["dev_abs"] = -4_000_000.0
    rep = _build(m)
    assert rep.ok and "за месяц денег меньше ожидаемого на 30,9" in rep.data["summary_ru"]
    assert not any(t["source"].endswith(("dev_abs", "expected.expected")) for t in rep.data["trace"])
    assert "4,0" not in json.dumps(rep.data, ensure_ascii=False) and "4\u00a0000\u00a0000" not in to_markdown(rep.data)


def test_detail_labels_from_schema_description():
    cash = _build(load("agency_cash_gap_client_nonpayment")).data
    hs = {p["id"]: p["text_ru"] for s in cash["sections"] if s["kind"] == "hot_spots" for p in s["paragraphs"]}
    assert hs["hot_spots.category"].startswith("Статьи — выплаты:")
    assert "годом раньше" in hs["hot_spots.counterparty"] and "за последние двенадцать месяцев" in hs["hot_spots.counterparty"]
    coffee = _build(load("coffee_sales_drop_delivery")).data
    hs = {p["id"]: p["text_ru"] for s in coffee["sections"] if s["kind"] == "hot_spots" for p in s["paragraphs"]}
    assert "в июле 2026 — " in hs["hot_spots.channel"] and "в августе 2026 — " in hs["hot_spots.channel"]
    profit = _build(load("stroymat_profit_drop_supplier_price")).data
    labels = {p["text_ru"].split(":")[0] for s in profit["sections"] if s["kind"] == "hot_spots" for p in s["paragraphs"]}
    assert "Товары — валовая прибыль" in labels


def test_year_swap_is_caught():
    """Подмена числа другим верным числом того же абзаца: год базы → год периода."""
    rep = _build(load("agency_cash_gap_client_nonpayment"))
    bad = copy.deepcopy(rep.data)
    p = bad["sections"][0]["paragraphs"][0]
    assert "сентябрём 2025" in p["text_ru"]
    p["text_ru"] = p["text_ru"].replace("сентябрём 2025", "сентябрём 2026")
    v = verify_report(bad, rep.facts)
    assert not v.ok and any("baseline.year" in u.token for u in v.unverified)
    assert verify_report(bad, rep.facts, strict=False).ok          # общий режим (LLM) так не проверяет
