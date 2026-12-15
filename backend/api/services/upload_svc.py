"""Загрузки (Ч6 → БД): предпросмотр, приём, фоновая обработка, вставка строк, отчёт UploadReport.

Поток POST /uploads:
  1) ColumnMapping (поле формы column_mapping, JSON-строка) — схема контракта и R21 (Ч6 ColumnMapping.from_dict);
     ошибка → 422 mapping_invalid, details.field = путь в ColumnMapping (mapping, mapping.amount …);
  2) файл читается (Ч6 analyze_file) — нечитаемый → 413/422; нет сопоставленного столбца → 200 needs_mapping,
     запись не создаётся (R9);
  3) запись upload(processing), ответ 202; обработка в фоне (jobs.py): import_file → строки → БД.
Исходный файл не сохраняется: байты живут в памяти до конца фоновой задачи.

Вставка строк: COPY во временную таблицу → INSERT … ON CONFLICT (company_id, row_hash, dup_idx) DO NOTHING.
Строки, которые уже были в базе, дают issue duplicate_existing (info) и идут в rows_dropped (R9).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Any

from sqlalchemy import Connection, insert, select, text, update

from backend.importer import (ColumnMapping, ImporterError, MappingInvalid, analyze_file, import_file)
from backend.importer.categories import key_of

from ..contracts import validate_request
from ..db import models as m
from ..deps import iso
from ..errors import ApiException

log = logging.getLogger("pulse.uploads")

MAPPING_MSG = ("Сопоставление не соответствует контракту ColumnMapping: проверьте способ направления "
               "и обязательные поля.")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def importer_error(e: ImporterError, field: str | None = None) -> ApiException:
    code = e.api_code
    if code not in ("file_too_large", "unsupported_file_type", "file_unreadable", "mapping_invalid"):
        code = "file_unreadable"
    return ApiException(code, e.message_ru, field=field if code == "mapping_invalid" else None)


# ---------------------------------------------------------------- предпросмотр

def preview(content: bytes, filename: str, kind: str | None, sheet: str | None, header_row: int | None) -> dict:
    try:
        p = analyze_file(content, filename, kind=kind, sheet=sheet, header_row=header_row)
    except ImporterError as e:
        raise importer_error(e, "sheet" if sheet else "header_row")
    return p.to_dict()


# ---------------------------------------------------------------- приём

def parse_mapping(raw: str | None) -> ColumnMapping:
    if raw is None or not str(raw).strip():
        raise ApiException("mapping_invalid", "Не передано сопоставление столбцов (column_mapping).",
                           field="column_mapping")
    try:
        data = json.loads(raw)
    except ValueError:
        raise ApiException("mapping_invalid", "Сопоставление столбцов не прочитано.", field="column_mapping")
    validate_request("column_mapping.schema.json", data, code="mapping_invalid", message_ru=MAPPING_MSG)
    try:
        return ColumnMapping.from_dict(data)
    except MappingInvalid as e:
        raise ApiException("mapping_invalid", e.message_ru, field="mapping", details={"problems": e.problems[:5]})


def accept(conn: Connection, company_id: str, content: bytes, filename: str, cm: ColumnMapping) -> tuple[int, dict, bool]:
    """(статус, тело, нужна ли фоновая обработка)."""
    try:
        p = analyze_file(content, filename, kind=cm.kind, sheet=cm.sheet, header_row=cm.header_row)
    except ImporterError as e:
        raise importer_error(e, "sheet" if cm.sheet else "header_row")
    cols = {c.casefold() for c in p.columns}
    missing = [col for col in cm.mapping.values() if col.casefold() not in cols]
    now = _now()
    if missing:
        sug = p.suggested_mapping.to_dict() if p.suggested_mapping else None
        names = ", ".join(f"«{c}»" for c in missing)
        return 200, {
            "upload_id": None, "kind": cm.kind, "filename": filename[:255], "status": "needs_mapping",
            "column_mapping": sug, "rows_total": p.rows_estimate, "rows_loaded": 0, "rows_dropped": 0, "issues": [],
            "period_from": None, "period_to": None,
            "error_message_ru": f"В файле нет столбцов {names}: выберите столбцы заново."[:500],
            "created_at": iso(now), "finished_at": None,
        }, False
    row = conn.execute(insert(m.upload).values(
        company_id=company_id, kind=cm.kind, filename=filename[:255], status="processing",
        column_mapping=cm.to_dict(), rows_total=p.rows_estimate, rows_loaded=0, rows_dropped=0, issues=[],
        created_at=now).returning(m.upload)).mappings().one()
    return 202, report_body(row), True


# ---------------------------------------------------------------- отчёт

def report_body(r) -> dict:
    status = r["status"]
    summary = r["summary_ru"]
    d: dict[str, Any] = {
        "upload_id": str(r["upload_id"]), "kind": r["kind"], "filename": r["filename"], "status": status,
        "column_mapping": r["column_mapping"], "rows_total": r["rows_total"], "rows_loaded": r["rows_loaded"],
        "rows_dropped": r["rows_dropped"], "issues": list(r["issues"] or []), "period_from": r["period_from"],
        "period_to": r["period_to"],
        "error_message_ru": (summary or "Файл не обработан.")[:500] if status == "failed" else None,
        "created_at": iso(r["created_at"]), "finished_at": iso(r["finished_at"]),
    }
    if summary:
        d["summary_ru"] = summary[:1000]
    if r["exact_duplicate_rows"] is not None:
        d["exact_duplicate_rows"] = r["exact_duplicate_rows"]
    if r["kind"] == "money" and status == "done" and r["unmapped_categories"] is not None:
        d["unmapped_categories"] = r["unmapped_categories"]
    return d


def get_upload(conn: Connection, company_id: str, upload_id: str):
    try:
        import uuid
        uuid.UUID(upload_id)
    except ValueError:
        return None
    return conn.execute(select(m.upload).where(m.upload.c.upload_id == upload_id,
                                               m.upload.c.company_id == company_id)).mappings().first()


# ---------------------------------------------------------------- категории

def category_map_entries(conn: Connection, company_id: str) -> list[dict]:
    return [dict(r) for r in conn.execute(select(m.category_map.c.direction, m.category_map.c.category,
                                                 m.category_map.c.cost_class)
                                          .where(m.category_map.c.company_id == company_id)).mappings()]


# ---------------------------------------------------------------- фоновая обработка

_SALE_COLS = ("sale_date", "product", "quantity", "amount", "customer", "channel", "unit_cost", "order_id", "row_hash", "dup_idx")
_MONEY_COLS = ("money_date", "amount", "direction", "category", "counterparty", "cost_class", "row_hash", "dup_idx")


def _insert_rows(conn: Connection, company_id: str, upload_id: str, kind: str, rows, keys) -> int:
    """Вставка через COPY + ON CONFLICT DO NOTHING; возвращает число вставленных строк."""
    if not rows:
        return 0
    table, cols = ("sale_row", _SALE_COLS) if kind == "sales" else ("money_row", _MONEY_COLS)
    tmp = f"tmp_{table}"
    conn.execute(text(f"CREATE TEMP TABLE IF NOT EXISTS {tmp} (LIKE {table} INCLUDING DEFAULTS) ON COMMIT DROP"))
    conn.execute(text(f"TRUNCATE {tmp}"))
    raw = conn.connection.driver_connection
    with raw.cursor() as cur, cur.copy(f"COPY {tmp} (company_id, upload_id, {', '.join(cols)}) FROM STDIN") as cp:
        if kind == "sales":
            for r, k in zip(rows, keys):
                cp.write_row((company_id, upload_id, r.date, r.product, r.quantity, r.amount, r.customer, r.channel,
                              r.unit_cost, r.order_id, k.row_hash, k.dup_idx))
        else:
            for r, k in zip(rows, keys):
                cp.write_row((company_id, upload_id, r.date, r.amount, r.direction, r.category, r.counterparty,
                              r.cost_class, k.row_hash, k.dup_idx))
    collist = ", ".join(cols)
    res = conn.execute(text(
        f"INSERT INTO {table} (company_id, upload_id, {collist}) SELECT company_id, upload_id, {collist} FROM {tmp} "
        f"ORDER BY row_id ON CONFLICT (company_id, row_hash, dup_idx) DO NOTHING"))
    return int(res.rowcount)


def _dup_issue(n: int) -> dict:
    return {"code": "duplicate_existing", "severity": "info", "column": None, "count": n, "example_rows": [],
            "message_ru": f"Пропущено {n}: эти строки уже были загружены раньше (тот же файл или пересекающийся период)."[:500]}


def process(conn: Connection, company_id: str, upload_id: str, content: bytes, filename: str, mapping: dict,
            currency: str) -> bool:
    """Тело фоновой задачи (в транзакции, под блокировкой компании). True — строки добавлены (нужен пересчёт)."""
    up = conn.execute(select(m.upload).where(m.upload.c.upload_id == upload_id).with_for_update()).mappings().first()
    if up is None or up["status"] != "processing":   # удалена, пока ждала очереди
        return False
    try:
        res = import_file(content, filename, mapping=mapping, category_map=category_map_entries(conn, company_id),
                          currency=currency, upload_id=upload_id, created_at=iso(up["created_at"]))
    except MappingInvalid as e:
        _finish_failed(conn, upload_id, e.message_ru)
        return False
    rep = res.report
    if rep.status != "done":
        d = rep.to_dict()
        conn.execute(update(m.upload).where(m.upload.c.upload_id == upload_id).values(
            kind=up["kind"], status="failed",
            rows_total=rep.rows_total, rows_loaded=0, rows_dropped=rep.rows_dropped, issues=d["issues"],
            period_from=None, period_to=None,
            summary_ru=(rep.error_message_ru or rep.summary_ru or "Файл не обработан.")[:1000],
            exact_duplicate_rows=d.get("exact_duplicate_rows"), unmapped_categories=None, finished_at=_now()))
        return False
    inserted = _insert_rows(conn, company_id, upload_id, rep.kind, res.rows, res.keys)
    dups = rep.rows_loaded - inserted
    d = rep.to_dict()
    issues = d["issues"]
    summary = rep.summary_ru or ""
    if dups > 0:
        issues = issues + [_dup_issue(dups)]
        summary = (summary + f" Из них {dups} строк уже были в базе и пропущены (повторная загрузка): "
                   f"добавлено {inserted}.").strip()
    conn.execute(update(m.upload).where(m.upload.c.upload_id == upload_id).values(
        kind=rep.kind, status="done", rows_total=rep.rows_total, rows_loaded=inserted,
        rows_dropped=rep.rows_dropped + dups, issues=issues, period_from=rep.period_from, period_to=rep.period_to,
        summary_ru=summary[:1000] or None, exact_duplicate_rows=rep.exact_duplicate_rows,
        unmapped_categories=d.get("unmapped_categories", [] if rep.kind == "money" else None), finished_at=_now()))
    return inserted > 0


def _finish_failed(conn: Connection, upload_id: str, msg: str) -> None:
    conn.execute(update(m.upload).where(m.upload.c.upload_id == upload_id).values(
        status="failed", rows_loaded=0, summary_ru=msg[:1000], finished_at=_now()))


def fail_stale(conn: Connection) -> int:
    """После перезапуска сервера фоновые задачи потеряны: processing → failed."""
    res = conn.execute(update(m.upload).where(m.upload.c.status == "processing").values(
        status="failed", rows_loaded=0, summary_ru="Обработка прервана перезапуском сервера. Загрузите файл снова.",
        finished_at=_now()))
    return int(res.rowcount)


# ---------------------------------------------------------------- карта категорий (PUT)

def apply_category_entries(conn: Connection, company_id: str, entries: list[dict]) -> int:
    """Записать соответствия и переклассифицировать уже загруженные денежные строки
    (совпадение категории — как у импорта Ч6: пробелы схлопнуты, регистр не важен). Возвращает число строк."""
    changed = 0
    if not entries:
        return 0
    wanted = {}
    for e in entries:
        wanted[key_of(e["direction"], e["category"])] = e
    for e in wanted.values():
        stmt = text("INSERT INTO category_map (company_id, direction, category, cost_class) VALUES (:c, :d, :cat, :cl) "
                    "ON CONFLICT (company_id, direction, category) DO UPDATE SET cost_class = EXCLUDED.cost_class")
        conn.execute(stmt, {"c": company_id, "d": e["direction"], "cat": e["category"], "cl": e["cost_class"]})
    cats = conn.execute(text("SELECT DISTINCT direction, category FROM money_row WHERE company_id = :c"),
                        {"c": company_id}).all()
    for d, c in cats:
        e = wanted.get(key_of(d, c))
        if e is None:
            continue
        res = conn.execute(text("UPDATE money_row SET cost_class = :cl WHERE company_id = :c AND direction = :d "
                                "AND category = :cat AND cost_class <> :cl"),
                           {"cl": e["cost_class"], "c": company_id, "d": d, "cat": c})
        changed += int(res.rowcount)
    return changed


DEFAULT_CLASS = {"in": "revenue", "out": "opex"}


def category_map_view(conn: Connection, company_id: str) -> list[dict]:
    """Заданные владельцем соответствия + категории из данных без соответствия (класс по умолчанию, is_default)."""
    out: dict[tuple, dict] = {}
    for e in category_map_entries(conn, company_id):
        out[key_of(e["direction"], e["category"])] = {**e, "is_default": False}
    rows = conn.execute(text("SELECT DISTINCT direction, category FROM money_row WHERE company_id = :c"),
                        {"c": company_id}).all()
    for d, c in rows:
        k = key_of(d, c)
        if k not in out:
            out[k] = {"direction": d, "category": c, "cost_class": DEFAULT_CLASS[d], "is_default": True}
    return sorted(out.values(), key=lambda x: (x["direction"], x["category"].casefold()))


# ---------------------------------------------------------------- покрытие

def coverage(conn: Connection, company: dict) -> dict:
    cid = str(company["company_id"])

    def part(table: str, col: str):
        r = conn.execute(text(f"SELECT count(*), min({col}), max({col}) FROM {table} WHERE company_id = :c"),
                         {"c": cid}).one()
        if not r[0]:
            return None
        return {"rows": int(r[0]), "period_from": r[1].strftime("%Y-%m"), "period_to": r[2].strftime("%Y-%m")}

    s, mo = part("sale_row", "sale_date"), part("money_row", "money_date")
    parts = [p for p in (s, mo) if p]
    months = 0
    if parts:
        a, b = min(p["period_from"] for p in parts), max(p["period_to"] for p in parts)
        months = (int(b[:4]) - int(a[:4])) * 12 + int(b[5:]) - int(a[5:]) + 1
    return {"sales": s, "money": mo, "history_months": months, "seasonality_available": months >= 12,
            "has_opening_balance": company["opening_balance"] is not None}
