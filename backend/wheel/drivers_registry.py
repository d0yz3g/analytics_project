"""Реестр драйверов колеса: contracts/registries/drivers.json (закрытый реестр, v1.2.3; ведёт wheel).

Модуль больше не хранит свою копию реестра. Коды выводятся из rules.yaml, а этот модуль сверяет их
с файлом контрактов:

    python3 -m backend.wheel.drivers_registry --contracts contracts            # сверка, код выхода 1 при расхождении
    python3 -m backend.wheel.drivers_registry --propose /tmp/drivers.json      # предложение для Ч3 после правки правил
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping

from .rules import all_driver_codes, load_rules

REGISTRY_REL = Path("registries") / "drivers.json"


def find_contracts_dir(explicit: str | Path | None = None) -> Path | None:
    for c in (explicit, os.environ.get("WHEEL_CONTRACTS"), "contracts"):
        if c and (Path(c) / REGISTRY_REL).exists():
            return Path(c)
    return None


def load_contract_registry(contracts_dir: str | Path | None = None) -> dict:
    d = find_contracts_dir(contracts_dir)
    if d is None:
        raise FileNotFoundError("Не найден contracts/registries/drivers.json (WHEEL_CONTRACTS)")
    return json.loads((d / REGISTRY_REL).read_text(encoding="utf-8"))


def registry_index(doc: Mapping[str, Any]) -> dict[str, dict]:
    return {i["code"]: i for i in doc["items"]}


def proposed_document() -> dict:
    """Реестр, который следует из rules.yaml (для запроса к Ч3 при изменении правил)."""
    rules = load_rules()
    return {
        "version": rules["version"],
        "owner": "wheel",
        "description_ru": ("Коды драйверов колеса баланса (WheelSnapshot.axes[].drivers[].code). "
                           "Формат кода: d_<ось>_<показатель>; d_<ось>_profile — признак из анкеты. "
                           "template_ru — шаблон text_ru: {value} — значение показателя, {answer} — подписи ответов."),
        "items": all_driver_codes(rules),
    }


def compare_with_rules(doc: Mapping[str, Any]) -> list[str]:
    """Расхождения между реестром контрактов и rules.yaml (пустой список — совпадают)."""
    want = registry_index(proposed_document())
    have = registry_index(doc)
    errs = [f"нет в реестре контрактов: {c}" for c in sorted(set(want) - set(have))]
    errs += [f"лишний код в реестре контрактов: {c}" for c in sorted(set(have) - set(want))]
    for c in sorted(set(want) & set(have)):
        for f in ("block", "kind", "metric", "template_ru"):
            if want[c].get(f) != have[c].get(f):
                errs.append(f"{c}.{f}: в правилах {want[c].get(f)!r}, в реестре {have[c].get(f)!r}")
    return errs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--contracts", default=None)
    ap.add_argument("--propose", default=None, help="записать реестр по rules.yaml в этот файл")
    a = ap.parse_args()
    if a.propose:
        Path(a.propose).write_text(json.dumps(proposed_document(), ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
        print(f"записано предложение: {a.propose}")
        return
    errs = compare_with_rules(load_contract_registry(a.contracts))
    if errs:
        print("\n".join(errs))
        sys.exit(1)
    print("реестр драйверов контрактов совпадает с rules.yaml")


if __name__ == "__main__":
    main()
