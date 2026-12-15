"""GET /health: сервер жив и база отвечает (схема ответа в разделе 11 не задана)."""
from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from ..deps import Db

router = APIRouter()


@router.get("/health")
def health(*, conn: Db):
    conn.execute(text("SELECT 1"))
    rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
    return {"status": "ok", "db": "ok", "schema_revision": rev}
