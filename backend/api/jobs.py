"""Фоновая обработка загрузок: пул потоков в процессе сервера (без брокера очередей — MVP, один процесс).

Каждая задача — своя транзакция под advisory-lock компании: import_file → строки (ON CONFLICT) → пересчёт.
Загрузки одной компании обрабатываются по очереди, разных компаний — параллельно (до JOB_WORKERS).
После перезапуска сервера незавершённые задачи помечаются failed (lifespan в main.py).
"""
from __future__ import annotations

import logging
import os
import threading
from concurrent.futures import Future, ThreadPoolExecutor

from sqlalchemy import update

from .db import models as m
from .db.session import get_engine
from .services import pipeline, upload_svc

log = logging.getLogger("pulse.jobs")

_lock = threading.Lock()
_pool: ThreadPoolExecutor | None = None
_pending: set[Future] = set()


def _executor() -> ThreadPoolExecutor:
    global _pool
    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=int(os.environ.get("JOB_WORKERS", "2")), thread_name_prefix="upload")
        return _pool


def run_upload(company_id: str, upload_id: str, content: bytes, filename: str, mapping: dict, currency: str) -> None:
    eng = get_engine()
    try:
        with eng.begin() as conn:
            pipeline.lock_company(conn, company_id)
            if upload_svc.process(conn, company_id, upload_id, content, filename, mapping, currency):
                pipeline.recompute(conn, company_id, pipeline.DATA)
    except Exception as e:  # noqa: BLE001
        log.exception("загрузка %s: ошибка обработки", upload_id)
        with eng.begin() as conn:
            conn.execute(update(m.upload).where(m.upload.c.upload_id == upload_id, m.upload.c.status == "processing")
                         .values(status="failed", rows_loaded=0, finished_at=upload_svc._now(),
                                 summary_ru=f"Внутренняя ошибка при обработке файла ({e.__class__.__name__}). "
                                            "Повторите загрузку."))


def submit(*args) -> Future:
    f = _executor().submit(run_upload, *args)
    with _lock:
        _pending.add(f)
    f.add_done_callback(lambda x: _pending.discard(x))
    return f


def wait_idle(timeout: float = 600) -> None:
    """Для тестов и остановки: дождаться всех задач."""
    with _lock:
        fs = list(_pending)
    for f in fs:
        f.result(timeout=timeout)


def shutdown() -> None:
    global _pool
    with _lock:
        p, _pool = _pool, None
    if p:
        p.shutdown(wait=True)
