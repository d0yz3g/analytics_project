"""Фасад: хорошие и плохие ответы поддельного провайдера, повторы, кэш, R14. Без сети."""
from __future__ import annotations

import pytest

from backend.llm import contracts_io
from backend.llm.builders import report_request
from backend.llm.config import LlmConfig
from backend.llm.facade import LlmFacade, clean
from backend.llm.providers import ProviderError

from .helpers import (NAMES, FakeProvider, diagnosis, facade_with, facts_from_prompt, good_report_text, report,
                       smart_good, timeout_error)

FALLBACK = "Шаблонный вывод Ч9."


def _req(name="agency_cash_gap_client_nonpayment"):
    return report_request(diagnosis(name), currency="KZT")


def _assert_contract(res: dict):
    assert contracts_io.errors("llm_text_result", res) == []
    assert res["numbers_verified"] is True          # R14: наружу всегда true


# ------------------------------------------------------------------ хороший ответ
@pytest.mark.parametrize("name", NAMES)
def test_good_answer_passes_for_every_report(name):
    fac, p = facade_with(smart_good)
    req, table = _req(name)
    out = fac.generate_detailed(req, report(name)["summary_ru"], table=table)
    assert out.reason == "ok", out.detail
    _assert_contract(out.result)
    assert out.result["used_fallback"] is False
    first = req["facts"]["hot_spots"][0]["member"]
    real = table.by_alias[first]
    assert f"«{real}»" in out.result["text_ru"]          # псевдоним раскрыт локально
    assert first not in out.result["text_ru"]
    assert len(p.calls) == 1


# ------------------------------------------------------------------ плохие ответы → шаблон
def _bad_variants():
    req, _ = _req()
    good = good_report_text(req["facts"])
    return {
        "invented_number": good + " Это примерно 7 % годового оборота.",
        "computed_sum": good.replace("Возможную причину", "Вместе это 42,3 млн ₸. Возможную причину"),
        "real_client_name": good.replace("«Клиент A»", "клиента ТОО «Альфа Ритейл Групп»"),
        "invented_company": good + " Похожая ситуация у ТОО «Бета Трейд».",
        "unknown_alias": good + " Также просел «Клиент Q».",
        "too_long": good + " Подробнее." * 80,
        "empty": "   ",
        "english": "Revenue dropped by a lot this month.",
        "chinese": good + " 收入下降",
        "wrong_direction": good.replace("снизился", "вырос", 1),
    }


EXPECTED_REASON = {
    "invented_number": "unverified_number", "computed_sum": "unverified_number", "real_client_name": "real_name",
    "invented_company": "invented_name", "unknown_alias": "unknown_alias", "too_long": "too_long",
    "empty": "empty", "english": "not_russian", "chinese": "foreign_script",
    "wrong_direction": "wrong_direction",
}


@pytest.mark.parametrize("case", list(EXPECTED_REASON))
def test_bad_answers_fall_back_to_template(case):
    fac, p = facade_with(_bad_variants()[case])
    req, table = _req()
    out = fac.generate_detailed(req, FALLBACK, table=table)
    assert out.reason == EXPECTED_REASON[case], out.detail
    assert out.result == {"text_ru": FALLBACK, "used_fallback": True, "numbers_verified": True}
    _assert_contract(out.result)


def test_timeout_retried_once_then_template():
    fac, p = facade_with(timeout_error(), timeout_error(), smart_good)
    req, table = _req()
    out = fac.generate_detailed(req, FALLBACK, table=table)
    assert out.reason == "provider_error"
    assert len(p.calls) == 2                       # первая попытка + один повтор
    assert out.result["used_fallback"] is True


def test_timeout_then_success_on_retry():
    fac, p = facade_with(timeout_error(), smart_good)
    req, table = _req()
    out = fac.generate_detailed(req, FALLBACK, table=table)
    assert out.reason == "ok" and len(p.calls) == 2


def test_rate_limit_is_retried_client_error_is_not():
    fac, p = facade_with(ProviderError("429", retryable=True, kind="rate_limit"), smart_good)
    req, table = _req()
    assert fac.generate_detailed(req, FALLBACK, table=table).reason == "ok"
    fac2, p2 = facade_with(ProviderError("400", retryable=False, kind="client"), smart_good)
    assert fac2.generate_detailed(req, FALLBACK, table=table).reason == "provider_error"
    assert len(p2.calls) == 1


def test_fallback_provider_used_after_main_fails():
    backup = FakeProvider(smart_good)
    backup.name = "backup"
    fac, main = facade_with(timeout_error(), timeout_error(), fallback=backup)
    req, table = _req()
    out = fac.generate_detailed(req, FALLBACK, table=table)
    assert out.reason == "ok" and out.provider == "backup"
    assert len(main.calls) == 2 and len(backup.calls) == 1


def test_unexpected_exception_in_provider_gives_template():
    class Broken(FakeProvider):
        def complete(self, s, u, t):
            raise KeyError("boom")
    fac = LlmFacade(LlmConfig(provider="none"), provider=Broken())
    req, table = _req()
    out = fac.generate_detailed(req, FALLBACK, table=table)
    assert out.result["used_fallback"] is True


# ------------------------------------------------------------------ без провайдера, выключатель, плохой запрос
def test_no_provider_and_disabled():
    req, table = _req()
    out = LlmFacade(LlmConfig(provider="none")).generate_detailed(req, FALLBACK, table=table)
    assert out.reason == "no_provider" and out.result["used_fallback"]
    p = FakeProvider(smart_good)
    out = LlmFacade(LlmConfig(provider="none", disabled=True), provider=p).generate_detailed(req, FALLBACK)
    assert out.reason == "disabled" and p.calls == []


def test_bad_request_is_not_sent():
    req, table = _req()
    req["facts"]["note"] = "ТОО «Альфа Ритейл Групп»"        # строка вне шаблона схемы
    fac, p = facade_with(smart_good)
    out = fac.generate_detailed(req, FALLBACK, table=table)
    assert out.reason == "bad_request" and p.calls == []


# ------------------------------------------------------------------ кэш
def test_cache_hit_does_not_call_provider_and_failures_are_not_cached():
    fac, p = facade_with(smart_good)
    req, table = _req()
    a = fac.generate(req, FALLBACK, table=table)
    b = fac.generate(req, FALLBACK, table=table)
    assert a == b and len(p.calls) == 1
    out = fac.generate_detailed(req, FALLBACK, table=table)
    assert out.cached is True

    bad, pb = facade_with("Выручка выросла на 999 %.")
    bad.generate(req, FALLBACK, table=table)
    bad.generate(req, FALLBACK, table=table)
    assert len(pb.calls) == 2                       # плохой ответ в кэш не попал


def test_restored_names_can_exceed_limit():
    """Псевдоним короткий, настоящее название длинное: длина проверяется и после подстановки."""
    req, table = _req()
    long_name = "Х" * 790
    table.by_alias["Клиент A"] = long_name
    table.by_real = {(k.split()[0], v): k for k, v in table.by_alias.items()}
    fac, _ = facade_with("Сильнее всего недоплатил «Клиент A».")
    out = fac.generate_detailed(req, FALLBACK, table=table)
    assert out.reason == "too_long"


def test_clean_strips_markdown_and_wrappers():
    assert clean("```\n**Ответ:** Выручка снизилась.\n```") == "Выручка снизилась."
    assert clean('"Текст в кавычках."') == "Текст в кавычках."
    assert clean("- пункт один\n- пункт два") == "пункт один пункт два"


def test_prompt_facts_equal_request_facts():
    fac, p = facade_with(smart_good)
    req, table = _req()
    fac.generate(req, FALLBACK, table=table)
    assert facts_from_prompt(p.calls[0][1]) == req["facts"]


def test_wrong_direction_for_growth_problem():
    req, table = _req("mebel_cost_growth_logistics")          # расходы выросли: change_abs > 0
    good = good_report_text(req["facts"])
    fac, _ = facade_with(good.replace("вырос", "снизился", 1))
    assert fac.generate_detailed(req, FALLBACK, table=table).reason == "wrong_direction"
    fac2, _ = facade_with(good)
    assert fac2.generate_detailed(req, FALLBACK, table=table).reason == "ok"
