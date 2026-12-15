"""Пересчёт компании (блок 4): показатели → отклонения → прогноз → колесо → авто-диагностика.

Вызывается внутри транзакции изменения данных (загрузка done, удаление загрузки, карта категорий, остаток) —
reason = DATA — и после смены профиля — reason = PROFILE (только колесо). Всё под advisory-lock компании.

* indicator, forecast — производные данные, заменяются целиком.
* anomaly — upsert по (company_id, indicator_key, period): anomaly_id, detected_at и seen_at сохраняются у
  отклонений, которые остались; исчезнувшие удаляются (diagnosis.anomaly_id → NULL по FK). anomaly_id даёт БД.
* wheel_snapshot — снимок с тем же snapshot_id (uuid5 Ч17: компания, вид, период, версия профиля, правила) и
  теми же осями не трогается (ТРИЗ-гипотезы сохраняются); изменившийся — оси заменяются, ТРИЗ удаляются;
  лишние снимки удаляются. Без профиля снимков нет (profile_version NOT NULL).
* ТРИЗ (Ч18 → Ч19) считается лениво при первом GET …/triz снимка (routers/wheel.py).
* авто-диагностика — services/diagnosis_svc.run_auto.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from functools import lru_cache

from sqlalchemy import Connection, delete, insert, select, text, update

from backend.monitoring import run_monitoring
from backend.wheel import build_history, build_preliminary

from ..config import get_settings
from ..db import models as m
from . import data_svc, diagnosis_svc

log = logging.getLogger("pulse.pipeline")

DATA, PROFILE = "data", "profile"
AXIS_FIELDS = ("score", "source", "data_score", "profile_score", "drivers", "mismatch", "none_reason_ru")


def lock_company(conn: Connection, company_id: str) -> None:
    """Пересчёт и вставка строк одной компании идут по очереди (advisory-lock до конца транзакции)."""
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:c, 12))"), {"c": str(company_id)})


@lru_cache(maxsize=1)
def better_map() -> dict[str, str | None]:
    reg = json.loads((get_settings().contracts_dir / "registries" / "indicator_registry.json").read_text(encoding="utf-8"))
    return {i["key"]: i.get("better") for i in reg["items"]}


def _company(conn: Connection, company_id: str) -> dict:
    return dict(conn.execute(select(m.company).where(m.company.c.company_id == company_id)).mappings().one())


def recompute(conn: Connection, company_id: str, reason: str = DATA) -> dict:
    lock_company(conn, company_id)
    company = _company(conn, company_id)
    sales, money = data_svc.load_rows(conn, company_id)
    stats: dict = {"reason": reason}
    complete: list[str] = []
    anomalies: list[dict] = []
    if reason == DATA:
        anomalies, complete = _monitoring(conn, company, sales, money, stats)
    _wheel(conn, company, sales, money, stats)
    if reason == DATA and anomalies:
        stats["auto_diagnoses"] = len(diagnosis_svc.run_auto(conn, company, anomalies, complete, better_map(), sales, money))
    log.info("пересчёт %s: %s", company_id, stats)
    return stats


# ---------------------------------------------------------------- мониторинг (Ч7)

def _monitoring(conn: Connection, company: dict, sales, money, stats: dict) -> tuple[list[dict], list[str]]:
    cid = str(company["company_id"])
    conn.execute(delete(m.indicator).where(m.indicator.c.company_id == cid))
    conn.execute(delete(m.forecast).where(m.forecast.c.company_id == cid))
    if sales.empty and money.empty:
        conn.execute(delete(m.anomaly).where(m.anomaly.c.company_id == cid))
        stats.update(indicators=0, anomalies=0, forecasts=0)
        return [], []
    res = run_monitoring(sales, money, data_svc.company_input(company))
    now = dt.datetime.now(dt.timezone.utc)
    if res.indicators:
        conn.execute(insert(m.indicator), [{**i, "company_id": cid, "computed_at": now} for i in res.indicators])
    if res.forecasts:
        conn.execute(insert(m.forecast), [{"company_id": cid, "key": f["key"], "body": f, "computed_at": now}
                                          for f in res.forecasts])
    complete = sorted({i["period"] for i in res.indicators if i["period_complete"]})
    anomalies = _upsert_anomalies(conn, cid, res.anomalies, now)
    stats.update(indicators=len(res.indicators), anomalies=len(anomalies), forecasts=len(res.forecasts))
    return anomalies, complete


def _upsert_anomalies(conn: Connection, cid: str, found: list[dict], now) -> list[dict]:
    a = m.anomaly
    old = {(r["indicator_key"], r["period"]): r for r in conn.execute(select(a).where(a.c.company_id == cid)).mappings()}
    keep = set()
    out = []
    for x in found:
        k = (x["indicator_key"], x["period"])
        vals = {f: x.get(f) for f in ("direction", "severity", "expected_low", "expected_high", "actual", "expected")}
        if k in old:
            aid = str(old[k]["anomaly_id"])
            conn.execute(update(a).where(a.c.anomaly_id == aid).values(**vals))
        else:
            aid = str(conn.execute(insert(a).values(company_id=cid, indicator_key=k[0], period=k[1], detected_at=now, **vals)
                                   .returning(a.c.anomaly_id)).scalar_one())
        keep.add(k)
        out.append({**x, "anomaly_id": aid})
    gone = [str(r["anomaly_id"]) for k, r in old.items() if k not in keep]
    if gone:
        conn.execute(delete(a).where(a.c.anomaly_id.in_(gone)))
    return out


# ---------------------------------------------------------------- колесо (Ч17)

def _wheel(conn: Connection, company: dict, sales, money, stats: dict) -> None:
    cid = str(company["company_id"])
    profile = data_svc.current_profile(conn, company)
    if profile is None:
        conn.execute(delete(m.wheel_snapshot).where(m.wheel_snapshot.c.company_id == cid))
        stats["snapshots"] = 0
        return
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    snaps = [build_preliminary(profile, created_at=now)]
    if not (sales.empty and money.empty):
        snaps += build_history(sales, money, data_svc.company_input(company), profile,
                               data_svc.category_map(conn, cid), created_at=now)
    ws, wa = m.wheel_snapshot, m.wheel_axis
    old = {str(r["snapshot_id"]): r for r in conn.execute(select(ws).where(ws.c.company_id == cid)).mappings()}
    old_axes: dict[str, dict] = {}
    if old:
        for r in conn.execute(select(wa).where(wa.c.snapshot_id.in_(list(old)))).mappings():
            old_axes.setdefault(str(r["snapshot_id"]), {})[r["block"]] = {f: _norm(r[f]) for f in AXIS_FIELDS}
    new_ids = {s["snapshot_id"] for s in snaps}
    stale = [sid for sid in old if sid not in new_ids]
    if stale:
        conn.execute(delete(ws).where(ws.c.snapshot_id.in_(stale)))
    changed = 0
    for s in snaps:
        sid = s["snapshot_id"]
        axes = {ax["block"]: {f: _norm(ax[f]) for f in AXIS_FIELDS} for ax in s["axes"]}
        if sid in old and old_axes.get(sid) == axes:
            continue
        changed += 1
        if sid in old:
            conn.execute(delete(wa).where(wa.c.snapshot_id == sid))
            conn.execute(delete(m.triz_hypothesis).where(m.triz_hypothesis.c.snapshot_id == sid))
        else:
            conn.execute(insert(ws).values(snapshot_id=sid, company_id=cid, period=s["period"], kind=s["kind"],
                                           profile_version=s["profile_version"], created_at=s["created_at"]))
        conn.execute(insert(wa), [{"snapshot_id": sid, "kind": s["kind"], "block": ax["block"],
                                   **{f: ax[f] for f in AXIS_FIELDS}} for ax in s["axes"]])
    stats.update(snapshots=len(snaps), snapshots_changed=changed, snapshots_removed=len(stale))


def _norm(v):
    """Сравнение осей «как в БД»: баллы numeric(4,2) → float с 2 знаками."""
    from decimal import Decimal
    if isinstance(v, Decimal):
        return round(float(v), 2)
    if isinstance(v, float):
        return round(v, 2)
    return v
