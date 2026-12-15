"""Наборы Ч4 (test_data v1.2.1) в раскладке:

data/sets/ground_truth.json            sets[].files (upload, canonical, category_map, column_mapping), importer_cases
data/sets/<id>/upload/*                файлы владельца, разбиты по годам или полугодиям
data/sets/<id>/canonical/sales.csv     эталон: все годы набора вместе
data/sets/<id>/canonical/money.csv
data/sets/<id>/category_map.json       [CategoryMapEntry]
data/sets/<id>/company.json            Company (currency)
sets[].files.column_mapping            сопоставление набора, два вида:
    {"sales": "<путь>", "money": "<путь>"}   файлы ColumnMapping v1.2.3 (контрактный вид), по одному на kind (Ч4 с v1.2.4)
    "<путь>"                                 один файл формата Ч4 {kind: {заголовок: поле}, value_mapping} (Ч4 до v1.2.3)
"""
from __future__ import annotations

import csv
import io
import json
import os
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from backend.importer import ColumnMapping, ImportResult, import_file, normalize_category_map

REPO = Path(__file__).resolve().parents[3]
TABLE_EXT = {".csv", ".xlsx", ".xlsm", ".txt", ".tsv"}

# Причины отбрасывания в importer_cases Ч4 -> коды enums.json [допущение: соответствие задано по смыслу]
REASON_TO_CODE = {"invalid_date": "bad_date", "non_numeric_quantity": "bad_quantity", "non_numeric_amount": "bad_amount",
                  "empty_product": "empty_product", "empty_amount": "empty_amount", "empty_date": "empty_date",
                  "empty_quantity": "empty_quantity", "future_date": "date_future", "total_row": "total_row",
                  "zero_row": "zero_row"}


def data_dir() -> Path | None:
    for c in (os.environ.get("CH4_DATA_DIR"), REPO / "data", Path.cwd() / "data"):
        if c and (Path(c) / "sets").is_dir():
            return Path(c)
    return None


@lru_cache(maxsize=None)
def ground_truth(data: Path) -> dict:
    p = data / "sets" / "ground_truth.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


# ------------------------------------------------------------------ описание набора

@dataclass
class UploadFile:
    path: Path
    kind: str
    rows: int | None = None


@dataclass
class SetInfo:
    set_id: str
    dir: Path
    uploads: list[UploadFile]
    canonical: dict[str, Path]
    currency: str | None
    category_map: Any
    mappings: dict[str, dict] = field(default_factory=dict)  # kind -> контрактный ColumnMapping


def _kind_by_name(p: Path) -> str | None:
    n = p.stem.casefold()
    return "money" if n.startswith("money") else "sales" if n.startswith("sales") else None


def sets(data: Path) -> list[SetInfo]:
    gt = {s["set_id"]: s for s in ground_truth(data).get("sets", [])}
    out = []
    for d in sorted(p for p in (data / "sets").iterdir() if p.is_dir() and (p / "upload").is_dir()):
        info = gt.get(d.name, {})
        files = info.get("files", {})
        if files.get("upload"):
            ups = [UploadFile(data / "sets" / u["file"], u["kind"], u.get("rows")) for u in files["upload"]]
        else:
            ups = [UploadFile(p, _kind_by_name(p) or "sales") for p in sorted((d / "upload").iterdir())
                   if p.is_file() and p.suffix.lower() in TABLE_EXT]
        canon = {k: d / "canonical" / f"{k}.csv" for k in ("sales", "money") if (d / "canonical" / f"{k}.csv").exists()}
        cmp = data / "sets" / files["category_map"] if files.get("category_map") else d / "category_map.json"
        cmap = normalize_category_map(json.loads(cmp.read_text(encoding="utf-8"))) if cmp.exists() else None
        comp = d / "company.json"
        cur = json.loads(comp.read_text(encoding="utf-8")).get("currency") if comp.exists() else info.get("currency")
        mappings = load_mappings(data, d, files.get("column_mapping"))
        out.append(SetInfo(d.name, d, ups, canon, cur, cmap, mappings))
    return out


def ch4_mapping(kind: str, header_to_field: dict[str, str], value_mapping: dict | None = None) -> dict:
    """Сопоставление Ч4 {заголовок: поле} -> ColumnMapping v1.2.3 {kind, mapping: {поле: заголовок}}."""
    cm: dict[str, Any] = {"kind": kind, "mapping": {f: h for h, f in header_to_field.items()}}
    dv = (value_mapping or {}).get("direction")
    if kind == "money" and dv and "direction" in cm["mapping"]:
        cm["direction_values"] = {"in": [k for k, v in dv.items() if v == "in"], "out": [k for k, v in dv.items() if v == "out"]}
    ColumnMapping.from_dict(cm)  # должен быть корректным контрактом
    return cm


def load_mappings(data: Path, set_dir: Path, ref: Any) -> dict[str, dict]:
    """sets[].files.column_mapping -> {kind: ColumnMapping (dict)}.

    Словарь {kind: путь} — по файлу ColumnMapping на вид; строка — путь к файлу формата Ч4 или к одному ColumnMapping;
    нет ссылки — upload/column_mapping.json набора, если он есть.
    """
    if isinstance(ref, dict):
        out: dict[str, dict] = {}
        for kind, rel in ref.items():
            if kind not in ("sales", "money"):
                raise AssertionError(f"{set_dir.name}: column_mapping: неизвестный вид «{kind}»")
            p = data / "sets" / rel
            assert p.is_file(), f"{set_dir.name}: нет файла сопоставления {p}"
            got = ch4_mappings(json.loads(p.read_text(encoding="utf-8")))
            assert set(got) == {kind}, f"{p}: ожидался ColumnMapping вида {kind}, получено {sorted(got)}"
            out[kind] = got[kind]
        return out
    p = data / "sets" / ref if isinstance(ref, str) and ref else set_dir / "upload" / "column_mapping.json"
    return ch4_mappings(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else {}


def ch4_mappings(obj: dict) -> dict[str, dict]:
    if "kind" in obj and "mapping" in obj:  # уже контрактный вид ColumnMapping
        ColumnMapping.from_dict(obj)
        return {obj["kind"]: obj}
    return {k: ch4_mapping(k, obj[k], obj.get("value_mapping")) for k in ("sales", "money") if isinstance(obj.get(k), dict)}


# ------------------------------------------------------------------ импорт набора (один раз на сессию тестов)

@dataclass
class SetImport:
    info: SetInfo
    results: list[tuple[UploadFile, ImportResult]]
    modes: dict[str, str] = field(default_factory=dict)  # имя файла -> "confirmed" | "auto"

    def rows(self, kind: str) -> list:
        return [r for u, res in self.results if res.report.kind == kind for r in res.rows]


def mode_of(info: SetInfo, u: UploadFile) -> str:
    """confirmed — файл импортируется по сопоставлению набора, auto — по автосопоставлению."""
    return "confirmed" if info.mappings.get(u.kind) else "auto"


def run_file(info: SetInfo, u: UploadFile) -> ImportResult:
    cm = info.mappings.get(u.kind)
    kw: dict[str, Any] = {"mapping": cm} if cm else {"auto_confirm": True, "kind": u.kind}
    return import_file(u.path.read_bytes(), u.path.name, currency=info.currency,
                       category_map=info.category_map if u.kind == "money" else None, **kw)


_CACHE: dict[str, SetImport] = {}


def import_set(info: SetInfo) -> SetImport:
    if info.set_id not in _CACHE:
        _CACHE[info.set_id] = SetImport(info, [(u, run_file(info, u)) for u in info.uploads],
                                        {u.path.name: mode_of(info, u) for u in info.uploads})
    return _CACHE[info.set_id]


# ------------------------------------------------------------------ canonical

def read_canonical(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_bytes().decode("utf-8-sig"))))


def _num(v: Any, digits: int) -> str:
    if v is None or v == "":
        return ""
    q = Decimal(str(v)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return f"{abs(q) if q == 0 else q:.{digits}f}"


def _txt(v: Any) -> str:
    return "" if v is None else str(v)


def sale_tuple(r: dict) -> tuple:
    return (r["date"], _txt(r["product"]), _num(r["quantity"], 3), _num(r["amount"], 2), _txt(r.get("customer")),
            _txt(r.get("channel")), _num(r.get("unit_cost"), 2), _txt(r.get("order_id")))


def money_tuple(r: dict) -> tuple:
    return (r["date"], _num(r["amount"], 2), r["direction"], _txt(r["category"]), _txt(r.get("counterparty")), r["cost_class"])


# ------------------------------------------------------------------ importer_cases

@dataclass
class Case:
    case_id: str
    file: Path
    kind: str
    mapping: dict | None
    expected: dict
    set_dir: Path


def importer_cases(data: Path) -> list[Case]:
    out = []
    for c in ground_truth(data).get("importer_cases", []):
        f = data / "sets" / c["file"]
        cm = c.get("column_mapping")
        mapping = None
        if isinstance(cm, dict) and cm:
            mapping = cm if "kind" in cm and "mapping" in cm else ch4_mapping(c["kind"], cm, c.get("value_mapping"))
        out.append(Case(c.get("case_id", c["file"]), f, c["kind"], mapping, c.get("expected", {}),
                        data / "sets" / Path(c["file"]).parts[0]))
    return out
