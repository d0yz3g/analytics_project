"""Компания: POST, GET, PATCH /company (одна компания на пользователя)."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends
from sqlalchemy import Connection, exists, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from ..body import json_body
from ..db import models as m
from ..deps import CurrentCompany, CurrentUser, current_company, current_user, Db
from ..errors import ApiException
from ..services import pipeline, profile_svc

router = APIRouter()


def company_body(row) -> dict:
    d = {"company_id": str(row["company_id"]), "name": row["name"], "industry": row["industry"],
         "currency": row["currency"], "timezone": row["timezone"]}
    if row["opening_balance"] is not None:
        d["opening_balance"] = float(Decimal(row["opening_balance"]))
        d["opening_balance_date"] = row["opening_balance_date"].isoformat()
    return d


def _text(v: str, field: str, label: str) -> str:
    v = " ".join(v.split())
    if not v:
        raise ApiException("validation_error", f"{label}: заполните поле.", field=field)
    return v


def _tz(v: str) -> str:
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError):
        raise ApiException("validation_error", "Неизвестный часовой пояс: нужно имя IANA, например Asia/Almaty.",
                           field="timezone")
    return v


def has_data(conn: Connection, company_id: str) -> bool:
    q = select(or_(exists().where(m.sale_row.c.company_id == company_id),
                   exists().where(m.money_row.c.company_id == company_id)))
    return bool(conn.execute(q).scalar())


@router.post("/company", status_code=201)
def create_company(*, b: dict = Depends(json_body("CompanyCreate")), user: CurrentUser = Depends(current_user),
                   conn: Db):
    if conn.execute(select(m.company.c.company_id).where(m.company.c.owner_user_id == user.user_id)).first():
        raise ApiException("company_exists", "Компания уже создана: в MVP одна компания на пользователя.")
    vals = {"owner_user_id": user.user_id, "name": _text(b["name"], "name", "Название"),
            "industry": _text(b["industry"], "industry", "Отрасль"), "currency": b["currency"],
            "timezone": _tz(b.get("timezone", "Asia/Almaty"))}
    if "opening_balance" in b:
        vals["opening_balance"] = Decimal(str(b["opening_balance"])).quantize(Decimal("0.01"))
        vals["opening_balance_date"] = b["opening_balance_date"]
    try:
        with conn.begin_nested():
            row = conn.execute(insert(m.company).values(**vals).returning(m.company)).mappings().one()
    except IntegrityError:
        raise ApiException("company_exists", "Компания уже создана: в MVP одна компания на пользователя.")
    return company_body(row)


@router.get("/company")
def get_company(cc: CurrentCompany = Depends(current_company)):
    return company_body(cc.row)


@router.patch("/company")
def update_company(*, b: dict = Depends(json_body("CompanyUpdate")), cc: CurrentCompany = Depends(current_company),
                   conn: Db):
    c = cc.row
    vals: dict = {}
    if "currency" in b and b["currency"] != c["currency"]:
        if has_data(conn, cc.company_id):
            raise ApiException("currency_locked", "Валюту нельзя изменить после загрузки данных: суммы уже записаны "
                               "в прежней валюте.", field="currency")
        vals["currency"] = b["currency"]
    if "name" in b:
        vals["name"] = _text(b["name"], "name", "Название")
    if "industry" in b:
        vals["industry"] = _text(b["industry"], "industry", "Отрасль")
    if "timezone" in b:
        vals["timezone"] = _tz(b["timezone"])
    balance_changed = False
    if "opening_balance" in b or "opening_balance_date" in b:
        amount, date = b.get("opening_balance"), b.get("opening_balance_date")
        if (amount is None) != (date is None):
            raise ApiException("validation_error", "Начальный остаток и дату нужно указать вместе или очистить оба поля.",
                               field="opening_balance" if amount is None else "opening_balance_date")
        new_amount = None if amount is None else Decimal(str(amount)).quantize(Decimal("0.01"))
        new_date = None if date is None else dt.date.fromisoformat(date)
        old_amount = None if c["opening_balance"] is None else Decimal(c["opening_balance"])
        if (new_amount, new_date) != (old_amount, c["opening_balance_date"]):
            vals["opening_balance"], vals["opening_balance_date"] = new_amount, new_date
            balance_changed = True
    if vals:
        row = conn.execute(update(m.company).where(m.company.c.company_id == cc.company_id).values(**vals)
                           .returning(m.company)).mappings().one()
    else:
        row = c
    if {"name", "industry", "currency"} & set(vals):
        profile_svc.refresh_template_card(conn, dict(row))
        pipeline.recompute(conn, cc.company_id, pipeline.PROFILE)
    if balance_changed:
        pipeline.recompute(conn, cc.company_id, pipeline.DATA)
    return company_body(row)
