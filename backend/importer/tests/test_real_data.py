"""Реальные наборы Ч4 (test_data v1.2.1). canonical — все годы набора вместе, а upload/ разбит по годам, поэтому
сравнивается сумма по всем файлам набора: число строк, выручка, order_id, cost_class и строки целиком.

Каталог данных: CH4_DATA_DIR или <корень репозитория>/data (нужен data/sets). Без данных тесты ПАДАЮТ;
для локальной работы без данных: CH6_ALLOW_NO_DATA=1 -> пропуск.
"""
from __future__ import annotations

import os
from collections import Counter
from decimal import Decimal

import pytest

from backend.importer import analyze_file, import_file
from . import ch4
from .schemas import check, check_preview, check_result

DATA = ch4.data_dir()
SETS = {s.set_id: s for s in ch4.sets(DATA)} if DATA else {}
ORDER_ID_SETS = ("stroymat", "agency", "mebel", "cosmetics")
DIRTY = (1003, 988, 15)


def _require_data():
    if DATA is None:
        msg = "Данные Ч4 не найдены: нужен каталог data/sets (CH4_DATA_DIR или <репозиторий>/data)"
        if os.environ.get("CH6_ALLOW_NO_DATA") == "1":
            pytest.skip(msg)
        pytest.fail(msg)


def _set_ids():
    return list(SETS) or [pytest.param("NO_DATA", id="NO_DATA")]


def _files():
    ps = [pytest.param(s.set_id, u.path.name, id=f"{s.set_id}/{u.path.name}") for s in SETS.values() for u in s.uploads]
    return ps or [pytest.param("NO_DATA", "", id="NO_DATA")]


def _diff(got: Counter, want: Counter, n: int = 3) -> str:
    return f"лишние {list((got - want).items())[:n]}, недостающие {list((want - got).items())[:n]}"


# ------------------------------------------------------------------ наличие

def test_real_data_present():
    _require_data()
    assert set(SETS) == {"coffee", "cosmetics", "mebel", "stroymat", "agency"}, sorted(SETS)
    assert ch4.importer_cases(DATA), "в data/sets/ground_truth.json нет importer_cases"


# ------------------------------------------------------------------ каждый файл: схемы и чистая загрузка

@pytest.mark.parametrize("set_id,name", _files())
def test_real_file_schemas(set_id, name):
    _require_data()
    info = SETS[set_id]
    u = next(x for x in info.uploads if x.path.name == name)
    data = u.path.read_bytes()
    p = analyze_file(data, u.path.name, kind=u.kind)
    check_preview(p)
    assert p.to_dict()["suggested_mapping"] is not None, f"{set_id}/{name}: suggested_mapping = null"
    res = dict((x.path.name, r) for x, r in ch4.import_set(info).results)[name]
    check_result(res)
    rep = res.report
    assert rep.status == "done" and rep.kind == u.kind, f"{set_id}/{name}: {rep.status}, {rep.kind}: {rep.summary_ru}"
    assert rep.rows_dropped == 0, f"{set_id}/{name}: {[(i.code, i.count, i.example_rows) for i in rep.errors]}"
    if u.rows is not None:
        assert rep.rows_loaded == u.rows, f"{set_id}/{name}: {rep.rows_loaded} строк, в ground_truth {u.rows}"
    assert rep.column_mapping is not None
    check("column_mapping", rep.column_mapping.to_dict())
    if info.mappings.get(u.kind):  # подтверждённое сопоставление Ч4 вернулось в отчёт без изменений
        assert rep.column_mapping.to_dict() == info.mappings[u.kind]


# ------------------------------------------------------------------ набор целиком против canonical

@pytest.mark.parametrize("set_id", _set_ids())
def test_real_set_sales_equal_canonical(set_id):
    _require_data()
    imp = ch4.import_set(SETS[set_id])
    got_rows = imp.rows("sales")
    canon = ch4.read_canonical(SETS[set_id].canonical["sales"])
    assert len(got_rows) == len(canon), f"{set_id}: продаж загружено {len(got_rows)}, в canonical {len(canon)}"
    rev_got = sum(Decimal(str(r.amount)) for r in got_rows)
    rev_want = sum(Decimal(r["amount"]) for r in canon)
    assert rev_got == rev_want, f"{set_id}: выручка {rev_got}, в canonical {rev_want}"
    want_oid = Counter(r.get("order_id") or None for r in canon)
    got_oid = Counter(r.order_id for r in got_rows)
    assert got_oid == want_oid, f"{set_id}: order_id: {_diff(got_oid, want_oid)}"
    got = Counter(ch4.sale_tuple(r.to_dict()) for r in got_rows)
    want = Counter(ch4.sale_tuple(r) for r in canon)
    assert got == want, f"{set_id}: строки продаж расходятся с canonical: {_diff(got, want)}"


@pytest.mark.parametrize("set_id", _set_ids())
def test_real_set_money_equal_canonical(set_id):
    _require_data()
    imp = ch4.import_set(SETS[set_id])
    got_rows = imp.rows("money")
    canon = ch4.read_canonical(SETS[set_id].canonical["money"])
    assert len(got_rows) == len(canon), f"{set_id}: платежей загружено {len(got_rows)}, в canonical {len(canon)}"
    got_cc = Counter(r.cost_class for r in got_rows)
    want_cc = Counter(r["cost_class"] for r in canon)
    assert got_cc == want_cc, f"{set_id}: cost_class: {_diff(got_cc, want_cc)}"
    got = Counter(ch4.money_tuple(r.to_dict()) for r in got_rows)
    want = Counter(ch4.money_tuple(r) for r in canon)
    assert got == want, f"{set_id}: строки денег расходятся с canonical: {_diff(got, want)}"
    for _, res in imp.results:
        if res.report.kind == "money":
            assert not res.report.unmapped_categories, f"{set_id}: категории без класса: {res.report.unmapped_categories}"


@pytest.mark.parametrize("set_id", ORDER_ID_SETS)
def test_real_order_id_sets(set_id):
    _require_data()
    assert set_id in SETS, f"нет набора {set_id}"
    rows = ch4.import_set(SETS[set_id]).rows("sales")
    filled = sum(1 for r in rows if r.order_id)
    assert rows and filled == sum(1 for r in ch4.read_canonical(SETS[set_id].canonical["sales"]) if r.get("order_id"))
    assert filled > 0


# ------------------------------------------------------------------ грязный файл (importer_cases)

def _cases():
    return [pytest.param(c, id=c.case_id) for c in ch4.importer_cases(DATA)] if DATA else [pytest.param(None, id="NO_DATA")]


@pytest.mark.parametrize("case", _cases())
@pytest.mark.parametrize("how", ["auto", "confirmed"])
def test_real_importer_case(case, how):
    _require_data()
    info = next((s for s in SETS.values() if s.dir == case.set_dir), None)
    kw = {"mapping": case.mapping} if how == "confirmed" else {"auto_confirm": True, "kind": case.kind}
    if how == "confirmed" and not case.mapping:
        pytest.fail(f"{case.case_id}: в случае нет column_mapping")
    res = import_file(case.file.read_bytes(), case.file.name, currency=info.currency if info else None, **kw)
    check_result(res)
    rep, e = res.report, case.expected
    got = (rep.rows_total, rep.rows_loaded, rep.rows_dropped)
    assert got == (e["rows_total"], e["rows_loaded"], e["rows_dropped"]), f"{case.case_id}: {got}; ошибки {[(i.code, i.count) for i in rep.errors]}"
    if "dropped_by_reason" in e:
        want = {ch4.REASON_TO_CODE.get(k, k): v for k, v in e["dropped_by_reason"].items()}
        have = {i.code: i.count for i in rep.errors}
        assert have == want, f"{case.case_id}: причины отбрасывания {have}, ожидалось {want}"
    if "exact_duplicates_inside_file" in e:
        assert rep.exact_duplicate_rows == e["exact_duplicates_inside_file"]
    if "loaded_amount_sum" in e:
        assert sum(Decimal(str(r.amount)) for r in res.rows) == Decimal(str(e["loaded_amount_sum"]))
    if "loaded_quantity_sum" in e:
        assert sum(Decimal(str(r.quantity)) for r in res.rows) == Decimal(str(e["loaded_quantity_sum"]))
    if "period_from" in e:
        assert (rep.period_from, rep.period_to) == (e["period_from"], e["period_to"])
    if how == "confirmed":
        assert rep.column_mapping.to_dict() == case.mapping


def test_real_dirty_file_1003_988_15():
    _require_data()
    hits = [c for c in ch4.importer_cases(DATA)
            if (c.expected.get("rows_total"), c.expected.get("rows_loaded"), c.expected.get("rows_dropped")) == DIRTY]
    assert hits, f"в importer_cases нет случая {DIRTY}"
    for c in hits:
        rep = import_file(c.file.read_bytes(), c.file.name, mapping=c.mapping).report
        assert (rep.rows_total, rep.rows_loaded, rep.rows_dropped) == DIRTY


# ------------------------------------------------------------------ cosmetics: подтверждённое сопоставление

def test_real_cosmetics_uses_confirmed_mapping(monkeypatch):
    """Оба вида cosmetics импортируются по сопоставлению из ground_truth (sets[].files.column_mapping), а не по
    автосопоставлению: в import_file уходит mapping без auto_confirm, и column_mapping отчёта равен файлу."""
    _require_data()
    info = SETS["cosmetics"]
    assert set(info.mappings) == {"sales", "money"}, f"cosmetics: сопоставления есть только для {sorted(info.mappings)}"
    for cm in info.mappings.values():
        check("column_mapping", cm)
    # 1) что именно уходит в import_file
    calls = []
    monkeypatch.setattr(ch4, "import_file", lambda content, name, **kw: calls.append((name, kw)))
    for u in info.uploads:
        ch4.run_file(info, u)
    kinds = {u.path.name: u.kind for u in info.uploads}
    assert {kinds[n] for n, _ in calls} == {"sales", "money"}
    for name, kw in calls:
        assert kw.get("mapping") == info.mappings[kinds[name]] and not kw.get("auto_confirm"), f"{name}: {kw}"
    monkeypatch.undo()
    # 2) что вернулось в отчёте
    imp = ch4.import_set(info)
    assert set(imp.modes.values()) == {"confirmed"}
    for u, res in imp.results:
        assert res.status == "done", f"{u.path.name}: {res.report.summary_ru}"
        assert res.report.to_dict()["column_mapping"] == info.mappings[u.kind], u.path.name
