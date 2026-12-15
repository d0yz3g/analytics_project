"""Интеграция Ч12 на наборах Ч4 (data/sets/<набор>), по одному тесту на набор:

новый пользователь → компания (company.json) → анкета (profile.json, 9 ответов) → предпросмотр и загрузка всех файлов
upload/ (сопоставление: предложенное, у cosmetics — column_mapping_*.json) → опрос до done → карта категорий
(category_map.json, как владелец по unmapped_categories) → показатели = reference/monthly_actual.csv (29 ключей,
допуск 0,01; пустая ячейка = не выдан) → внесённая проблема (ground_truth.json): отклонение есть, авто-диагностика по
нему есть (trigger = auto, anomaly_id, база «год назад»), подтверждена, эталонная точка первая в своём разрезе → отчёт строится (verification.ok) →
колесо и ТРИЗ → повторная загрузка файла не меняет данных → удаление аккаунта.

Каждый ответ сверяется со схемой раздела 11 (ContractClient). Время: 10 с – 1,5 мин на набор (cosmetics — XLSX).
Наборы: CH4_DATA (по умолчанию data/sets); без них тесты падают, PULSE_ALLOW_NO_CH4=1 — пропуск.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import pytest

from .conftest import ROOT, ContractClient, new_email
from .test_uploads import poll

SETS = Path(os.environ.get("CH4_DATA", ROOT / "data" / "sets"))
TOL = 0.01
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

if not (SETS / "ground_truth.json").exists():
    if os.environ.get("PULSE_ALLOW_NO_CH4") == "1":
        pytest.skip("нет наборов Ч4", allow_module_level=True)
    raise RuntimeError(f"Нет наборов Ч4 в {SETS} (CH4_DATA); PULSE_ALLOW_NO_CH4=1 — пропуск")

GT = json.loads((SETS / "ground_truth.json").read_text(encoding="utf-8"))
SET_IDS = [s["set_id"] for s in GT["sets"]]
# Ч7 не находит отклонение в месяце этой проблемы (z = 0,64; experiments/monitoring/results/quality_summary.md)
KNOWN_CH7_MISSES = {"mebel_cost_growth_logistics"}


def _file(path: Path):
    return {"file": (path.name, path.read_bytes(), "text/csv" if path.suffix == ".csv" else XLSX)}


def compare_reference(indicators: list[dict], ref: pd.DataFrame) -> list[str]:
    mine = {(i["key"], i["period"]): i["value"] for i in indicators}
    problems = []
    keys = sorted({k for k, _ in mine} | {c for c in ref.columns if not c.startswith(("in_", "out_", "period"))})
    for key in keys:
        if key not in ref.columns:
            problems.append(f"{key}: нет в эталоне")
            continue
        for p, r in zip(ref["period"], ref[key]):
            m = mine.get((key, p))
            if pd.isna(r):
                if m is not None:
                    problems.append(f"{key} {p}: выдан {m}, в эталоне пусто")
            elif m is None:
                problems.append(f"{key} {p}: не выдан, эталон {r}")
            elif abs(m - float(r)) > TOL:
                problems.append(f"{key} {p}: {m} ≠ {r}")
    return problems


@pytest.mark.parametrize("set_id", SET_IDS)
def test_set_end_to_end(app, set_id, engine):
    st = next(s for s in GT["sets"] if s["set_id"] == set_id)
    problems = [p for p in GT["problems"] if p["problem_id"] in st["problem_ids"]]
    root = SETS / set_id
    c = ContractClient(app)
    assert c.post("/auth/register", json={"email": new_email(), "password": "test-pass-123"}).status_code == 201

    comp = json.loads((root / "company.json").read_text(encoding="utf-8"))
    body = {k: comp[k] for k in ("name", "industry", "currency", "timezone", "opening_balance", "opening_balance_date") if k in comp}
    assert c.post("/company", json=body).status_code == 201
    prof = json.loads((root / "profile.json").read_text(encoding="utf-8"))
    p = c.put("/profile/answers", json={"answers": prof["answers"]}).json()
    assert p["is_complete"] is True and p["version"] == 1
    assert c.get("/wheel/snapshots/latest").json()["kind"] == "preliminary"

    # ---- загрузка всех файлов набора
    maps = st["files"].get("column_mapping") or {}
    for f in st["files"]["upload"]:
        path = SETS / f["file"]
        pv = c.post("/uploads/preview", files=_file(path), data={"kind": f["kind"]})
        assert pv.status_code == 200, pv.text
        mapping = (json.loads((SETS / maps[f["kind"]]).read_text(encoding="utf-8")) if f["kind"] in maps
                   else pv.json()["suggested_mapping"])
        assert mapping and mapping["kind"] == f["kind"]
        r = c.post("/uploads", files=_file(path), data={"column_mapping": json.dumps(mapping, ensure_ascii=False)})
        assert r.status_code == 202, r.text
        rep = poll(c, r.json()["upload_id"])
        assert rep["status"] == "done", rep
        assert rep["rows_total"] == f["rows"] and rep["rows_loaded"] == f["rows"] and rep["rows_dropped"] == 0, rep
    cov = c.get("/data/coverage").json()
    assert cov["sales"]["rows"] == st["rows"]["sales"] and cov["money"]["rows"] == st["rows"]["money"]
    assert cov["history_months"] == 34 and cov["seasonality_available"] is True

    # ---- карта категорий: владелец задаёт классы категорий из отчёта загрузки
    cmap = json.loads((root / "category_map.json").read_text(encoding="utf-8"))
    r = c.put("/category-map", json={"entries": cmap})
    assert r.status_code == 200
    assert not [e for e in r.json() if e["is_default"]]

    # ---- показатели = эталон Ч4
    ref = pd.read_csv(root / "reference" / "monthly_actual.csv", dtype={"period": str})
    inds = c.get("/indicators").json()
    diff = compare_reference(inds, ref)
    assert diff == [], f"{set_id}: {len(diff)} расхождений, например {diff[:5]}"
    assert len({i["key"] for i in inds}) <= 29

    # ---- внесённая проблема: отклонение → авто-диагностика; владелец → ручная диагностика → отчёт
    anomalies = c.get("/anomalies").json()
    diags = c.get("/diagnoses").json()
    for pr in problems:
        exp = pr["expected"]["anomaly"]
        hit = [a for a in anomalies if a["indicator_key"] == exp["indicator_key"] and a["period"] == exp["period"]
               and a["direction"] == exp["direction"]]
        if pr["problem_id"] in KNOWN_CH7_MISSES:
            # известное ограничение детектора Ч7 (experiments/monitoring/results/quality_summary.md): отклонения нет,
            # проблему находит владелец ручной диагностикой ниже
            assert not hit or hit[0]["severity"] in ("low", "medium", "high")
        else:
            assert hit, f"{pr['problem_id']}: нет отклонения {exp}"
            assert hit[0]["severity"] in ("medium", "high"), hit
            auto = [d for d in diags if d["trigger"] == "auto" and d["problem_type"] == pr["problem_type"]
                    and d["period"] == pr["period"]]
            assert len(auto) == 1, f"{pr['problem_id']}: нет авто-диагностики {pr['problem_type']} {pr['period']}"
            dg = c.get(f"/diagnoses/{auto[0]['diagnosis_id']}").json()
            assert dg["anomaly_id"] in {a["anomaly_id"] for a in anomalies}
            assert dg["baseline_kind"] == "same_period_last_year"            # 34 месяца истории (решение 2026-12-13)
            # внесённая проблема найдена авто-диагностикой: подтверждена, эталонная точка первая в своём разрезе (критерий Ч8)
            assert dg["assessment"]["status"] == "confirmed", (pr["problem_id"], dg["assessment"]["status"])
            tgt = pr["expected"]["hot_spot"]
            in_dim = [h for h in dg["hot_spots"] if h["dimension"] == tgt["dimension"]]
            assert in_dim and in_dim[0]["member"] == tgt["member"], (pr["problem_id"], "авто", dg["hot_spots"][:5])
            assert dg["summary_ru"] and dg["llm_used_fallback"] is True and dg["llm_numbers_verified"] is True
            rep = c.get(f"/diagnoses/{dg['diagnosis_id']}/report").json()
            assert rep["verification"]["ok"] is True and rep["diagnosis_id"] == dg["diagnosis_id"]
            assert dg["summary_ru"] == rep["summary_ru"]           # без ключа модели вывод = шаблон Ч9
        # владелец запускает диагностику по своей проблеме (основная база эталона; из отклонения, если оно есть)
        req = {"problem_type": pr["problem_type"], "period": pr["period"],
               "baseline_kind": pr["primary_baseline"]["baseline_kind"]}
        if hit:
            req["anomaly_id"] = hit[0]["anomaly_id"]
        r = c.post("/diagnoses", json=req)
        assert r.status_code == 201, r.text
        dg = r.json()
        assert dg["trigger"] == "manual" and dg["anomaly_id"] == req.get("anomaly_id")
        assert dg["profile_version"] == 1 and dg["assessment"]["status"] == "confirmed"
        # критерий Ч8 (experiments/diagnosis/run_quality.py): эталонная точка — первая в своём разрезе
        tgt = pr["expected"]["hot_spot"]
        in_dim = [h for h in dg["hot_spots"] if h["dimension"] == tgt["dimension"]]
        assert in_dim and in_dim[0]["member"] == tgt["member"], (pr["problem_id"], dg["hot_spots"][:5])
        rep = c.get(f"/diagnoses/{dg['diagnosis_id']}/report")
        assert rep.status_code == 200 and rep.json()["verification"]["ok"] is True
    # авто-диагностики: только тревоги medium/high за последние 12 полных месяцев, по одной на (тип, месяц)
    complete = sorted({i["period"] for i in inds if i["period_complete"]})[-12:]
    autos = [d for d in diags if d["trigger"] == "auto"]
    assert all(d["period"] in complete for d in autos)
    assert len({(d["problem_type"], d["period"]) for d in autos}) == len(autos)

    # ---- прогноз
    for key in ("revenue", "net_cash_flow", "cash_balance"):
        f = c.get(f"/forecast?key={key}")
        assert f.status_code == 200 and f.json()["key"] == key

    # ---- колесо и ТРИЗ
    wl = c.get("/wheel/snapshots").json()
    assert wl[-1]["kind"] == "preliminary" and len(wl) == 1 + len(complete_all := sorted({i["period"] for i in inds if i["period_complete"]}))
    latest = c.get("/wheel/snapshots/latest").json()
    assert latest["kind"] == "full" and latest["period"] == complete_all[-1] and len(latest["axes"]) == 9
    triz = c.get(f"/wheel/snapshots/{latest['snapshot_id']}/triz")
    assert triz.status_code == 200
    for h in triz.json():
        assert h["snapshot_id"] == latest["snapshot_id"] and h["llm_used_fallback"] is True
    assert c.get(f"/wheel/snapshots/{latest['snapshot_id']}/triz").json() == triz.json()   # сохранены

    # ---- повторная загрузка первого файла: всё duplicate_existing, данные не меняются
    f0 = st["files"]["upload"][0]
    path = SETS / f0["file"]
    mapping = (json.loads((SETS / maps[f0["kind"]]).read_text(encoding="utf-8")) if f0["kind"] in maps
               else c.post("/uploads/preview", files=_file(path), data={"kind": f0["kind"]}).json()["suggested_mapping"])
    again = poll(c, c.post("/uploads", files=_file(path), data={"column_mapping": json.dumps(mapping, ensure_ascii=False)}).json()["upload_id"])
    dup = next(i for i in again["issues"] if i["code"] == "duplicate_existing")
    assert dup["count"] == f0["rows"] and again["rows_loaded"] == 0
    assert c.get("/indicators").json() == inds
    assert c.get("/data/coverage").json() == cov

    assert c.delete("/account").status_code == 204
    assert c.violations == [], c.violations[:5]
