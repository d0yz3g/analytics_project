"""Точки подключения Ч5, Ч9, Ч18 и провайдеры/настройки. Без сети."""
from __future__ import annotations

import json

import pytest

from backend.llm import contracts_io
from backend.llm.config import LlmConfig
from backend.llm.facade import LlmFacade
from backend.llm.integrations import (apply_llm_to_diagnosis, apply_llm_to_report, propose_card,
                                      propose_card_detailed, report_summary, triz_idea_detailed)
from backend.llm.providers import GeminiProvider, GroqProvider, OllamaProvider, ProviderError, make_provider
from backend.profile.card import build_card_text

from .helpers import (GOOD_CARD, GOOD_TRIZ, NAMES, FakeProvider, cards, diagnosis, load, report, smart_good,
                      timeout_error)


def fac(*script):
    return LlmFacade(LlmConfig(retries=1), provider=FakeProvider(*script))


# ------------------------------------------------------------------ Ч5
OPEN = [c for c in cards() if c["id"] == "cosmetics"]      # название не пересекается с отраслью


@pytest.mark.parametrize("card", OPEN, ids=lambda c: c["id"])
def test_card_llm_and_template(card):
    a, n, ind, cur = card["answers"], card["name"], card["industry"], card["currency"]
    good = propose_card(a, n, ind, cur, facade=fac(GOOD_CARD))
    assert good["card_source"] == "llm" and len(good["card_text"]) <= 800
    tmpl = build_card_text(a, n, ind, cur)
    for bad in ("Компания работает 5 лет.", GOOD_CARD + " Ещё." * 200, "", timeout_error()):
        prop = propose_card(a, n, ind, cur, facade=fac(bad, bad))
        assert prop == {"card_text": tmpl, "card_source": "template"}


def test_card_without_name_for_llm_variant():
    c = OPEN[0]
    prop = propose_card(c["answers"], c["name"], c["industry"], c["currency"], include_name=False, facade=fac(GOOD_CARD))
    assert prop["card_text"] == GOOD_CARD


def test_card_name_prefixed_when_model_skips_company_word():
    c = OPEN[0]
    prop, _ = propose_card_detailed(c["answers"], c["name"], c["industry"], c["currency"],
                                    facade=fac("Клиенты — частные лица, покупки повторные."))
    assert prop["card_text"].startswith(f"Компания «{c['name']}». Клиенты")


# ------------------------------------------------------------------ Ч9
@pytest.mark.parametrize("name", NAMES)
def test_report_summary_applied_to_diagnosis_and_report(name):
    d, r = diagnosis(name), report(name)
    res = report_summary(d, r, facade=fac(smart_good))
    assert res["used_fallback"] is False
    d2 = apply_llm_to_diagnosis(d, res)
    assert contracts_io.errors("diagnosis", d2) == []
    assert d2["summary_ru"] == res["text_ru"] and d2["llm_used_fallback"] is False
    assert d2["llm_numbers_verified"] is True and d["summary_ru"] is None      # вход не изменён
    r2 = apply_llm_to_report(r, res)
    assert contracts_io.errors("report", r2) == []
    assert r2["generator"]["mode"] == "llm" and r2["summary_ru"] == res["text_ru"]
    trace_ids = {t["fact_id"] for t in r["trace"]}
    assert set(r2["summary_fact_ids"]) <= trace_ids and r2["summary_fact_ids"]


@pytest.mark.parametrize("name", NAMES)
def test_report_summary_fallback(name):
    d, r = diagnosis(name), report(name)
    res = report_summary(d, r, facade=fac("Выручка упала на 77,7 %, это катастрофа."))
    assert res == {"text_ru": r["summary_ru"], "used_fallback": True, "numbers_verified": True}
    d2 = apply_llm_to_diagnosis(d, res)
    assert d2["llm_used_fallback"] is True and contracts_io.errors("diagnosis", d2) == []
    assert apply_llm_to_report(r, res) == r


# ------------------------------------------------------------------ Ч18
def test_triz_idea_good_and_bad():
    h, snap = load("triz_hypothesis.json"), load("wheel_snapshot.json")
    good, out = triz_idea_detailed(h, snapshot=snap, facade=fac(GOOD_TRIZ))
    assert out.reason == "ok" and good["idea_ru"] == GOOD_TRIZ and good["llm_used_fallback"] is False
    assert contracts_io.errors("triz_hypothesis", good) == []
    # «18,0» есть в драйверах снимка — число проходит сверку
    ok2, _ = triz_idea_detailed(h, snapshot=snap, facade=fac(GOOD_TRIZ + " Крупнейший клиент даёт 18,0 % выручки."))
    assert ok2["llm_used_fallback"] is False
    bad, out = triz_idea_detailed(h, snapshot=snap, facade=fac(GOOD_TRIZ + " Маржа вырастет на 15 %."))
    assert out.reason == "unverified_number"
    assert bad["idea_ru"] == h["idea_ru"] and bad["llm_used_fallback"] is True and bad["llm_numbers_verified"] is True
    assert contracts_io.errors("triz_hypothesis", bad) == []


# ------------------------------------------------------------------ настройки
def test_config_from_env():
    c = LlmConfig.from_env({})
    assert c.provider == "none" and c.timeout == 20.0 and c.retries == 1
    c = LlmConfig.from_env({"GEMINI_API_KEY": "g"})
    assert c.provider == "gemini"
    c = LlmConfig.from_env({"GROQ_API_KEY": "x", "GEMINI_API_KEY": "g", "LLM_PROVIDER_FALLBACK": "gemini",
                            "LLM_TIMEOUT": "7", "GROQ_MODEL": "qwen/qwen3.8-27b"})
    assert (c.provider, c.fallback_provider, c.timeout, c.models["groq"]) == ("groq", "gemini", 7.0, "qwen/qwen3.8-27b")
    assert LlmConfig.from_env({"LLM_PROVIDER": "groq"}).provider == "groq"
    assert make_provider("groq", LlmConfig.from_env({"LLM_PROVIDER": "groq"})) is None   # нет ключа → шаблон
    assert LlmConfig.from_env({"LLM_DISABLED": "1"}).disabled


def test_env_without_key_gives_template():
    f = LlmFacade(LlmConfig.from_env({"LLM_PROVIDER": "groq"}))
    d, r = diagnosis(NAMES[0]), report(NAMES[0])
    assert report_summary(d, r, facade=f)["used_fallback"] is True


# ------------------------------------------------------------------ провайдеры: формат запросов и ошибок
def _tr(status, payload, seen):
    def t(url, headers, body, timeout):
        seen.append((url, headers, json.loads(body), timeout))
        return status, json.dumps(payload).encode("utf-8")
    return t


def test_groq_request_format():
    seen = []
    p = GroqProvider("KEY", "openai/gpt-oss-120b", transport=_tr(200, {"choices": [{"message": {"content": "Текст"}}]}, seen))
    assert p.complete("S", "U", 5) == "Текст"
    url, h, body, to = seen[0]
    assert url.endswith("/openai/v1/chat/completions") and h["Authorization"] == "Bearer KEY" and to == 5
    assert body["messages"] == [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
    assert body["reasoning_effort"] == "low"


def test_gemini_request_format():
    seen = []
    p = GeminiProvider("KEY", "gemini-flash-latest", transport=_tr(
        200, {"candidates": [{"content": {"parts": [{"text": "мысль", "thought": True}, {"text": "Текст"}]}}]}, seen))
    assert p.complete("S", "U", 5) == "Текст"
    url, h, body, _ = seen[0]
    assert url.endswith("/models/gemini-flash-latest:generateContent") and h["x-goog-api-key"] == "KEY"
    assert body["systemInstruction"]["parts"][0]["text"] == "S"


def test_ollama_request_format():
    seen = []
    p = OllamaProvider("http://h:11434", "qwen", transport=_tr(200, {"message": {"content": "Текст"}}, seen))
    assert p.complete("S", "U", 5) == "Текст"
    assert seen[0][0] == "http://h:11434/api/chat" and seen[0][2]["stream"] is False


@pytest.mark.parametrize("status,retryable,kind", [(429, True, "rate_limit"), (503, True, "server"),
                                                   (400, False, "client"), (401, False, "client")])
def test_http_errors_mapped(status, retryable, kind):
    p = GroqProvider("K", "m", transport=_tr(status, {"error": "x"}, []))
    with pytest.raises(ProviderError) as e:
        p.complete("S", "U", 1)
    assert e.value.retryable is retryable and e.value.kind == kind


def test_bad_json_and_blocked_gemini():
    p = GroqProvider("K", "m", transport=lambda *a: (200, b"<html>"))
    with pytest.raises(ProviderError) as e:
        p.complete("S", "U", 1)
    assert e.value.kind == "bad_response"
    g = GeminiProvider("K", "m", transport=lambda *a: (200, json.dumps({"promptFeedback": {"blockReason": "SAFETY"}}).encode()))
    with pytest.raises(ProviderError):
        g.complete("S", "U", 1)


def test_public_results_do_not_expose_reason():
    """Решение 6: причина отказа только в журнале; наружу — ровно поля контракта."""
    d, r = diagnosis(NAMES[0]), report(NAMES[0])
    res = report_summary(d, r, facade=fac("Выручка упала на 77,7 %."))
    assert set(res) == {"text_ru", "used_fallback", "numbers_verified"}
    c = [x for x in cards() if x["id"] == "cosmetics"][0]
    assert set(propose_card(c["answers"], c["name"], c["industry"], c["currency"], facade=fac("1 2 3"))) == \
        {"card_text", "card_source"}


def test_fallback_reason_is_logged(caplog):
    import logging
    d, r = diagnosis(NAMES[0]), report(NAMES[0])
    with caplog.at_level(logging.INFO, logger="backend.llm"):
        report_summary(d, r, facade=fac("Выручка упала на 77,7 %."))
    assert "unverified_number" in caplog.text
    assert "Альфа" not in caplog.text                     # настоящих названий в журнале нет
