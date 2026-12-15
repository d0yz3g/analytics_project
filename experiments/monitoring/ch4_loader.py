"""Чтение наборов Ч4 в настоящей раскладке пакета:

    data/sets/ground_truth.json
    data/sets/<set_id>/canonical/sales.csv, canonical/money.csv   (заголовки контрактов SaleRow, MoneyRow)
    data/sets/<set_id>/category_map.json                          ([{direction, category, cost_class}])
    data/sets/<set_id>/company.json, profile.json
    data/sets/<set_id>/reference/monthly_actual.csv               (эталон показателей по месяцам)

Наборы: coffee, stroymat, agency, mebel, cosmetics. Это не импорт: канонические CSV уже в
формате контрактов, cost_class проставляется по category_map так же, как это делает импорт.
Образец: experiments/diagnosis/ch4_sets.py (Ч8).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

SET_IDS: tuple[str, ...] = ("coffee", "stroymat", "agency", "mebel", "cosmetics")


def sets_dir(data_dir: str | Path) -> Path:
    """Принимает и data/, и data/sets/."""
    d = Path(data_dir)
    return d if (d / "ground_truth.json").exists() else d / "sets"


def load_ground_truth(data_dir: str | Path) -> dict:
    return json.loads((sets_dir(data_dir) / "ground_truth.json").read_text(encoding="utf-8"))


def available_sets(data_dir: str | Path) -> list[str]:
    root = sets_dir(data_dir)
    return [s for s in SET_IDS if (root / s / "canonical" / "sales.csv").exists()]


def load_set(data_dir: str | Path, set_id: str) -> dict:
    root = sets_dir(data_dir) / set_id
    sales = pd.read_csv(root / "canonical" / "sales.csv",
                        dtype={"product": str, "customer": str, "channel": str, "order_id": str})
    money = pd.read_csv(root / "canonical" / "money.csv", dtype={"category": str, "counterparty": str})
    cmap = {(r["direction"], r["category"]): r["cost_class"]
            for r in json.loads((root / "category_map.json").read_text(encoding="utf-8"))}
    money["cost_class"] = [cmap.get((d, c)) for d, c in zip(money["direction"], money["category"])]
    company = json.loads((root / "company.json").read_text(encoding="utf-8"))
    ref_path = root / "reference" / "monthly_actual.csv"
    ref = pd.read_csv(ref_path, dtype={"period": str}) if ref_path.exists() else None
    return {"set_id": set_id, "sales": sales, "money": money, "category_map": cmap,
            "company": company, "reference": ref}
