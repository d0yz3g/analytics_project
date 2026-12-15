"""Командная строка: прогнать файл или папку набора через импорт и показать отчёт.

    python -m backend.importer data/ds3_online_shop            # все sales.* и money.* в папке
    python -m backend.importer data/ds1/sales.csv --json
    python -m backend.importer data/ds1/money.csv --category-map data/ds1/category_map.csv --currency KZT

Код возврата: 0 если все файлы загружены, 1 если есть отказ или файл требует сопоставления вручную.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import json

from .categories import load_category_map_csv, normalize_category_map
from .pipeline import import_file

SUFFIXES = {".csv", ".xlsx", ".xlsm", ".txt"}
NAME_HINTS = ("sales", "money")


def _targets(p: Path) -> list[Path]:
    if p.is_file():
        return [p]
    up = [f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in SUFFIXES and "upload" in f.parts]
    if up:  # раскладка data/sets/<id>/upload
        return sorted(up)
    return sorted(f for f in p.rglob("*") if f.is_file() and f.stem in NAME_HINTS and f.suffix.lower() in SUFFIXES)


def _load_cmap(p: Path):
    if p.suffix.lower() == ".json":
        return normalize_category_map(json.loads(p.read_text(encoding="utf-8")))
    return load_category_map_csv(p.read_bytes())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m backend.importer", description="Проверка импорта файлов продаж и денег")
    ap.add_argument("path", type=Path)
    ap.add_argument("--kind", choices=["sales", "money"], help="тип данных (по умолчанию по имени файла или столбцам)")
    ap.add_argument("--category-map", type=Path, help="category_map.csv (direction, category, cost_class) или category_map.json [CategoryMapEntry]")
    ap.add_argument("--currency", choices=["KZT", "RUB", "USD", "EUR"])
    ap.add_argument("--json", action="store_true", help="вывести отчёты как JSON")
    a = ap.parse_args(argv)
    files = _targets(a.path)
    if not files:
        print("Файлы не найдены.", file=sys.stderr)
        return 1
    cmap = _load_cmap(a.category_map) if a.category_map else None
    out, bad = [], 0
    for f in files:
        kind = a.kind or next((h for h in NAME_HINTS if h in f.stem.casefold()), None)
        local_map = cmap
        cm = next((d / n for d in (f.parent, f.parent.parent) for n in ("category_map.json", "category_map.csv") if (d / n).exists()),
                  f.parent / "category_map.csv")
        if local_map is None and kind == "money" and cm.exists():
            local_map = _load_cmap(cm)
        res = import_file(f.read_bytes(), f.name, kind=kind, auto_confirm=True, category_map=local_map, currency=a.currency)
        out.append({"file": str(f), **res.report.to_dict()})
        bad += res.status != "done"
        if not a.json:
            print(f"\n{f}\n  [{res.status}] {res.report.summary_ru}")
            for i in res.report.issues:
                ex = ", ".join(map(str, i.example_rows[:5]))
                print(f"  - {i.severity} {i.code}: {i.message_ru}" + (f" (строки {ex})" if ex else ""))
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
