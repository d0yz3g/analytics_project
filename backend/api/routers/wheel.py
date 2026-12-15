"""Колесо (Ч17) и ТРИЗ (Ч18 + Ч19): GET /wheel/snapshots, /latest, /{snapshot_id}, /{snapshot_id}/triz.

ТРИЗ-гипотезы считаются лениво при первом запросе снимка: backend.triz.build_hypotheses(snapshot, history)
→ backend.llm.triz_idea для каждой гипотезы → triz_hypothesis. При изменении снимка пересчёт удаляет его гипотезы.
Снимок без гипотез → 200 [] (раздел 11); такой снимок пересчитывается при каждом запросе (Ч18 без модели — быстро).
"""
from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import Connection, insert, select

from backend.wheel import BLOCKS

from ..db import models as m
from ..deps import CurrentCompany, current_company, Db, iso
from ..errors import ApiException
from ..integrations import llm
from ..services import data_svc, pipeline

router = APIRouter()
ws, wa, th = m.wheel_snapshot, m.wheel_axis, m.triz_hypothesis
_BLOCK_ORDER = {b: i for i, b in enumerate(BLOCKS)}


def _score(x):
    return None if x is None else float(Decimal(x))


def _ordered(rows) -> list:
    full = sorted([r for r in rows if r["kind"] == "full"], key=lambda r: r["period"], reverse=True)
    return full + [r for r in rows if r["kind"] == "preliminary"]


def _snapshots(conn: Connection, cid: str) -> list:
    return _ordered(conn.execute(select(ws).where(ws.c.company_id == cid)).mappings().all())


def snapshot_body(conn: Connection, r) -> dict:
    axes = conn.execute(select(wa).where(wa.c.snapshot_id == r["snapshot_id"])).mappings().all()
    axes = sorted(axes, key=lambda a: _BLOCK_ORDER[a["block"]])
    return {"snapshot_id": str(r["snapshot_id"]), "company_id": str(r["company_id"]), "period": r["period"],
            "kind": r["kind"], "profile_version": r["profile_version"], "created_at": iso(r["created_at"]),
            "axes": [{"block": a["block"], "score": _score(a["score"]), "source": a["source"],
                      "data_score": _score(a["data_score"]), "profile_score": _score(a["profile_score"]),
                      "drivers": a["drivers"], "mismatch": a["mismatch"], "none_reason_ru": a["none_reason_ru"]}
                     for a in axes]}


def _find(conn: Connection, cid: str, snapshot_id: str):
    try:
        uuid.UUID(snapshot_id)
    except ValueError:
        return None
    return conn.execute(select(ws).where(ws.c.snapshot_id == snapshot_id, ws.c.company_id == cid)).mappings().first()


@router.get("/wheel/snapshots")
def list_(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    return [{"snapshot_id": str(r["snapshot_id"]), "kind": r["kind"], "period": r["period"],
             "created_at": iso(r["created_at"])} for r in _snapshots(conn, cc.company_id)]


@router.get("/wheel/snapshots/latest")
def latest(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    snaps = _snapshots(conn, cc.company_id)
    if not snaps:
        raise ApiException("not_found", "Колесо ещё не построено: заполните анкету.")
    return snapshot_body(conn, snaps[0])


@router.get("/wheel/snapshots/{snapshot_id}")
def get(*, snapshot_id: str, cc: CurrentCompany = Depends(current_company), conn: Db):
    r = _find(conn, cc.company_id, snapshot_id)
    if r is None:
        raise ApiException("not_found", "Снимок не найден.")
    return snapshot_body(conn, r)


def triz_body(r) -> dict:
    return {"id": str(r["triz_id"]), "snapshot_id": str(r["snapshot_id"]), "pair_code": r["pair_code"],
            "axes": [r["axis_a"], r["axis_b"]], "contradiction_ru": r["contradiction_ru"], "principles": r["principles"],
            "idea_ru": r["idea_ru"], "check_ru": r["check_ru"], "confidence": r["confidence"],
            "llm_used_fallback": r["llm_used_fallback"], "llm_numbers_verified": r["llm_numbers_verified"],
            "created_at": iso(r["created_at"])}


@router.get("/wheel/snapshots/{snapshot_id}/triz")
def triz(*, snapshot_id: str, cc: CurrentCompany = Depends(current_company), conn: Db):
    r = _find(conn, cc.company_id, snapshot_id)
    if r is None:
        raise ApiException("not_found", "Снимок не найден.")
    rows = conn.execute(select(th).where(th.c.snapshot_id == r["snapshot_id"]).order_by(th.c.created_at, th.c.triz_id)).mappings().all()
    if rows:
        return [triz_body(x) for x in rows]
    pipeline.lock_company(conn, cc.company_id)
    snap = snapshot_body(conn, r)
    history = [snapshot_body(conn, x) for x in _snapshots(conn, cc.company_id) if x["kind"] == "full"]
    profile = data_svc.profile_version(conn, cc.row, snap["profile_version"])
    for i, (h, lg) in enumerate(llm.triz(snap, history, profile)):
        llm.log_call(conn, cc.company_id, "triz", lg)
        # порядок Ч18 (сила противоречия) сохраняется сдвигом created_at на i мкс [допущение]: в ответе время
        # с точностью до миллисекунд одинаково и равно времени снимка
        ts = r["created_at"] + dt.timedelta(microseconds=i)
        conn.execute(insert(th).values(
            triz_id=h["id"], snapshot_id=h["snapshot_id"], pair_code=h["pair_code"], axis_a=h["axes"][0],
            axis_b=h["axes"][1], contradiction_ru=h["contradiction_ru"], principles=h["principles"], idea_ru=h["idea_ru"],
            check_ru=h["check_ru"], confidence=h["confidence"], llm_used_fallback=h["llm_used_fallback"],
            llm_numbers_verified=h["llm_numbers_verified"], created_at=ts))
    rows = conn.execute(select(th).where(th.c.snapshot_id == r["snapshot_id"]).order_by(th.c.created_at, th.c.triz_id)).mappings().all()
    return [triz_body(x) for x in rows]
