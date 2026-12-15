"""Чтение наборов Ч4 v1.2.1 (data/sets/<set_id>/canonical/*.csv, company.json, category_map.json,
profile.json) и эталона ground_truth.json. Это не импорт: канонические CSV уже в формате
контрактов SaleRow и MoneyRow; cost_class проставляется по category_map, как это делает импорт."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pandas as pd

from backend.diagnosis.data import DiagnosisData, prepare_data


def load_ground_truth(data_dir: str | Path) -> dict:
    return json.loads((Path(data_dir) / "sets" / "ground_truth.json").read_text(encoding="utf-8"))


def load_set(data_dir: str | Path, set_id: str) -> dict:
    root = Path(data_dir) / "sets" / set_id
    sales = pd.read_csv(root / "canonical" / "sales.csv", dtype={"product": str, "customer": str, "channel": str})
    money = pd.read_csv(root / "canonical" / "money.csv", dtype={"category": str, "counterparty": str})
    cmap = {(r["direction"], r["category"]): r["cost_class"]
            for r in json.loads((root / "category_map.json").read_text(encoding="utf-8"))}
    money["cost_class"] = [cmap.get((d, c)) for d, c in zip(money["direction"], money["category"])]
    company = json.loads((root / "company.json").read_text(encoding="utf-8"))
    prof = json.loads((root / "profile.json").read_text(encoding="utf-8"))
    answers = prof.get("answers", prof)
    return {"sales": sales, "money": money, "company": company, "answers": answers,
            "profile_version": prof.get("version", 1)}


@lru_cache(maxsize=8)
def prepared(data_dir: str, set_id: str) -> tuple[DiagnosisData, dict, int]:
    s = load_set(data_dir, set_id)
    return prepare_data(s["sales"], s["money"], s["company"]), s["answers"], s["profile_version"]
