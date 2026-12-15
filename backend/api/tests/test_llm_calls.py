"""Вызовы Ч19 на настоящем backend.llm (без ключа модели, без сети): подписи из backend/llm/README.md.

Шпионы оборачивают настоящие функции Ч19 и ничего не перехватывают: ошибка подписи падает в тесте.
"""
from __future__ import annotations

import json

import pytest

import backend.llm as ch19
from backend.api.integrations import llm as integ

from .test_company_profile import FULL, make_company
from .test_integration_ch4 import SETS


class Spy:
    def __init__(self, fn):
        self.fn, self.calls = fn, []

    def __call__(self, *a, **kw):
        self.calls.append((a, kw))
        return self.fn(*a, **kw)


@pytest.fixture
def spies(monkeypatch):
    out = {}
    for name in ("propose_card", "report_summary", "apply_llm_to_diagnosis", "triz_idea"):
        s = Spy(getattr(ch19, name))
        monkeypatch.setattr(ch19, name, s)
        out[name] = s
    return out


def test_propose_card_goes_through_ch19(client, user, spies):
    c = make_company(client, name="Кофейня «Утро»")
    client.put("/profile/answers", json={"answers": FULL})
    r = client.post("/profile/card/generate")
    assert r.status_code == 200
    (args, kw), = spies["propose_card"].calls
    assert len(args) == 4 and not kw
    answers, name, industry, currency = args
    assert answers == client.get("/profile").json()["answers"] and (name, industry, currency) == (c["name"], c["industry"], "KZT")
    card = r.json()
    assert card["card_source"] == "template"                                 # без ключа — шаблон Ч5 через Ч19
    from backend.profile import build_card_text
    assert card["card_text"] == build_card_text(answers, name, industry, currency)


def test_card_from_model_is_passed_through(client, user, monkeypatch, engine):
    make_company(client)
    client.put("/profile/answers", json={"answers": FULL})
    monkeypatch.setattr(ch19, "propose_card", lambda a, n, i, cur: {"card_text": "Текст модели.", "card_source": "llm"})
    assert client.post("/profile/card/generate").json() == {"card_text": "Текст модели.", "card_source": "llm"}
    from sqlalchemy import text
    with engine.connect() as conn:
        row = conn.execute(text("SELECT used_fallback, provider FROM llm_call_log ORDER BY created_at DESC LIMIT 1")).one()
    assert row.used_fallback is False


def _diag_example():
    return json.loads((SETS.parents[1] / "contracts" / "examples" / "diagnosis.coffee_sales_drop_delivery.example.json")
                      .read_text(encoding="utf-8"))


def test_summarize_and_report_call_ch19_with_documented_signatures(spies):
    diag = _diag_example()
    profile = {"company_id": diag.get("company_id", "x"), "name": "Кофейня «Утро»", "industry": "Общепит", "currency": "KZT",
               "answers": FULL, "card_text": "к", "card_source": "template", "version": 1,
               "updated_at": "2026-12-01T00:00:00Z", "is_complete": True}
    out, lg = integ.summarize(diag, "KZT", profile)
    (args, kw), = spies["report_summary"].calls
    assert len(args) == 2 and args[0]["diagnosis_id"] == diag["diagnosis_id"] and args[1]["schema_version"] == "1.0"
    assert kw == {"profile": profile, "currency": "KZT"}
    (a2, kw2), = spies["apply_llm_to_diagnosis"].calls
    assert len(a2) == 2 and not kw2 and set(a2[1]) >= {"text_ru", "used_fallback", "numbers_verified"}
    assert out["llm_used_fallback"] is True and out["llm_numbers_verified"] is True
    assert out["summary_ru"] == integ.report(diag, "KZT", profile)["summary_ru"]
    assert lg.used_fallback is True and lg.provider == "template"


def test_triz_calls_ch18_then_ch19(spies):
    snap_files = sorted((SETS.parents[1] / "experiments" / "wheel" / "results").glob("*/snapshots.json"))
    found = 0
    for f in snap_files:
        snaps = json.loads(f.read_text(encoding="utf-8"))
        snaps = snaps if isinstance(snaps, list) else snaps.get("snapshots", [])
        for s in snaps[-3:]:
            res = integ.triz(s, snaps, None)
            found += len(res)
            for h, lg in res:
                assert h["llm_used_fallback"] is True and h["llm_numbers_verified"] is True and lg.used_fallback
    assert found > 0
    assert len(spies["triz_idea"].calls) == found
    args, kw = spies["triz_idea"].calls[0]
    assert len(args) == 1 and set(kw) == {"snapshot", "profile"} and args[0]["pair_code"].startswith("p_")
