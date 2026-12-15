"""Профиль: GET /profile, PUT /profile/answers, POST /profile/card/generate, PUT /profile/card,
GET /profile/versions, GET /profile/versions/{version} (Ч5, R13; карточка — Ч19 propose_card)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import Connection

from ..body import json_body
from ..deps import CurrentCompany, current_company, Db
from ..errors import ApiException
from ..integrations import llm
from ..services import pipeline, profile_svc as ps

router = APIRouter()


def _current(conn: Connection, cc: CurrentCompany) -> dict:
    row = ps.latest_row(conn, cc.company_id)
    if row is None:
        raise ApiException("not_found", "Профиль ещё не начат.")
    return ps.to_contract(row, cc.row)


@router.get("/profile")
def get_profile(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    return _current(conn, cc)


@router.put("/profile/answers")
def put_answers(*, b: dict = Depends(json_body("ProfileAnswersUpdate")), cc: CurrentCompany = Depends(current_company),
                conn: Db):
    if ps.put_answers(conn, cc.row, b["answers"]):
        pipeline.recompute(conn, cc.company_id, pipeline.PROFILE)
    return _current(conn, cc)


@router.post("/profile/card/generate")
def generate_card(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    row = ps.latest_row(conn, cc.company_id)
    if row is None or not ps.is_complete(dict(row["answers"] or {})):
        raise ApiException("profile_incomplete", "Сначала ответьте на все 9 вопросов анкеты.")
    card, lg = llm.propose_card(ps.to_contract(row, cc.row))
    llm.log_call(conn, cc.company_id, "card", lg)
    return card


@router.put("/profile/card")
def put_card(*, b: dict = Depends(json_body("ProfileCardUpdate")), cc: CurrentCompany = Depends(current_company),
             conn: Db):
    if ps.put_card(conn, cc.row, b["card_text"], b["card_source"]):
        pipeline.recompute(conn, cc.company_id, pipeline.PROFILE)
    return _current(conn, cc)


@router.get("/profile/versions")
def list_versions(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    return ps.versions(conn, cc.company_id)


@router.get("/profile/versions/{version}")
def get_version(*, version: str, cc: CurrentCompany = Depends(current_company), conn: Db):
    row = ps.get_version(conn, cc.company_id, int(version)) if version.isdigit() and len(version) < 9 else None
    if row is None:
        raise ApiException("not_found", "Такой версии профиля нет.")
    return ps.to_contract(row, cc.row)
