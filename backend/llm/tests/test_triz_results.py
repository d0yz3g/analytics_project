"""Решение 4: triz_idea на всех гипотезах Ч18 из experiments/triz/results.

Каталог: TRIZ_RESULTS, иначе <корень>/experiments/triz/results. Берутся все объекты TrizHypothesis
из всех *.json (на любой глубине вложенности). Снимок колеса подбирается по snapshot_id из
experiments/wheel/results/*/snapshots.json и preliminary.json (WHEEL_RESULTS), если найден.
Без каталога или без гипотез тест пропускается с причиной.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from backend.llm import contracts_io
from backend.llm.builders import triz_request
from backend.llm.config import LlmConfig
from backend.llm.facade import LlmFacade
from backend.llm.integrations import triz_idea_detailed

from .helpers import GOOD_TRIZ, FakeProvider

ROOT = Path(__file__).resolve().parents[3]
TRIZ_DIR = Path(os.environ.get("TRIZ_RESULTS") or ROOT / "experiments" / "triz" / "results")
WHEEL_DIR = Path(os.environ.get("WHEEL_RESULTS") or ROOT / "experiments" / "wheel" / "results")


def _walk(x, out):
    if isinstance(x, dict):
        if "pair_code" in x and "idea_ru" in x and "axes" in x:
            out.append(x)
        else:
            for v in x.values():
                _walk(v, out)
    elif isinstance(x, list):
        for v in x:
            _walk(v, out)


def _hypotheses() -> list[tuple[str, dict]]:
    if not TRIZ_DIR.is_dir():
        return []
    found = []
    for p in sorted(TRIZ_DIR.rglob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        hs: list = []
        _walk(data, hs)
        found += [(f"{p.relative_to(TRIZ_DIR)}#{i}", h) for i, h in enumerate(hs)]
    return found


def _snapshots() -> dict:
    idx = {}
    if WHEEL_DIR.is_dir():
        for p in WHEEL_DIR.rglob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for s in data if isinstance(data, list) else [data]:
                if isinstance(s, dict) and "snapshot_id" in s and "axes" in s:
                    idx[s["snapshot_id"]] = s
    return idx


HYPS = _hypotheses()
SNAPS = _snapshots()
pytestmark = pytest.mark.skipif(not HYPS, reason=f"нет гипотез Ч18 в {TRIZ_DIR}")


@pytest.mark.parametrize("ident,h", HYPS, ids=[i for i, _ in HYPS] or None)
def test_triz_idea_on_ch18_results(ident, h):
    assert contracts_io.errors("triz_hypothesis", h) == [], "вход Ч18 не по схеме"
    snap = SNAPS.get(h["snapshot_id"])
    req, _ = triz_request(h, snap)
    assert contracts_io.errors("llm_text_request", req) == []

    # без ключа — шаблон Ч18
    no_key = LlmFacade(LlmConfig.from_env({}))
    out, o = triz_idea_detailed(h, snapshot=snap, facade=no_key)
    assert contracts_io.errors("triz_hypothesis", out) == []
    assert o.reason == "no_provider"
    assert out["idea_ru"] == h["idea_ru"] and out["llm_used_fallback"] is True and out["llm_numbers_verified"] is True
    assert {k: v for k, v in out.items() if k not in ("idea_ru", "llm_used_fallback", "llm_numbers_verified")} == \
           {k: v for k, v in h.items() if k not in ("idea_ru", "llm_used_fallback", "llm_numbers_verified")}

    # хороший ответ поддельного провайдера — текст модели, гипотеза по схеме
    good, o = triz_idea_detailed(h, snapshot=snap, facade=LlmFacade(LlmConfig(), provider=FakeProvider(GOOD_TRIZ)))
    assert o.reason == "ok", o.detail
    assert contracts_io.errors("triz_hypothesis", good) == [] and good["llm_used_fallback"] is False

    # выдуманное число — снова шаблон
    bad, o = triz_idea_detailed(h, snapshot=snap,
                                facade=LlmFacade(LlmConfig(), provider=FakeProvider(GOOD_TRIZ + " Маржа вырастет на 999 %.")))
    assert o.reason == "unverified_number" and bad["idea_ru"] == h["idea_ru"]
