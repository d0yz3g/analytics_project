"""Блок 4: пересчёт, отклонения (anomaly_id из БД), прогноз, колесо, ТРИЗ, диагностика, отчёт.

Компания — набор Ч4 agency (самый быстрый: 430 + 672 строки), загружается один раз на модуль.
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import text

from backend.api.services.diagnosis_svc import auto_candidates

from .conftest import ContractClient, new_email
from .test_integration_ch4 import SETS, _file
from .test_uploads import poll

UNKNOWN = "00000000-0000-4000-8000-0000000000ff"


@pytest.fixture(scope="module")
def agency(app):
    c = ContractClient(app)
    c.post("/auth/register", json={"email": new_email(), "password": "test-pass-123"})
    root = SETS / "agency"
    comp = json.loads((root / "company.json").read_text(encoding="utf-8"))
    c.post("/company", json={k: comp[k] for k in ("name", "industry", "currency", "opening_balance", "opening_balance_date")})
    # колесо без профиля не строится
    assert c.get("/wheel/snapshots").json() == []
    assert c.get("/wheel/snapshots/latest").status_code == 404
    up = {}
    for name in ("sales_all.csv", "money_all.csv"):
        kind = name.split("_")[0]
        mp = c.post("/uploads/preview", files=_file(root / "upload" / name), data={"kind": kind}).json()["suggested_mapping"]
        r = c.post("/uploads", files=_file(root / "upload" / name), data={"column_mapping": json.dumps(mp, ensure_ascii=False)})
        up[kind] = poll(c, r.json()["upload_id"])
    c.put("/category-map", json={"entries": json.loads((root / "category_map.json").read_text(encoding="utf-8"))})
    yield c, up
    assert c.violations == [], c.violations[:5]


def test_indicators_anomalies_forecast(agency):
    c, _ = agency
    inds = c.get("/indicators").json()
    assert [(i["period"]) for i in inds] == sorted(i["period"] for i in inds)
    reg = c.get("/indicators/registry").json()
    assert len(reg) == 29
    an = c.get("/anomalies").json()
    assert an and all(a["anomaly_id"] and a["detected_at"] and a["seen_at"] is None for a in an)
    assert [a["period"] for a in an] == sorted((a["period"] for a in an), reverse=True)
    f = c.get("/forecast?key=revenue").json()
    assert f["key"] == "revenue" and all(p["low"] <= p["value"] <= p["high"] for p in f["points"])
    for q, field in (("", "key"), ("?key=nope", "key")):
        r = c.get(f"/forecast{q}")
        assert r.status_code == 422 and r.json()["error"]["details"]["field"] == field
    # просмотр отклонения
    a = an[0]
    assert c.post(f"/anomalies/{a['anomaly_id']}/seen").status_code == 204
    seen = next(x for x in c.get("/anomalies").json() if x["anomaly_id"] == a["anomaly_id"])["seen_at"]
    assert seen and c.post(f"/anomalies/{a['anomaly_id']}/seen").status_code == 204
    assert next(x for x in c.get("/anomalies").json() if x["anomaly_id"] == a["anomaly_id"])["seen_at"] == seen
    for bad in (UNKNOWN, "x"):
        assert c.post(f"/anomalies/{bad}/seen").status_code == 404


def test_recompute_keeps_anomaly_ids_and_seen(agency, engine):
    c, _ = agency
    before = {(a["indicator_key"], a["period"]): a for a in c.get("/anomalies").json()}
    diags_before = c.get("/diagnoses").json()
    seen_id = next(a for a in before.values() if a["seen_at"])["anomaly_id"] if any(a["seen_at"] for a in before.values()) else None
    # пересчёт без изменения данных: остаток туда и обратно
    comp = c.get("/company").json()
    c.patch("/company", json={"opening_balance": comp["opening_balance"] + 1})
    c.patch("/company", json={"opening_balance": comp["opening_balance"]})
    after = {(a["indicator_key"], a["period"]): a for a in c.get("/anomalies").json()}
    assert set(after) == set(before)
    for k in before:
        assert after[k]["anomaly_id"] == before[k]["anomaly_id"] and after[k]["detected_at"] == before[k]["detected_at"]
    if seen_id:
        assert next(a for a in after.values() if a["anomaly_id"] == seen_id)["seen_at"]
    # авто-диагностики при неизменных данных не переписываются и не дублируются
    assert c.get("/diagnoses").json() == diags_before
    with engine.connect() as conn:
        n = conn.execute(text("SELECT count(*) FROM diagnosis")).scalar_one()
    assert n >= len(diags_before)


def test_auto_diagnoses_rules(agency):
    c, _ = agency
    inds = c.get("/indicators").json()
    window = sorted({i["period"] for i in inds if i["period_complete"]})[-12:]
    ds = c.get("/diagnoses").json()
    autos = [d for d in ds if d["trigger"] == "auto"]
    assert autos, "у agency есть тревоги medium/high за последние 12 месяцев"
    an = {a["anomaly_id"]: a for a in c.get("/anomalies").json()}
    reg = {r["key"]: r["better"] for r in c.get("/indicators/registry").json()}
    for s in autos:
        d = c.get(f"/diagnoses/{s['diagnosis_id']}").json()
        assert d["period"] in window and d["profile_version"] is None
        # у agency 33 полных месяца: база «год назад» (решение координатора 2026-12-13)
        assert d["baseline_kind"] == "same_period_last_year" and d["baseline_period"] == f"{int(d['period'][:4]) - 1}{d['period'][4:]}"
        a = an[d["anomaly_id"]]
        assert a["period"] == d["period"] and a["severity"] in ("medium", "high")
        assert reg[a["indicator_key"]] is not None and a["direction"] != reg[a["indicator_key"]]   # R20: тревога
        assert s["decomposition_target"] == d["decomposition_target"]
    assert len({(d["problem_type"], d["period"]) for d in autos}) == len(autos)
    assert [d["created_at"] for d in ds] == sorted((d["created_at"] for d in ds), reverse=True)


def test_auto_baseline_unit():
    from backend.api.services.diagnosis_svc import auto_baseline
    months = lambda n: [f"{2025 + (i // 12)}-{i % 12 + 1:02d}" for i in range(n)]
    assert auto_baseline("2025-12", months(12)) == "prev_period"                 # 12 месяцев — мало
    assert auto_baseline("2026-01", months(13)) == "same_period_last_year"       # 13 — год назад есть
    assert auto_baseline("2025-12", months(13)) == "prev_period"                 # ранний месяц окна: года назад нет
    assert auto_baseline("2026-09", months(33)) == "same_period_last_year"


def test_auto_candidates_unit():
    better = {"revenue": "up", "units_sold": None, "opex": "down", "sales_count": "up"}
    an = [
        {"anomaly_id": "a1", "indicator_key": "revenue", "period": "2026-09", "direction": "down", "severity": "medium"},
        {"anomaly_id": "a2", "indicator_key": "sales_count", "period": "2026-09", "direction": "down", "severity": "high"},
        {"anomaly_id": "a3", "indicator_key": "units_sold", "period": "2026-08", "direction": "down", "severity": "high"},
        {"anomaly_id": "a4", "indicator_key": "opex", "period": "2026-08", "direction": "down", "severity": "high"},
        {"anomaly_id": "a5", "indicator_key": "revenue", "period": "2026-07", "direction": "down", "severity": "low"},
        {"anomaly_id": "a6", "indicator_key": "revenue", "period": "2024-01", "direction": "down", "severity": "high"},
        {"anomaly_id": "a7", "indicator_key": "opex", "period": "2026-06", "direction": "up", "severity": "medium"},
    ]
    periods = [f"{y}-{m:02d}" for y in (2024, 2025, 2026) for m in range(1, 13)][:33]   # до 2026-09
    got = auto_candidates(an, periods, better)
    assert [(c["anomaly_id"], c["_problem_type"]) for c in got] == [("a7", "cost_growth"), ("a2", "sales_drop")]


def test_manual_diagnosis_errors_and_report(agency, engine):
    c, _ = agency
    an = c.get("/anomalies").json()
    a = an[0]
    other = next(x for x in an if x["period"] != a["period"])
    n = len(c.get("/diagnoses").json())
    r = c.post("/diagnoses", json={"problem_type": "sales_drop", "period": a["period"], "anomaly_id": UNKNOWN})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "anomaly_id"
    r = c.post("/diagnoses", json={"problem_type": "sales_drop", "period": other["period"], "anomaly_id": a["anomaly_id"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert r.json()["error"]["details"]["field"] == "period"
    assert len(c.get("/diagnoses").json()) == n                                      # запись не создана
    r = c.post("/diagnoses", json={"problem_type": "sales_drop", "period": "2023-01"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_enough_data"
    r = c.post("/diagnoses", json={"problem_type": "boom", "period": "2026-09"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "problem_type"
    d = c.post("/diagnoses", json={"problem_type": "cash_gap", "period": "2026-09", "baseline_kind": "same_period_last_year",
                                   "use_profile": False}).json()
    assert d["trigger"] == "manual" and d["anomaly_id"] is None and d["profile_version"] is None
    assert d["summary_ru"] and d["llm_used_fallback"] is True
    assert c.get(f"/diagnoses/{d['diagnosis_id']}").json() == d
    s = c.get("/diagnoses").json()[0]
    assert s["diagnosis_id"] == d["diagnosis_id"] and s["decomposition_target"] == d["decomposition_target"]
    rep = c.get(f"/diagnoses/{d['diagnosis_id']}/report").json()
    assert rep["verification"]["ok"] and rep["currency"] == "KZT" and rep["generator"]["mode"] == "template"
    for bad in (UNKNOWN, "x"):
        assert c.get(f"/diagnoses/{bad}").status_code == 404
        assert c.get(f"/diagnoses/{bad}/report").status_code == 404
    with engine.connect() as conn:
        tasks = dict(conn.execute(text("SELECT task, count(*) FROM llm_call_log GROUP BY task")).all())
    assert tasks.get("report", 0) >= 1


def test_wheel_profile_and_triz(agency, engine):
    c, _ = agency
    assert c.get("/wheel/snapshots").json() == []                                   # профиля ещё нет
    prof = json.loads((SETS / "agency" / "profile.json").read_text(encoding="utf-8"))
    c.put("/profile/answers", json={"answers": prof["answers"]})
    wl = c.get("/wheel/snapshots").json()
    full = [s for s in wl if s["kind"] == "full"]
    assert wl[-1]["kind"] == "preliminary" and full and [s["period"] for s in full] == sorted((s["period"] for s in full), reverse=True)
    latest = c.get("/wheel/snapshots/latest").json()
    assert latest["snapshot_id"] == full[0]["snapshot_id"] and latest["profile_version"] == 1
    assert [a["block"] for a in latest["axes"]][0] == "customer_segments" and len(latest["axes"]) == 9
    assert c.get(f"/wheel/snapshots/{wl[-1]['snapshot_id']}").json()["period"] is None
    # ТРИЗ: лениво, сохраняются; снимок без гипотез — 200 []; неизвестный — 404
    total = 0
    for s in wl:
        t = c.get(f"/wheel/snapshots/{s['snapshot_id']}/triz")
        assert t.status_code == 200
        total += len(t.json())
        for h in t.json():
            assert h["snapshot_id"] == s["snapshot_id"] and h["llm_used_fallback"] is True and h["llm_numbers_verified"] is True
    assert total > 0, "у agency по колесу есть противоречия"
    assert c.get(f"/wheel/snapshots/{UNKNOWN}/triz").status_code == 404
    assert c.get(f"/wheel/snapshots/{UNKNOWN}").status_code == 404
    # новая версия профиля → новые снимки (uuid5 Ч17 зависит от версии), ТРИЗ старых снимков удалены
    c.put("/profile/answers", json={"answers": {"q08_supplier_dependency": "one"}})
    wl2 = c.get("/wheel/snapshots").json()
    assert len(wl2) == len(wl) and not ({s["snapshot_id"] for s in wl} & {s["snapshot_id"] for s in wl2})
    assert c.get("/wheel/snapshots/latest").json()["profile_version"] == 2
    with engine.connect() as conn:
        left = conn.execute(text("SELECT count(*) FROM triz_hypothesis WHERE snapshot_id = ANY(:ids)"),
                            {"ids": [s["snapshot_id"] for s in wl]}).scalar_one()
    assert left == 0


def test_delete_upload_recomputes(agency):
    c, up = agency
    assert c.delete(f"/uploads/{up['sales']['upload_id']}").status_code == 204
    inds = c.get("/indicators").json()
    assert not any(i["key"] == "revenue" and i["value"] != 0 for i in inds)
    assert c.get("/data/coverage").json()["sales"] is None
    assert c.delete(f"/uploads/{up['money']['upload_id']}").status_code == 204
    assert c.get("/indicators").json() == [] and c.get("/anomalies").json() == []
    assert c.get("/forecast?key=revenue").json()["error"]["code"] == "not_enough_data"
    wl = c.get("/wheel/snapshots").json()
    assert [s["kind"] for s in wl] == ["preliminary"]
    # диагностики остаются как история; ссылки на исчезнувшие отклонения обнулены (FK ON DELETE SET NULL)
    for s in c.get("/diagnoses").json():
        assert c.get(f"/diagnoses/{s['diagnosis_id']}").json()["anomaly_id"] is None
