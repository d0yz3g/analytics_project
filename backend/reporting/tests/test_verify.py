"""Сверка чисел текста с фактами (используется и для текста LLM в Ч19)."""
from backend.reporting import FactSheet, verify_text
from backend.reporting import numfmt as N


def _fs():
    fs = FactSheet("KZT")
    fs.add("chg", -2223866.0, "diagnosis.headline.change_abs", "money")
    fs.add("pct", -16.16, "diagnosis.headline.change_pct", "pct")
    fs.add("y", 2026, "diagnosis.period", "year")
    fs.add_literal("Цемент М500, мешок 50 кг")
    return fs


def test_format():
    assert N.number(-2223866) == "−2 223 866"
    assert N.money(2223866) == "2 223 866 ₸"
    assert N.money_short(-2223866, absolute=True) == "2,2 млн ₸"
    assert N.money_short(370476.21) == "370 тыс. ₸"
    assert N.pct(-16.16, signed=True) == "−16,2 %"
    assert N.pct(-0.0, signed=True) == "0,0 %"


def test_parse_forms():
    toks = N.parse_numbers("снизилась на 2,2 млн ₸ (−16,2 %), было 13 762 639 ₸, в 2026 году, 1.5 тыс.")
    vals = [t.value for t in toks]
    assert vals == [2.2e6, 16.2, 13762639.0, 2026.0, 1500.0]
    assert toks[1].signed_value == -16.2


def test_tolerance_by_shown_precision():
    fs = _fs()
    assert verify_text("Выручка снизилась на 2,2 млн ₸ (−16,2 %) в 2026", fs).ok
    assert verify_text("снизилась на 2 223 866 ₸", fs).ok
    assert verify_text("снизилась примерно на 2 млн", fs).ok           # 2 млн: точность ±0,5 млн
    assert not verify_text("снизилась на 2,3 млн ₸", fs).ok
    assert not verify_text("снизилась на 16,3 %", fs).ok
    assert not verify_text("снизилась на 2 223 800 ₸", fs).ok


def test_names_are_masked():
    fs = _fs()
    v = verify_text("Товар «Цемент М500, мешок 50 кг» дал 16,2 %", fs)
    assert v.ok and v.numbers_total == 1


def test_llm_like_text_reports_unverified():
    fs = _fs()
    v = verify_text("Выручка упала на 16 %, а прибыль — на 9 %.", fs)
    assert v.numbers_verified == 1 and [u.token for u in v.unverified] == ["9"]
