"""Блок 3: загрузки (preview → ColumnMapping → фон), ON CONFLICT → duplicate_existing, покрытие, карта категорий."""
from __future__ import annotations

import dataclasses
import json
import time

from sqlalchemy import text

from backend.api import jobs
from backend.api.config import get_settings
from backend.api.deps import settings_dep

from .conftest import ContractClient, new_email
from .test_company_profile import make_company

SALES = ("Дата;Товар;Цена;Клиент\n05.10.2026;Кофе;1500;А\n06.10.2026;Чай;700;\n07.10.2026;Кофе;1500;Б\n"
         "07.10.2026;Кофе;1500;Б\nабв;Кофе;1;А\n")
SALES_MAP = {"kind": "sales", "mapping": {"date": "Дата", "product": "Товар", "unit_price": "Цена", "customer": "Клиент"}}


def files(name, text_, ctype="text/csv"):
    return {"file": (name, text_.encode("utf-8") if isinstance(text_, str) else text_, ctype)}


def upload(client, name, text_, mapping, expect=202):
    r = client.post("/uploads", files=files(name, text_), data={"column_mapping": json.dumps(mapping, ensure_ascii=False)})
    assert r.status_code == expect, r.text
    return r.json()


def poll(client, upload_id, timeout=300):
    t0 = time.time()
    while True:
        jobs.wait_idle()
        r = client.get(f"/uploads/{upload_id}").json()
        if r["status"] != "processing":
            return r
        assert time.time() - t0 < timeout, "обработка не завершилась"
        time.sleep(0.05)


def test_sales_upload_flow_r9_r21_and_duplicates(client, user, engine):
    c = make_company(client)
    pv = client.post("/uploads/preview", files=files("продажи.csv", SALES), data={"kind": "sales"})
    assert pv.status_code == 200
    assert pv.json()["suggested_mapping"]["mapping"] == {**SALES_MAP["mapping"]} | pv.json()["suggested_mapping"]["mapping"]
    assert {"date": "Дата", "product": "Товар", "unit_price": "Цена"}.items() <= pv.json()["suggested_mapping"]["mapping"].items()

    created = upload(client, "продажи.csv", SALES, SALES_MAP)
    assert created["status"] == "processing" and created["upload_id"] and created["kind"] == "sales"
    done = poll(client, created["upload_id"])
    assert done["status"] == "done", done
    assert done["rows_loaded"] + done["rows_dropped"] == done["rows_total"]           # R9
    assert done["exact_duplicate_rows"] == 1
    codes = {i["code"] for i in done["issues"]}
    assert {"quantity_defaulted", "amount_computed", "bad_date", "exact_duplicates", "empty_optional"} <= codes
    assert next(i for i in done["issues"] if i["code"] == "quantity_defaulted")["column"] is None
    with engine.connect() as conn:
        n = conn.execute(text("SELECT count(*), count(DISTINCT row_hash) FROM sale_row WHERE company_id = :c"),
                         {"c": c["company_id"]}).one()
    assert n[0] == done["rows_loaded"] == 4 and n[1] == 3                               # дубль внутри файла: dup_idx 1

    # повторная загрузка: все строки уже в базе — duplicate_existing (info), в rows_dropped
    again = poll(client, upload(client, "продажи.csv", SALES, SALES_MAP)["upload_id"])
    dup = next(i for i in again["issues"] if i["code"] == "duplicate_existing")
    assert dup["severity"] == "info" and dup["count"] == 4 and again["rows_loaded"] == 0
    assert again["rows_loaded"] + again["rows_dropped"] == again["rows_total"]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM sale_row WHERE company_id = :c"), {"c": c["company_id"]}).scalar_one() == 4

    # столбца нет в файле → 200 needs_mapping, запись не создаётся
    before = len(client.get("/uploads").json())
    nm = upload(client, "y.csv", "Дата;Товар;Сумма\n01.10.2026;Кофе;100\n",
                {"kind": "sales", "mapping": {"date": "Дата", "product": "Товар", "amount": "Итого"}}, expect=200)
    assert nm["status"] == "needs_mapping" and nm["upload_id"] is None and nm["rows_loaded"] == 0 and nm["finished_at"] is None
    assert nm["column_mapping"]["mapping"]["amount"] == "Сумма"
    assert len(client.get("/uploads").json()) == before

    lst = client.get("/uploads").json()
    assert [u["created_at"] for u in lst] == sorted([u["created_at"] for u in lst], reverse=True)
    cov = client.get("/data/coverage").json()
    assert cov["sales"] == {"rows": 4, "period_from": "2026-10", "period_to": "2026-10"} and cov["money"] is None
    assert cov["history_months"] == 1 and cov["seasonality_available"] is False and cov["has_opening_balance"] is False

    r = client.patch("/company", json={"currency": "USD"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "currency_locked"

    # удаление загрузки: строки уходят каскадом
    assert client.delete(f"/uploads/{created['upload_id']}").status_code == 204
    assert client.get(f"/uploads/{created['upload_id']}").status_code == 404
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM sale_row WHERE company_id = :c"), {"c": c["company_id"]}).scalar_one() == 0
    for bad in ("00000000-0000-4000-8000-0000000000ff", "not-a-uuid"):
        assert client.get(f"/uploads/{bad}").status_code == 404
        assert client.delete(f"/uploads/{bad}").status_code == 404


MONEY_WAYS = [
    ("деньги1.csv", "Дата;Сумма;Тип;Статья\n01.10.2026;1000;Приход;Выручка\n02.10.2026;300;Расход;Аренда\n03.10.2026;50;Перевод;Связь\n",
     {"kind": "money", "mapping": {"date": "Дата", "amount": "Сумма", "direction": "Тип", "category": "Статья"},
      "direction_values": {"in": ["Приход"], "out": ["Расход"]}}),
    ("деньги2.csv", "Дата;Приход;Расход;Контрагент\n01.11.2026;1000;;Банк\n02.11.2026;;300;Аренда\n03.11.2026;10;20;Связь\n",
     {"kind": "money", "mapping": {"date": "Дата", "amount_in": "Приход", "amount_out": "Расход", "counterparty": "Контрагент"}}),
    ("деньги3.csv", "Дата;Сумма;Назначение\n01.09.2026;1000;Выручка\n02.09.2026;-300;Аренда\n03.09.2026;0;Связь\n",
     {"kind": "money", "mapping": {"date": "Дата", "amount": "Сумма", "category": "Назначение"}, "direction_from_sign": True}),
]


def test_money_three_ways_category_map_and_coverage(client, user, engine):
    c = make_company(client, opening_balance=100000, opening_balance_date="2026-08-31")
    for name, body, mapping in MONEY_WAYS:
        r = poll(client, upload(client, name, body, mapping)["upload_id"])
        assert r["status"] == "done", (name, r)
        assert r["rows_loaded"] + r["rows_dropped"] == r["rows_total"]
        assert isinstance(r["unmapped_categories"], list)
        if name == "деньги3.csv":
            assert next(i for i in r["issues"] if i["code"] == "amount_not_positive")["severity"] == "error"
    cov = client.get("/data/coverage").json()
    assert cov["money"]["period_from"] == "2026-09" and cov["money"]["period_to"] == "2026-11"
    assert cov["history_months"] == 3 and cov["has_opening_balance"] is True

    cm = client.get("/category-map").json()
    assert cm and all(e["is_default"] for e in cm)
    assert {e["cost_class"] for e in cm if e["direction"] == "in"} == {"revenue"}
    rent = next(e for e in cm if e["direction"] == "out" and e["category"] == "Аренда")
    r = client.put("/category-map", json={"entries": [{"direction": "out", "category": "  аренда ", "cost_class": "opex"},
                                                      {"direction": "out", "category": "Аренда", "cost_class": "cogs"}]})
    assert r.status_code == 200
    got = next(e for e in r.json() if e["direction"] == "out" and e["category"].strip().casefold() == "аренда")
    assert got["cost_class"] == "cogs" and got["is_default"] is False
    with engine.connect() as conn:
        classes = conn.execute(text("SELECT DISTINCT cost_class FROM money_row WHERE company_id = :c AND direction = 'out' "
                                    "AND category = :cat"), {"c": c["company_id"], "cat": rent["category"]}).scalars().all()
    assert classes == ["cogs"]                                                    # строки переклассифицированы
    r = client.put("/category-map", json={"entries": [{"direction": "in", "category": "Выручка", "cost_class": "opex"}]})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "entries.cost_class"

    # новая загрузка сразу получает класс из карты
    r = poll(client, upload(client, "деньги4.csv", "Дата;Сумма;Тип;Статья\n05.10.2026;70;Расход;АРЕНДА\n",
                            MONEY_WAYS[0][2])["upload_id"])
    assert r["status"] == "done" and r["unmapped_categories"] == []
    with engine.connect() as conn:
        cl = conn.execute(text("SELECT cost_class FROM money_row WHERE company_id = :c AND category = 'АРЕНДА'"),
                          {"c": c["company_id"]}).scalar_one()
    assert cl == "cogs"


def test_mapping_errors_and_bad_files(client, user):
    make_company(client)
    # два способа направления сразу — не по контракту
    r = client.post("/uploads", files=files("x.csv", "Дата;Сумма;Тип;Приход;Расход\n01.10.2026;1;Приход;;\n"),
                    data={"column_mapping": json.dumps({"kind": "money", "mapping": {
                        "date": "Дата", "amount": "Сумма", "direction": "Тип", "amount_in": "Приход", "amount_out": "Расход"}})})
    e = r.json()["error"]
    assert r.status_code == 422 and e["code"] == "mapping_invalid" and e["details"]["field"].startswith("mapping")
    assert "/" not in e["details"]["field"]
    # деньги без способа направления
    r = client.post("/uploads", files=files("деньги.csv", "Дата;Сумма\n01.10.2026;100\n"),
                    data={"column_mapping": json.dumps({"kind": "money", "mapping": {"date": "Дата", "amount": "Сумма"}})})
    assert r.status_code == 422 and r.json()["error"]["code"] == "mapping_invalid"
    assert r.json()["error"]["details"]["field"].split(".")[0] == "mapping"
    # один столбец на два поля (R21)
    r = client.post("/uploads", files=files("п.csv", "Дата;Товар;Сумма\n01.10.2026;Кофе;100\n"),
                    data={"column_mapping": json.dumps({"kind": "sales", "mapping": {"date": "Дата", "product": "Товар",
                                                                                     "amount": "Сумма", "unit_price": "Сумма"}})})
    assert r.status_code == 422 and r.json()["error"]["code"] == "mapping_invalid"
    r = client.post("/uploads", files=files("п.csv", "a;b\n"), data={"column_mapping": "{oops"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "column_mapping"
    r = client.post("/uploads", files=files("п.csv", "a;b\n"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "mapping_invalid"
    # файл
    r = client.post("/uploads/preview", files=files("отчёт.pdf", b"%PDF-1.4 ...", "application/pdf"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "unsupported_file_type"
    r = client.post("/uploads/preview", files=files("п.csv", SALES), data={"kind": "goods"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "kind"
    r = client.post("/uploads/preview", json={"file": "x"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "file"
    r = client.post("/uploads/preview", data={"kind": "sales"}, files={"other": ("a.txt", b"1", "text/plain")})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "file"


def test_file_too_large(app, client, user):
    make_company(client)
    app.dependency_overrides[settings_dep] = lambda: dataclasses.replace(get_settings(), max_upload_mb=1)
    try:
        big = "Дата;Товар;Сумма\n" + "01.10.2026;Кофе;100\n" * 70000
        r = client.post("/uploads/preview", files=files("big.csv", big))
        assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"
    finally:
        app.dependency_overrides.clear()


def test_isolation_between_companies(app, client, user):
    make_company(client)
    up = poll(client, upload(client, "продажи.csv", SALES, SALES_MAP)["upload_id"])
    other = ContractClient(app)
    other.post("/auth/register", json={"email": new_email(), "password": "test-pass-123"})
    make_company(other, name="Чужая")
    assert other.get(f"/uploads/{up['upload_id']}").status_code == 404
    assert other.delete(f"/uploads/{up['upload_id']}").status_code == 404
    assert other.get("/uploads").json() == []
    assert other.get("/data/coverage").json()["sales"] is None
    assert other.violations == []
    assert client.get(f"/uploads/{up['upload_id']}").status_code == 200


def test_uploads_need_company_and_login(app, client, user):
    assert client.get("/uploads").status_code == 404
    anon = ContractClient(app)
    assert anon.get("/uploads").status_code == 401
    assert anon.post("/uploads/preview", files=files("п.csv", SALES)).status_code == 401
