"""R14: ни одно настоящее название не попадает в запрос провайдеру. Без сети."""
from __future__ import annotations

import json

import pytest

from backend.llm.builders import report_request
from backend.llm.config import LlmConfig
from backend.llm.facade import LlmFacade
from backend.llm.integrations import propose_card_detailed, report_summary_detailed, triz_idea_detailed
from backend.llm.providers import GeminiProvider, GroqProvider, OllamaProvider

from .helpers import NAMES, FakeProvider, cards, diagnosis, load, report, smart_good


def _quoted(text: str) -> list[str]:
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "«":
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == "»" and depth:
            depth -= 1
            if depth == 0:
                out.append(text[start:i])
    return out


def real_names(d: dict) -> set[str]:
    """Все названия из Diagnosis: участники горячих точек, названия в текстах гипотез и доводах."""
    names = {s["member"] for s in d.get("hot_spots") or []}
    for h in d.get("hypotheses") or []:
        for t in [h.get("text_ru", "")] + list(h.get("evidence") or []):
            names.update(_quoted(t))
    for dt in (d.get("assessment") or {}).get("hot_spots_detail") or []:
        names.add(dt["member"])
    return {n for n in names if n}


class Recorder:
    """Транспорт, который записывает HTTP-тело и отвечает успехом в формате провайдера."""

    def __init__(self, kind: str):
        self.kind, self.bodies = kind, []

    def __call__(self, url, headers, body, timeout):
        self.bodies.append(body.decode("utf-8"))
        text = "Выручка снизилась."
        resp = {"groq": {"choices": [{"message": {"content": text}}]},
                "gemini": {"candidates": [{"content": {"parts": [{"text": text}]}}]},
                "ollama": {"message": {"content": text}}}[self.kind]
        return 200, json.dumps(resp, ensure_ascii=False).encode("utf-8")


OWNER_CARD = "ЛИЧНАЯ ЗАМЕТКА ВЛАДЕЛЬЦА: главный клиент — ТОО «Альфа Ритейл Групп», маржа 37 %."


def profile(name="Секретный Двор", industry="стройматериалы", **kw) -> dict:
    """BusinessProfile, в котором владелец отредактировал карточку вручную (card_source = user)."""
    p = {"company_id": "11111111-1111-4111-8111-111111111111", "name": name, "industry": industry,
         "currency": "KZT", "answers": cards()[3]["answers"], "card_text": OWNER_CARD, "card_source": "user",
         "version": 2, "updated_at": "2026-12-12T10:00:00Z", "is_complete": True}
    p.update(kw)
    return p


@pytest.mark.parametrize("name", NAMES)
def test_report_prompt_has_no_real_names(name):
    d = diagnosis(name)
    p = FakeProvider(smart_good)
    out = report_summary_detailed(d, report(name), profile=profile(), facade=LlmFacade(LlmConfig(), provider=p))
    assert len(p.calls) == 1
    sent = p.calls[0][0] + p.calls[0][1]
    for n in real_names(d) | {"Секретный Двор"}:
        assert n not in sent, f"утекло название: {n}"
    assert out.result["used_fallback"] is False


@pytest.mark.parametrize("task", ["report", "triz"])
def test_owner_edited_card_never_sent_only_card_for_llm(task):
    """Решение 3: наружу только card_for_llm из кодов ответов, не card_text владельца (card_source = user)."""
    from backend.profile.card import card_for_llm
    pr = profile()
    p = FakeProvider(smart_good)
    f = LlmFacade(LlmConfig(), provider=p)
    if task == "report":
        report_summary_detailed(diagnosis(NAMES[0]), report(NAMES[0]), profile=pr, facade=f)
    else:
        triz_idea_detailed(load("triz_hypothesis.json"), snapshot=load("wheel_snapshot.json"), profile=pr, facade=f)
    sent = p.calls[0][1]
    assert OWNER_CARD not in sent and "ЛИЧНАЯ ЗАМЕТКА" not in sent
    assert card_for_llm(pr["answers"], pr["industry"], pr["currency"]) in sent


@pytest.mark.parametrize("kind", ["groq", "gemini", "ollama"])
@pytest.mark.parametrize("name", NAMES)
def test_http_body_has_no_real_names(kind, name):
    d = diagnosis(name)
    rec = Recorder(kind)
    prov = {"groq": GroqProvider("k", "m", transport=rec), "gemini": GeminiProvider("k", "m", transport=rec),
            "ollama": OllamaProvider("http://x", "m", transport=rec)}[kind]
    req, table = report_request(d)
    LlmFacade(LlmConfig(), provider=prov).generate(req, "шаблон", table=table)
    assert rec.bodies, "запрос не отправлен"
    for n in real_names(d):
        assert n not in rec.bodies[0]
        assert json.dumps(n, ensure_ascii=False)[1:-1] not in rec.bodies[0]


# Названия карточек-фикстур, основа которых есть в отрасли: «Кофейня Зерно» / «кофейня»,
# «Мебель Мастер» / «производство мебели», «СтройМатериал Плюс» / «стройматериалы»,
# «Агентство Медиаполе» / «маркетинговое агентство». Охрана по основе их блокирует → шаблон.
STEM_BLOCKED = {"coffee", "mebel", "stroymat", "agency"}


@pytest.mark.parametrize("card", cards(), ids=lambda c: c["id"])
def test_card_prompt_has_no_company_name(card):
    p = FakeProvider(smart_good)
    prop, out = propose_card_detailed(card["answers"], card["name"], card["industry"], card["currency"],
                                      facade=LlmFacade(LlmConfig(), provider=p))
    if card["id"] in STEM_BLOCKED:
        assert out.reason == "privacy_guard" and p.calls == [] and prop["card_source"] == "template"
    else:
        assert card["name"] not in p.calls[0][0] + p.calls[0][1]
        assert prop["card_source"] == "llm" and prop["card_text"].startswith(f"Компания «{card['name']}»")


def test_triz_prompt_has_no_company_name():
    p = FakeProvider(smart_good)
    h, out = triz_idea_detailed(load("triz_hypothesis.json"), snapshot=load("wheel_snapshot.json"),
                                profile=profile(name="Сладкий день", industry="кондитерская"),
                                facade=LlmFacade(LlmConfig(), provider=p))
    assert out.reason == "ok" and "Сладкий день" not in p.calls[0][1]


def test_guard_blocks_name_hidden_in_industry():
    """Владелец вписал клиента в поле «отрасль» (единственный свободный текст card_for_llm)."""
    p = FakeProvider(smart_good)
    out = report_summary_detailed(diagnosis(NAMES[0]), report(NAMES[0]),
                                  profile=profile(industry="опт, главный клиент ТОО «Альфа Ритейл Групп»"),
                                  facade=LlmFacade(LlmConfig(), provider=p))
    assert out.reason == "privacy_guard" and p.calls == [] and out.result["used_fallback"] is True


@pytest.mark.parametrize("industry", ["кофейня «Кофейня Зерно»",        # точное вхождение
                                      "кофейня сети Зерно",              # основа «зерно»
                                      "сеть кофеен"])                    # основа «кофей» не совпала: «кофее»
def test_guard_exact_and_stem(industry):
    p = FakeProvider(smart_good)
    out = report_summary_detailed(diagnosis(NAMES[1]), report(NAMES[1]),
                                  profile=profile(name="Кофейня Зерно", industry=industry),
                                  facade=LlmFacade(LlmConfig(), provider=p))
    blocked = industry != "сеть кофеен"
    assert (out.reason == "privacy_guard") is blocked
    assert (p.calls == []) is blocked


def test_declined_company_name_is_caught():
    p = FakeProvider(smart_good)
    out = report_summary_detailed(diagnosis(NAMES[1]), report(NAMES[1]),
                                  profile=profile(name="Сладкий день", industry="кондитерская «Сладкого дня»"),
                                  facade=LlmFacade(LlmConfig(), provider=p))
    assert out.reason == "privacy_guard" and p.calls == []


def test_name_stems():
    from backend.llm.facade import name_stems
    assert name_stems("Агентство Медиаполе") == ["агентс", "медиап"]
    assert name_stems("Сладкий день") == ["сладк"]
    assert name_stems("СтройСнаб") == ["стройс"]
    assert name_stems("ИП Ким") == []
