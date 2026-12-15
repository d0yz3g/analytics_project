"""Проверка наборов по контрактам v1.2.4 валидатором JSON Schema (draft 2020-12).

Схемы берутся из папки contracts (источник истины): sale_row, money_row,
company, business_profile, category_map_entry, column_mapping. Сверх схем проверяется то, что
схема не выражает: знак amount = знак quantity, категория есть в карте,
cost_class совпадает с картой, файлы загрузки дают те же строки, что canonical.

Это контрольная проверка тестовых данных, а не импортёр: файлы читаются в
известном формате набора.
Запуск:  python -m synthgen.validate ../sets [--contracts ../../contracts]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import pandas as pd
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

CONTRACT_VERSION = "1.2.4"
SALE_FIELDS = ["date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id"]
MONEY_FIELDS = ["date", "amount", "direction", "category", "counterparty", "cost_class"]
UPLOAD_MONEY_FIELDS = MONEY_FIELDS[:-1]
NUM = {"sales": ["quantity", "amount", "unit_cost"], "money": ["amount"]}


def default_contracts() -> Path:
    return Path(__file__).resolve().parents[3] / "contracts"


class Schemas:
    def __init__(self, contracts: Path):
        reg = Registry()
        self.raw = {}
        for p in sorted(Path(contracts).glob("*.schema.json")):
            s = json.loads(p.read_text("utf-8"))
            self.raw[p.name[:-len(".schema.json")]] = s
            reg = reg.with_resource(s["$id"], Resource.from_contents(s, default_specification=DRAFT202012))
        self.v = {k: Draft202012Validator(s, registry=reg, format_checker=FormatChecker())
                  for k, s in self.raw.items()}

    def errors(self, name: str, inst) -> list[str]:
        return [f"{'/'.join(map(str, e.absolute_path)) or '.'}: {e.message[:120]}"
                for e in self.v[name].iter_errors(inst)]


def rows_as_contract(df: pd.DataFrame, kind: str) -> list[dict]:
    """DataFrame -> список объектов контракта: пустые необязательные поля опускаются."""
    fields = [c for c in (SALE_FIELDS if kind == "sales" else MONEY_FIELDS) if c in df.columns]
    out = []
    for rec in df[fields].itertuples(index=False, name=None):
        o = {}
        for k, v in zip(fields, rec):
            if v is None or (isinstance(v, float) and math.isnan(v)):
                continue
            o[k] = float(v) if k in NUM[kind] else v
        out.append(o)
    return out


def check_rows(sch: Schemas, df: pd.DataFrame, kind: str, cat_map: list[dict] | None = None,
               max_examples: int = 3) -> list[str]:
    schema = "sale_row" if kind == "sales" else "money_row"
    bad, examples = 0, []
    for i, o in enumerate(rows_as_contract(df, kind)):
        e = sch.errors(schema, o)
        if e:
            bad += 1
            if len(examples) < max_examples:
                examples.append(f"строка {i}: {e[0]}")
    issues = [f"{schema}: нарушений {bad}; " + "; ".join(examples)] if bad else []
    if kind == "sales":
        q, a = df["quantity"], df["amount"]
        n = int((q * a < 0).sum())
        if n:
            issues.append(f"знак amount = знак quantity [допущение]: нарушений {n}")
    else:
        known = {(c["direction"], c["category"]): c["cost_class"] for c in cat_map}
        miss = sum((d, c) not in known for d, c in zip(df["direction"], df["category"]))
        if miss:
            issues.append(f"категория есть в category_map: нарушений {miss}")
        if "cost_class" in df.columns:
            wrong = sum(known.get((d, c)) != k for d, c, k in zip(df["direction"], df["category"], df["cost_class"]))
            if wrong:
                issues.append(f"cost_class совпадает с category_map: нарушений {wrong}")
    return issues


def load_column_mappings(root: Path, ref: dict | None) -> dict | None:
    """ColumnMapping набора по ссылке ground_truth → files.column_mapping ({kind: путь от папки sets})."""
    if not ref:
        return None
    return {kind: json.loads((root / path).read_text("utf-8")) for kind, path in ref.items()}


def read_upload_file(path: Path, kind: str, mappings: dict | None) -> pd.DataFrame:
    """Читает файл варианта загрузки по ColumnMapping (если он есть) и приводит к полям контракта (без cost_class)."""
    cm = (mappings or {}).get(kind)
    hdr = (cm or {}).get("header_row", 1) - 1
    if path.suffix == ".csv":
        df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], header=hdr)
    else:
        df = pd.read_excel(path, dtype=object, sheet_name=(cm or {}).get("sheet", 0), header=hdr)
    if cm:
        df = df.rename(columns={v: k for k, v in cm["mapping"].items()})
        if kind == "money":
            dv = {v: d for d, vals in cm["direction_values"].items() for v in vals}
            df["direction"] = df["direction"].map(dv)
    if path.suffix != ".csv":
        df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    fields = [c for c in (SALE_FIELDS if kind == "sales" else UPLOAD_MONEY_FIELDS) if c in df.columns]
    df = df[fields].copy()
    for c in NUM[kind]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].where(df[c].notna(), None)
    return df


def read_canonical(path: Path, kind: str) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    for c in NUM[kind]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].where(df[c].notna(), None)
    return df


def validate_sets(root: Path, contracts: Path | None = None) -> dict:
    sch = Schemas(contracts or default_contracts())
    truth = json.loads((root / "ground_truth.json").read_text("utf-8"))
    report = {}
    for st in truth["sets"]:
        sid, f = st["set_id"], st["files"]
        cat_map = json.loads((root / f["category_map"]).read_text("utf-8"))
        res = {"company": sch.errors("company", json.loads((root / f["company"]).read_text("utf-8"))),
               "profile": sch.errors("business_profile", json.loads((root / f["profile"]).read_text("utf-8"))),
               "category_map": [e for c in cat_map for e in sch.errors("category_map_entry", c)]}
        prof = json.loads((root / f["profile"]).read_text("utf-8"))
        if prof.get("is_complete") != (len(prof["answers"]) == 9):
            res["profile"].append("is_complete не соответствует answers (R13)")
        keys = [(c["direction"], c["category"]) for c in cat_map]
        if len(keys) != len(set(keys)):
            res["category_map"].append("дубли (direction, category)")
        sales = read_canonical(root / f["canonical_sales"], "sales")
        money = read_canonical(root / f["canonical_money"], "money")
        res["canonical_sales"] = check_rows(sch, sales, "sales")
        res["canonical_money"] = check_rows(sch, money, "money", cat_map)
        mapping = load_column_mappings(root, f["column_mapping"])
        for kind, cm in (mapping or {}).items():
            res.setdefault("column_mapping", []).extend(f"{kind}: {e}" for e in sch.errors("column_mapping", cm))
            if cm.get("kind") != kind:
                res["column_mapping"].append(f"{kind}: в файле kind = {cm.get('kind')}")
        parts = {"sales": [], "money": []}
        cls = {(c["direction"], c["category"]): c["cost_class"] for c in cat_map}
        for u in f["upload"]:
            df = read_upload_file(root / u["file"], u["kind"], mapping)
            if u["kind"] == "money":   # cost_class ставит импорт по таблице категорий
                df["cost_class"] = [cls.get((d, c)) for d, c in zip(df["direction"], df["category"])]
            parts[u["kind"]].append(df)
            iss = check_rows(sch, df, u["kind"], cat_map)
            if iss:
                res[u["file"]] = iss
        res["upload_equals_canonical"] = []
        for kind, canon in (("sales", sales), ("money", money)):
            up = pd.concat(parts[kind], ignore_index=True)
            if list(up.columns) != list(canon.columns):
                res["upload_equals_canonical"].append(f"{kind}: столбцы {list(up.columns)} != {list(canon.columns)}")
            elif not _same_rows(up, canon):
                res["upload_equals_canonical"].append(f"{kind}: строки загрузки не совпадают с каноническими")
        report[sid] = {k: v for k, v in res.items() if v}
        report[sid]["rows"] = st["rows"]
    return report


def _same_rows(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    if len(a) != len(b):
        return False

    def norm(df):
        d = df.copy()
        for c in d.columns:
            if pd.api.types.is_numeric_dtype(d[c]):
                d[c] = d[c].astype(float).round(2)
            else:
                d[c] = d[c].astype(object).where(d[c].notna(), "")
        return d.astype(str).sort_values(list(d.columns)).reset_index(drop=True)
    return norm(a).equals(norm(b))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parents[2] / "sets")
    ap.add_argument("--contracts", type=Path, default=None)
    a = ap.parse_args()
    rep = validate_sets(a.root, a.contracts)
    ok = all(set(v) == {"rows"} for v in rep.values())
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    print("ИТОГ:", f"все наборы проходят схемы контрактов v{CONTRACT_VERSION}" if ok else "есть нарушения")
    sys.exit(0 if ok else 1)
