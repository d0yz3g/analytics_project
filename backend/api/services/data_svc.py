"""Строки компании из БД во вход модулей (SaleRow / MoneyRow контрактов, Company, BusinessProfile)."""
from __future__ import annotations

from decimal import Decimal

import pandas as pd
from sqlalchemy import Connection, text

from . import profile_svc

SALE_COLS = ["date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id"]
MONEY_COLS = ["date", "amount", "direction", "category", "counterparty", "cost_class"]


def _f(x):
    return None if x is None else float(x) if isinstance(x, Decimal) else x


def load_rows(conn: Connection, company_id: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Все строки компании в порядке вставки (порядок не влияет на расчёты, но делает их воспроизводимыми)."""
    s = conn.execute(text(
        "SELECT to_char(sale_date, 'YYYY-MM-DD'), product, quantity::float8, amount::float8, customer, channel, "
        "unit_cost::float8, order_id FROM sale_row WHERE company_id = :c ORDER BY row_id"), {"c": company_id}).all()
    m = conn.execute(text(
        "SELECT to_char(money_date, 'YYYY-MM-DD'), amount::float8, direction, category, counterparty, cost_class "
        "FROM money_row WHERE company_id = :c ORDER BY row_id"), {"c": company_id}).all()
    sales = pd.DataFrame([tuple(r) for r in s], columns=SALE_COLS)
    money = pd.DataFrame([tuple(r) for r in m], columns=MONEY_COLS)
    return sales, money


def company_input(row) -> dict:
    """Company для monitoring, wheel, diagnosis (остаток — float, дата — ISO)."""
    ob = row["opening_balance"]
    return {"company_id": str(row["company_id"]), "currency": row["currency"],
            "opening_balance": None if ob is None else float(ob),
            "opening_balance_date": None if row["opening_balance_date"] is None else row["opening_balance_date"].isoformat()}


def category_map(conn: Connection, company_id: str) -> dict[tuple[str, str], str]:
    rows = conn.execute(text("SELECT direction, category, cost_class FROM category_map WHERE company_id = :c"),
                        {"c": company_id}).all()
    return {(d, c): cl for d, c, cl in rows}


def current_profile(conn: Connection, company: dict) -> dict | None:
    row = profile_svc.latest_row(conn, str(company["company_id"]))
    return profile_svc.to_contract(row, company) if row else None


def profile_version(conn: Connection, company: dict, version: int | None) -> dict | None:
    if version is None:
        return None
    row = profile_svc.get_version(conn, str(company["company_id"]), int(version))
    return profile_svc.to_contract(row, company) if row else None
