"""Сверка выхода Ч5 с контрактами /contracts (v1.2.2) валидатором JSON Schema.

Проверяется:
  * ProfileRecord.to_contract() всех EXAMPLES (и промежуточных состояний:
    незавершённый профиль, ручная карточка) проходит business_profile.schema.json;
  * ProfileRecord.llm_card_request() проходит llm_text_request.schema.json
    целиком, включая facts.currency = "KZT" (разрешено с контрактов v1.2.2);
  * коды boost_hypothesis из impact_rules.json есть в
    contracts/registries/hypotheses.json (profile_codes гипотез того же типа проблемы).

Каталог контрактов: переменная CONTRACTS_DIR или <корень репозитория>/contracts.
"""
from __future__ import annotations

import glob
import json
import os
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")
referencing = pytest.importorskip("referencing")
from jsonschema import Draft202012Validator, FormatChecker  # noqa: E402
from referencing import Registry, Resource  # noqa: E402
from referencing.jsonschema import DRAFT202012  # noqa: E402

from backend.profile import ProfileHistory  # noqa: E402
from backend.profile.examples import EXAMPLES  # noqa: E402

MODULE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = Path(os.environ.get("CONTRACTS_DIR") or REPO_ROOT / "contracts")

if not (CONTRACTS / "business_profile.schema.json").exists():
    pytest.skip(f"контракты не найдены: {CONTRACTS} (задайте CONTRACTS_DIR)", allow_module_level=True)


def _load(name: str) -> dict:
    return json.loads((CONTRACTS / name).read_text(encoding="utf-8"))


def _validator(schema_file: str) -> Draft202012Validator:
    reg = Registry()
    for p in glob.glob(str(CONTRACTS / "*.schema.json")):
        s = json.loads(Path(p).read_text(encoding="utf-8"))
        reg = reg.with_resource(s["$id"], Resource.from_contents(s, default_specification=DRAFT202012))
    return Draft202012Validator(_load(schema_file), registry=reg, format_checker=FormatChecker())


PROFILE_V = _validator("business_profile.schema.json")
LLM_V = _validator("llm_text_request.schema.json")


def _errors(validator: Draft202012Validator, data: dict) -> list[str]:
    return [f"{'/'.join(map(str, e.absolute_path)) or '<корень>'}: {e.message}"
            for e in validator.iter_errors(data)]


def _records():
    """Записи по всем примерам: исходная версия, ручная карточка, перегенерация."""
    out = []
    for key, ex in EXAMPLES.items():
        h = ProfileHistory()
        rec = h.create(ex["company_id"], ex["name"], ex["industry"], ex["currency"], ex["answers"])
        out.append((f"{key}/v{rec.version}", rec))
        manual = h.set_card_text(ex["company_id"], f"Компания «{ex['name']}». Свой текст владельца.")
        out.append((f"{key}/manual", manual))
        out.append((f"{key}/regenerated", h.regenerate_card(ex["company_id"])))
    # незавершённые профили: без ответов и с частью ответов
    ex = EXAMPLES["stroysnab"]
    h = ProfileHistory()
    out.append(("empty", h.create(ex["company_id"], ex["name"], ex["industry"], ex["currency"])))
    part = dict(list(ex["answers"].items())[:4])
    out.append(("partial", h.update(ex["company_id"], answers_patch=part)))
    return out


RECORDS = _records()
IDS = [name for name, _ in RECORDS]


@pytest.mark.parametrize("rec", [r for _, r in RECORDS], ids=IDS)
def test_to_contract_passes_business_profile_schema(rec):
    data = rec.to_contract()
    assert _errors(PROFILE_V, data) == []
    assert data["is_complete"] == (len(data["answers"]) == 9)


def test_contract_example_roundtrip():
    """Пример Ч3 examples/business_profile.example.json воспроизводится модулем."""
    ex = _load("examples/business_profile.example.json")
    rec = ProfileHistory().create(ex["company_id"], ex["name"], ex["industry"], ex["currency"], ex["answers"])
    got = rec.to_contract()
    assert _errors(PROFILE_V, got) == []
    for k in ("company_id", "name", "industry", "currency", "answers", "is_complete"):
        assert got[k] == ex[k], k


def test_schema_rejects_internal_card_source():
    """Страховка: внутренние auto/manual в контракт не проходят."""
    data = RECORDS[0][1].to_contract()
    assert _errors(PROFILE_V, {**data, "card_source": "auto"})
    assert _errors(PROFILE_V, {**data, "is_complete": False})          # противоречит answers


def _without_currency(req: dict) -> dict:
    facts = {k: v for k, v in req["facts"].items() if k != "currency"}
    return {**req, "facts": facts}


@pytest.mark.parametrize("rec", [r for _, r in RECORDS], ids=IDS)
def test_llm_card_request_passes_schema_except_currency(rec):
    """Всё, кроме facts.currency, проходит схему (страховка: поломка не спрячется за валютой)."""
    req = rec.llm_card_request()
    assert _errors(LLM_V, _without_currency(req)) == []
    assert rec.name not in json.dumps(req, ensure_ascii=False)


@pytest.mark.parametrize("rec", [r for _, r in RECORDS], ids=IDS)
def test_llm_card_request_passes_schema(rec):
    assert _errors(LLM_V, rec.llm_card_request()) == []


def _boost_effects(obj) -> list[dict]:
    out: list[dict] = []
    if isinstance(obj, dict):
        if obj.get("type") == "boost_hypothesis":
            out.append(obj)
        for v in obj.values():
            out.extend(_boost_effects(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_boost_effects(v))
    return out


def test_boost_hypothesis_codes_are_in_registry():
    rules = json.loads((MODULE_DIR / "impact_rules.json").read_text(encoding="utf-8"))
    registry = _load("registries/hypotheses.json")["hypotheses"]
    effects = _boost_effects(rules)
    assert effects, "в impact_rules.json нет правил boost_hypothesis"
    missing = sorted({
        f"{e['hypothesis_code']} ({pt})"
        for e in effects for pt in e["problem_types"]
        if not any(h["problem_type"] == pt and e["hypothesis_code"] in h.get("profile_codes", [])
                   for h in registry)
    })
    assert missing == []
