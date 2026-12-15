"""Проверка обвязки test_real_data.py на синтетическом дереве раскладки Ч4 v1.2.1: upload разбит по годам,
canonical — все годы вместе, sets/ground_truth.json (sets[].files, importer_cases с обратным column_mapping),
category_map.json, company.json, column_mapping.json формата Ч4. Нужна, чтобы проверки на реальных данных
действительно ловили расхождения (порченый canonical должен давать ошибку). Данные выдуманы.
"""
from __future__ import annotations

import csv
import io
import json
import shutil
from collections import Counter
from pathlib import Path

import pytest

from . import ch4
from . import fixtures as fx
from .schemas import check

SALES_COLS = ["date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id"]
MONEY_COLS = ["date", "amount", "direction", "category", "counterparty", "cost_class"]
# ColumnMapping v1.2.3 по одному на вид: так Ч4 будет задавать sets[cosmetics].files.column_mapping
DICT_MAPPINGS = {
    "sales": {"kind": "sales", "mapping": {"date": "Дата", "product": "Товар", "quantity": "Кол-во", "amount": "Сумма",
                                           "customer": "Клиент", "channel": "Канал", "unit_cost": "Себестоимость ед.",
                                           "order_id": "Номер чека"}, "date_format": "%d.%m.%Y"},
    "money": {"kind": "money", "mapping": {"date": "Дата", "amount": "Сумма", "direction": "Вид", "category": "Статья",
                                           "counterparty": "Контрагент"},
              "direction_values": {"in": ["Поступление"], "out": ["Списание"]}},
}


def _csv(cols, rows) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: "" if r.get(k) is None else (r[k].isoformat() if hasattr(r[k], "isoformat") else r[k]) for k in cols})
    return buf.getvalue()


def _build(root: Path, mapping_form: str = "ch4") -> Path:
    """mapping_form: "ch4" — один файл формата Ч4 (строка-путь), "dict" — {kind: путь} к файлам ColumnMapping v1.2.3."""
    sets = root / "sets"
    d = sets / "shop"
    (d / "upload").mkdir(parents=True)
    (d / "canonical").mkdir()
    sales = fx.sales_rows(240, 7, n_months=24)
    for i, r in enumerate(sales):
        r["order_id"] = f"Ч-{i // 2:05d}"
    money = fx.money_rows(120, 8, n_months=24)
    cmap = [{"direction": "out", "category": c, "cost_class": "cogs" if "Закуп" in c else "opex"} for c in fx.CATEGORIES_OUT]
    cmap += [{"direction": "in", "category": c, "cost_class": "revenue"} for c in fx.CATEGORIES_IN]
    cls = {(e["direction"], e["category"]): e["cost_class"] for e in cmap}
    for m in money:
        m["cost_class"] = cls[(m["direction"], m["category"])]
    ups = []
    for year in sorted({r["date"].year for r in sales}):
        part = [r for r in sales if r["date"].year == year]
        p = d / "upload" / f"sales_{year}.csv"
        body = [[r["date"].strftime("%d.%m.%Y"), r["product"], r["quantity"], r["amount"], r["customer"] or "", r["channel"],
                 r["unit_cost"], r["order_id"]] for r in part]
        p.write_bytes(fx.to_csv_bytes(["Дата", "Товар", "Кол-во", "Сумма", "Клиент", "Канал", "Себестоимость ед.", "Номер чека"],
                                      body, delimiter=";"))
        ups.append({"file": f"shop/upload/{p.name}", "kind": "sales", "rows": len(part)})
        mpart = [m for m in money if m["date"].year == year]
        q = d / "upload" / f"money_{year}.csv"
        q.write_bytes(fx.to_csv_bytes(["Дата", "Сумма", "Вид", "Статья", "Контрагент"],
                                      [[m["date"].isoformat(), m["amount"], {"in": "Поступление", "out": "Списание"}[m["direction"]],
                                        m["category"], m["counterparty"] or ""] for m in mpart]))
        ups.append({"file": f"shop/upload/{q.name}", "kind": "money", "rows": len(mpart)})
    if mapping_form == "dict":
        for kind, cm in DICT_MAPPINGS.items():
            (d / "upload" / f"{kind}.column_mapping.json").write_text(json.dumps(cm, ensure_ascii=False), encoding="utf-8")
        cm_ref = {k: f"shop/upload/{k}.column_mapping.json" for k in DICT_MAPPINGS}
    else:
        (d / "upload" / "column_mapping.json").write_text(json.dumps({
            "money": {"Дата": "date", "Сумма": "amount", "Вид": "direction", "Статья": "category", "Контрагент": "counterparty"},
            "value_mapping": {"direction": {"Поступление": "in", "Списание": "out"}}}, ensure_ascii=False), encoding="utf-8")
        cm_ref = "shop/upload/column_mapping.json"
    (d / "canonical" / "sales.csv").write_text(_csv(SALES_COLS, sales), encoding="utf-8")
    (d / "canonical" / "money.csv").write_text(_csv(MONEY_COLS, money), encoding="utf-8")
    (d / "category_map.json").write_text(json.dumps(cmap, ensure_ascii=False), encoding="utf-8")
    (d / "company.json").write_text('{"currency": "KZT"}', encoding="utf-8")
    dirty = fx.dirty_sales_csv()
    (d / "dirty").mkdir()
    (d / "dirty" / "sales_dirty.csv").write_bytes(dirty.content)
    (sets / "ground_truth.json").write_text(json.dumps({
        "sets": [{"set_id": "shop", "files": {"upload": ups, "category_map": "shop/category_map.json",
                                              "column_mapping": cm_ref}}],
        "importer_cases": [{"case_id": "shop_dirty", "file": "shop/dirty/sales_dirty.csv", "kind": "sales",
                            "column_mapping": {h: h for h in fx.CONTRACT_SALES},
                            "expected": {"rows_total": dirty.total, "rows_loaded": dirty.total - dirty.dropped,
                                         "rows_dropped": dirty.dropped}}]}, ensure_ascii=False), encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def tree(tmp_path_factory) -> Path:
    return _build(tmp_path_factory.mktemp("data"))


def _compare(data: Path) -> None:
    """То же сравнение, что в test_real_data.py, на одном наборе."""
    ch4._CACHE.clear()
    info = ch4.sets(data)[0]
    imp = ch4.import_set(info)
    for u, res in imp.results:
        assert res.status == "done" and res.report.rows_dropped == 0 and res.report.rows_loaded == u.rows
    for kind, tup in (("sales", ch4.sale_tuple), ("money", ch4.money_tuple)):
        got = Counter(tup(r.to_dict()) for r in imp.rows(kind))
        want = Counter(tup(r) for r in ch4.read_canonical(info.canonical[kind]))
        assert got == want, f"{kind}: строки расходятся с canonical"


def test_harness_reads_layout(tree):
    s = ch4.sets(tree)
    assert [x.set_id for x in s] == ["shop"]
    assert len(s[0].uploads) == 4 and s[0].currency == "KZT" and s[0].category_map
    assert s[0].mappings["money"]["direction_values"] == {"in": ["Поступление"], "out": ["Списание"]}
    case = ch4.importer_cases(tree)[0]
    assert case.mapping == {"kind": "sales", "mapping": {h: h for h in fx.CONTRACT_SALES}}


def test_harness_years_summed_against_canonical(tree):
    _compare(tree)


@pytest.mark.parametrize("kind,old,new", [("sales", "Ч-00003", "Ч-99999"), ("money", ",cogs", ",opex")])
def test_harness_catches_corrupted_canonical(tree, tmp_path, kind, old, new):
    d = tmp_path / "data"
    shutil.copytree(tree, d)
    p = d / "sets" / "shop" / "canonical" / f"{kind}.csv"
    text = p.read_text(encoding="utf-8")
    assert old in text
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    with pytest.raises(AssertionError, match="canonical"):
        _compare(d)
    ch4._CACHE.clear()


# ------------------------------------------------------------------ column_mapping вида {kind: путь} (Ч4 с v1.2.4)

@pytest.fixture(scope="module")
def tree_dict(tmp_path_factory) -> Path:
    return _build(tmp_path_factory.mktemp("data_dict"), mapping_form="dict")


def test_dict_form_loads_contract_mapping_per_kind(tree_dict):
    info = ch4.sets(tree_dict)[0]
    assert info.mappings == DICT_MAPPINGS
    for cm in info.mappings.values():
        check("column_mapping", cm)


def test_dict_form_files_imported_by_confirmed_mapping(tree_dict, monkeypatch):
    info = ch4.sets(tree_dict)[0]
    calls = []
    real = ch4.import_file
    monkeypatch.setattr(ch4, "import_file", lambda content, name, **kw: calls.append((name, kw)) or real(content, name, **kw))
    ch4._CACHE.clear()
    imp = ch4.import_set(info)
    assert set(imp.modes.values()) == {"confirmed"} and len(calls) == len(info.uploads) == 4
    for name, kw in calls:
        assert "mapping" in kw and not kw.get("auto_confirm"), (name, kw)
    for u, res in imp.results:
        assert res.status == "done" and res.report.to_dict()["column_mapping"] == DICT_MAPPINGS[u.kind]
    ch4._CACHE.clear()


def test_dict_form_years_summed_against_canonical(tree_dict):
    _compare(tree_dict)


def test_dict_form_rejects_wrong_kind_file(tree_dict, tmp_path):
    d = tmp_path / "data"
    shutil.copytree(tree_dict, d)
    gt = d / "sets" / "ground_truth.json"
    obj = json.loads(gt.read_text(encoding="utf-8"))
    obj["sets"][0]["files"]["column_mapping"] = {"sales": "shop/upload/money.column_mapping.json"}
    gt.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    ch4.ground_truth.cache_clear()
    with pytest.raises(AssertionError, match="ожидался ColumnMapping вида sales"):
        ch4.sets(d)
    ch4.ground_truth.cache_clear()


def test_old_string_form_still_works(tree):
    info = ch4.sets(tree)[0]
    assert set(info.mappings) == {"money"} and info.mappings["money"]["direction_values"] == {"in": ["Поступление"], "out": ["Списание"]}
    ch4._CACHE.clear()
    imp = ch4.import_set(info)
    assert {n: m for n, m in imp.modes.items()} == {u.path.name: ("confirmed" if u.kind == "money" else "auto") for u in info.uploads}
    ch4._CACHE.clear()


def test_no_reference_falls_back_to_upload_column_mapping(tree, tmp_path):
    d = tmp_path / "data"
    shutil.copytree(tree, d)
    gt = d / "sets" / "ground_truth.json"
    obj = json.loads(gt.read_text(encoding="utf-8"))
    obj["sets"][0]["files"].pop("column_mapping")
    gt.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    ch4.ground_truth.cache_clear()
    assert set(ch4.sets(d)[0].mappings) == {"money"}
    ch4.ground_truth.cache_clear()
