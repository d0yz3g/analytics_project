"""Мониторинг (Ч7): GET /indicators/registry, GET /indicators, GET /forecast?key=, GET /anomalies,
POST /anomalies/{anomaly_id}/seen. Данные считаются при пересчёте (services/pipeline.py) и читаются из БД."""
from __future__ import annotations

import datetime as dt
import json
import uuid
from decimal import Decimal
from functools import lru_cache

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, update

from ..config import get_settings
from ..db import models as m
from ..deps import CurrentCompany, current_company, Db, iso
from ..errors import ApiException

router = APIRouter()


@lru_cache(maxsize=1)
def registry_items() -> tuple[list[dict], dict[str, int]]:
    reg = json.loads((get_settings().contracts_dir / "registries" / "indicator_registry.json").read_text(encoding="utf-8"))
    items = reg["items"]
    return items, {i["key"]: n for n, i in enumerate(items)}


def _num(x):
    return None if x is None else float(Decimal(x))


@router.get("/indicators/registry")
def indicators_registry(cc: CurrentCompany = Depends(current_company)):
    return registry_items()[0]


@router.get("/indicators")
def indicators(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    order = registry_items()[1]
    t = m.indicator
    rows = conn.execute(select(t).where(t.c.company_id == cc.company_id)).mappings().all()
    out = [{"key": r["key"], "period": r["period"], "value": _num(r["value"]), "prev_value": _num(r["prev_value"]),
            "change_abs": _num(r["change_abs"]), "change_pct": _num(r["change_pct"]), "yoy_value": _num(r["yoy_value"]),
            "yoy_change_pct": _num(r["yoy_change_pct"]), "period_complete": r["period_complete"]} for r in rows]
    return sorted(out, key=lambda x: (x["period"], order.get(x["key"], 99)))


@router.get("/forecast")
def forecast(*, request: Request, cc: CurrentCompany = Depends(current_company), conn: Db):
    key = request.query_params.get("key")
    if not key:
        raise ApiException("validation_error", "Укажите показатель: GET /forecast?key=<ключ показателя>.", field="key")
    if key not in registry_items()[1]:
        raise ApiException("validation_error", "Неизвестный показатель.", field="key")
    r = conn.execute(select(m.forecast.c.body).where(m.forecast.c.company_id == cc.company_id,
                                                     m.forecast.c.key == key)).scalar_one_or_none()
    if r is None:
        raise ApiException("not_enough_data", "Для прогноза нужно не меньше 6 полных месяцев этого показателя.")
    return r


def anomaly_body(r) -> dict:
    out = {"anomaly_id": str(r["anomaly_id"]), "indicator_key": r["indicator_key"], "period": r["period"],
           "direction": r["direction"], "severity": r["severity"], "expected_low": _num(r["expected_low"]),
           "expected_high": _num(r["expected_high"]), "actual": _num(r["actual"]),
           "detected_at": iso(r["detected_at"]), "seen_at": iso(r["seen_at"])}
    if r["expected"] is not None:
        out["expected"] = _num(r["expected"])
    return out


@router.get("/anomalies")
def anomalies(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    """Новые месяцы сверху; внутри месяца — порядок реестра показателей."""
    order = registry_items()[1]
    rows = conn.execute(select(m.anomaly).where(m.anomaly.c.company_id == cc.company_id)).mappings().all()
    rows = sorted(rows, key=lambda r: order.get(r["indicator_key"], 99))
    rows = sorted(rows, key=lambda r: r["period"], reverse=True)
    return [anomaly_body(r) for r in rows]


@router.post("/anomalies/{anomaly_id}/seen", status_code=204)
def anomaly_seen(*, anomaly_id: str, cc: CurrentCompany = Depends(current_company), conn: Db):
    try:
        uuid.UUID(anomaly_id)
    except ValueError:
        raise ApiException("not_found", "Отклонение не найдено.")
    a = m.anomaly
    row = conn.execute(select(a.c.seen_at).where(a.c.anomaly_id == anomaly_id, a.c.company_id == cc.company_id)).first()
    if row is None:
        raise ApiException("not_found", "Отклонение не найдено.")
    if row.seen_at is None:
        conn.execute(update(a).where(a.c.anomaly_id == anomaly_id).values(seen_at=dt.datetime.now(dt.timezone.utc)))
    return Response(status_code=204)
