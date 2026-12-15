"""Адаптер открытого датасета UCI Online Retail II -> SaleRow (контракт v1.2.4).

Источник: https://archive.ics.uci.edu/dataset/502/online+retail+ii (CC BY 4.0).
Файл online_retail_II.xlsx скачивается вручную (в сеть из среды сборки доступа нет).

Запуск:  python adapt_online_retail_ii.py online_retail_II.xlsx out/sales.csv
Правила преобразования:
  - date      = дата из InvoiceDate (время отбрасывается)
  - product   = Description без пробелов по краям; пустое описание -> строка отбрасывается
  - quantity  = Quantity; amount = Quantity * Price (отмены 'C...' дают отрицательные значения = возвраты)
  - customer  = "Клиент " + Customer ID; пустой ID -> null
  - channel   = "Великобритания" или "Экспорт" по Country [допущение: страна как канал сбыта]
  - unit_cost = null (в датасете нет себестоимости)
  - order_id  = Invoice (номер счёта; отмена 'C...' — свой номер, это документ возврата); при заполнении
                ≥ 95 % строк sales_count считается по order_id (R18)
  - служебные коды (POST, DOT, M, BANK CHARGES, AMAZONFEE, B, ADJUST, C2, D, CRUK, S, PADS, TEST*) отбрасываются
  - строки с Price <= 0 отбрасываются
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

SERVICE_CODES = {"POST", "DOT", "M", "BANK CHARGES", "AMAZONFEE", "B", "ADJUST", "ADJUST2", "C2", "D",
                 "CRUK", "S", "PADS"}
COLS = ["date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id"]


def adapt(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    df = df.rename(columns={"Customer ID": "CustomerID", "InvoiceNo": "Invoice", "UnitPrice": "Price"})
    total = len(df)
    code = df["StockCode"].astype(str).str.upper().str.strip()
    desc = df["Description"].astype("string").str.strip()
    drop = {
        "service_code": code.isin(SERVICE_CODES) | code.str.startswith("TEST"),
        "empty_description": desc.isna() | (desc == ""),
        "non_positive_price": pd.to_numeric(df["Price"], errors="coerce").fillna(0) <= 0,
    }
    bad = np.zeros(total, bool)
    stats = {}
    for k, m in drop.items():
        m = m.to_numpy() & ~bad
        stats[k] = int(m.sum())
        bad |= m
    d = df[~bad]
    cid = pd.to_numeric(d["CustomerID"], errors="coerce")
    out = pd.DataFrame({
        "date": pd.to_datetime(d["InvoiceDate"]).dt.strftime("%Y-%m-%d"),
        "product": desc[~bad].astype(str),
        "quantity": d["Quantity"].astype(float),
        "amount": np.round(d["Quantity"].astype(float) * d["Price"].astype(float), 2),
        "customer": np.where(cid.notna(), "Клиент " + cid.fillna(0).astype(int).astype(str), None),
        "channel": np.where(d["Country"].eq("United Kingdom"), "Великобритания", "Экспорт"),
        "unit_cost": np.nan,
        "order_id": d["Invoice"].astype("string").str.strip().str.slice(0, 100).astype(object).to_numpy(),
    })[COLS]
    stats.update(rows_total=total, rows_loaded=len(out), returns=int((out["quantity"] < 0).sum()))
    return out.reset_index(drop=True), stats


if __name__ == "__main__":
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    if src.suffix == ".xlsx":
        raw = pd.concat(pd.read_excel(src, sheet_name=None).values(), ignore_index=True)  # два листа: 2009-10 и 2010-11
    else:
        raw = pd.read_csv(src, encoding="utf-8")
    rows, st = adapt(raw)
    dst.parent.mkdir(parents=True, exist_ok=True)
    rows.to_csv(dst, index=False, encoding="utf-8")
    print(st)
