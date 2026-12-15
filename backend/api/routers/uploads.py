"""Загрузки и данные: POST /uploads/preview, POST /uploads, GET /uploads, GET/DELETE /uploads/{upload_id},
GET /data/coverage, GET/PUT /category-map.

Поля multipart (раздел 11): предпросмотр — file, kind?, sheet?, header_row?; загрузка — file и column_mapping
(JSON-строка ColumnMapping).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from starlette.datastructures import UploadFile

from .. import jobs
from ..body import json_body
from ..config import Settings
from ..db import models as m
from ..deps import CurrentCompany, current_company, Db, settings_dep
from ..errors import ApiException
from ..services import pipeline, upload_svc as us

router = APIRouter()


async def _form(request: Request, s: Settings):
    ctype = request.headers.get("content-type", "")
    if not ctype.startswith("multipart/form-data"):
        raise ApiException("validation_error", "Файл передаётся формой multipart/form-data.", field="file")
    clen = request.headers.get("content-length")
    if clen and clen.isdigit() and int(clen) > s.max_upload_bytes + 1024 * 1024:
        raise ApiException("file_too_large", f"Файл больше {s.max_upload_mb} МБ. Разделите его на части (например, по годам).")
    form = await request.form(max_part_size=s.max_upload_bytes + 1)
    f = form.get("file")
    if not isinstance(f, UploadFile):
        raise ApiException("validation_error", "Файл не передан.", field="file")
    content = await f.read(s.max_upload_bytes + 1)
    if len(content) > s.max_upload_bytes:
        raise ApiException("file_too_large", f"Файл больше {s.max_upload_mb} МБ. Разделите его на части (например, по годам).")
    if not content:
        raise ApiException("file_unreadable", "Файл пустой.")
    return form, content, (f.filename or "file")


@router.post("/uploads/preview")
async def preview(request: Request, cc: CurrentCompany = Depends(current_company), s: Settings = Depends(settings_dep)):
    form, content, name = await _form(request, s)
    kind = form.get("kind") or None
    if kind is not None and kind not in ("sales", "money"):
        raise ApiException("validation_error", "Тип данных: sales или money.", field="kind")
    sheet = form.get("sheet") or None
    hr = form.get("header_row") or None
    if hr is not None:
        if not str(hr).isdigit() or int(hr) < 1:
            raise ApiException("validation_error", "Строка заголовка — целое число от 1.", field="header_row")
        hr = int(hr)
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(us.preview, content, name, kind, sheet, hr)


@router.post("/uploads", status_code=202)
async def create(request: Request, cc: CurrentCompany = Depends(current_company), s: Settings = Depends(settings_dep)):
    form, content, name = await _form(request, s)
    raw = form.get("column_mapping")
    cm = us.parse_mapping(raw if isinstance(raw, str) else None)
    from starlette.concurrency import run_in_threadpool
    from ..db.session import get_engine

    def work():
        with get_engine().begin() as conn:
            return us.accept(conn, cc.company_id, content, name, cm)
    status, body, start = await run_in_threadpool(work)
    if start:
        jobs.submit(cc.company_id, body["upload_id"], content, name, cm.to_dict(), cc.row["currency"])
    return JSONResponse(body, status_code=status)


@router.get("/uploads")
def list_uploads(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    rows = conn.execute(select(m.upload).where(m.upload.c.company_id == cc.company_id)
                        .order_by(m.upload.c.created_at.desc())).mappings()
    return [us.report_body(r) for r in rows]


@router.get("/uploads/{upload_id}")
def get_upload(*, upload_id: str, cc: CurrentCompany = Depends(current_company), conn: Db):
    r = us.get_upload(conn, cc.company_id, upload_id)
    if r is None:
        raise ApiException("not_found", "Загрузка не найдена.")
    return us.report_body(r)


@router.delete("/uploads/{upload_id}", status_code=204)
def delete_upload(*, upload_id: str, cc: CurrentCompany = Depends(current_company), conn: Db):
    """Удаляет загрузку и её строки (каскад FK); показатели пересчитываются."""
    pipeline.lock_company(conn, cc.company_id)
    r = us.get_upload(conn, cc.company_id, upload_id)
    if r is None:
        raise ApiException("not_found", "Загрузка не найдена.")
    conn.execute(delete(m.upload).where(m.upload.c.upload_id == upload_id))
    if r["status"] == "done" and r["rows_loaded"] > 0:
        pipeline.recompute(conn, cc.company_id, pipeline.DATA)
    from fastapi import Response
    return Response(status_code=204)


@router.get("/data/coverage")
def coverage(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    return us.coverage(conn, cc.row)


@router.get("/category-map")
def get_category_map(*, cc: CurrentCompany = Depends(current_company), conn: Db):
    return us.category_map_view(conn, cc.company_id)


@router.put("/category-map")
def put_category_map(*, b: dict = Depends(json_body("CategoryMapUpdate")), cc: CurrentCompany = Depends(current_company),
                     conn: Db):
    """Задаёт классы категорий; is_default в запросе игнорируется (поле только для чтения).
    Уже загруженные денежные строки переклассифицируются (cost_class не входит в row_hash), затем пересчёт."""
    pipeline.lock_company(conn, cc.company_id)
    changed = us.apply_category_entries(conn, cc.company_id, b["entries"])
    if changed:
        pipeline.recompute(conn, cc.company_id, pipeline.DATA)
    return us.category_map_view(conn, cc.company_id)
