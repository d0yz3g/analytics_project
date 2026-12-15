"""Диагностика (Ч8) и отчёт (Ч9): POST /diagnoses, GET /diagnoses, GET /diagnoses/{id}, GET /diagnoses/{id}/report."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from sqlalchemy import select

from backend.reporting import ReportError

from ..body import json_body
from ..db import models as m
from ..deps import CurrentCompany, current_company, Db
from ..errors import ApiException
from ..integrations import llm
from ..services import data_svc, diagnosis_svc as ds, pipeline

router = APIRouter()
log = logging.getLogger("pulse.report")


@router.post("/diagnoses", status_code=201)
def create(*, b: dict = Depends(json_body("DiagnosisRequest")), cc: CurrentCompany = Depends(current_company),
           conn: Db):
    """Считается синхронно; под блокировкой компании, чтобы не пересечься с пересчётом."""
    pipeline.lock_company(conn, cc.company_id)
    return ds.create_manual(conn, cc.row, b)


@router.get("/diagnoses")
def list_(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    d = m.diagnosis
    rows = conn.execute(select(d).where(d.c.company_id == cc.company_id).order_by(d.c.created_at.desc())).mappings()
    return [ds.summary(r) for r in rows]


@router.get("/diagnoses/{diagnosis_id}")
def get(*, diagnosis_id: str, cc: CurrentCompany = Depends(current_company), conn: Db):
    r = ds.get(conn, cc.company_id, diagnosis_id)
    if r is None:
        raise ApiException("not_found", "Диагностика не найдена. Запустите её заново.")
    return ds.to_contract(r)


@router.get("/diagnoses/{diagnosis_id}/report")
def report(*, diagnosis_id: str, cc: CurrentCompany = Depends(current_company), conn: Db):
    """Report Ч9 строится по запросу и не хранится; ошибка сверки чисел → 500 internal_error (раздел 11)."""
    r = ds.get(conn, cc.company_id, diagnosis_id)
    if r is None:
        raise ApiException("not_found", "Диагностика не найдена. Запустите её заново.")
    diag = ds.to_contract(r)
    profile = data_svc.profile_version(conn, cc.row, diag["profile_version"])
    try:
        return llm.report(diag, cc.row["currency"], profile)
    except ReportError as e:
        log.error("отчёт %s не построен: %s", diagnosis_id, e)
        raise ApiException("internal_error", "Отчёт не построен: числа текста не сошлись со сверкой. Повторите позже.")
