"""Профиль бизнеса в БД (Ч5 + R13).

* Ответы проверяет и нормализует backend.profile (normalize_answers): порядок кодов, неизвестные ключи.
* PUT /profile/answers сливает присланные ключи с текущими ответами (как ProfileHistory.update Ч5):
  ответ нельзя «удалить», поэтому завершённый профиль остаётся завершённым. Фронтенд Ч11 шлёт полный набор.
* R13: незавершённая версия правится на месте (created_at обновляется — это updated_at контракта),
  завершённая неизменяема — любое изменение даёт версию + 1. Повтор тех же данных ничего не меняет.
* Карточка: пока card_source = template, она пересобирается шаблоном Ч5 при каждом изменении ответов;
  карточку llm или user ответы не затирают.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, func, insert, select, update

from backend.profile import ANSWER_KEYS, ProfileValidationError, build_card_text, normalize_answers

from ..db import models as m
from ..deps import iso
from ..errors import ApiException

pv = m.profile_version


def is_complete(answers: dict) -> bool:
    return all(k in answers for k in ANSWER_KEYS)


def latest_row(conn: Connection, company_id: str):
    return conn.execute(select(pv).where(pv.c.company_id == company_id).order_by(pv.c.version.desc()).limit(1)).mappings().first()


def to_contract(row, company: dict) -> dict:
    answers = dict(row["answers"] or {})
    return {
        "company_id": str(company["company_id"]), "name": company["name"], "industry": company["industry"],
        "currency": company["currency"], "answers": answers, "card_text": row["card_text"],
        "card_source": row["card_source"], "version": int(row["version"]), "updated_at": iso(row["created_at"]),
        "is_complete": is_complete(answers),
    }


def _normalize(answers: dict) -> dict:
    try:
        return normalize_answers(answers)
    except ProfileValidationError as e:
        i = e.issues[0]
        raise ApiException("validation_error", i.message_ru if hasattr(i, "message_ru") else str(e),
                           field=f"answers.{i.field}" if i.field != "answers" else "answers")


def _commit(conn: Connection, company_id: str, cur, **vals) -> None:
    """R13: правка на месте или новая версия."""
    if cur is None:
        conn.execute(insert(pv).values(company_id=company_id, version=1, **vals))
    elif not is_complete(dict(cur["answers"] or {})):
        conn.execute(update(pv).where(pv.c.company_id == company_id, pv.c.version == cur["version"])
                     .values(created_at=func.now(), **vals))
    else:
        conn.execute(insert(pv).values(company_id=company_id, version=int(cur["version"]) + 1, **vals))


def put_answers(conn: Connection, company: dict, patch: dict) -> bool:
    """True, если профиль изменился."""
    cid = str(company["company_id"])
    cur = latest_row(conn, cid)
    merged = dict(cur["answers"] or {}) if cur else {}
    merged.update(patch)
    norm = _normalize(merged)
    if cur is not None and norm == dict(cur["answers"] or {}):
        return False
    if cur is None or cur["card_source"] == "template":
        card, src = build_card_text(norm, company["name"], company["industry"], company["currency"]), "template"
    else:
        card, src = cur["card_text"], cur["card_source"]
    _commit(conn, cid, cur, answers=norm, card_text=card[:800], card_source=src)
    return True


def put_card(conn: Connection, company: dict, card_text: str, card_source: str) -> bool:
    cid = str(company["company_id"])
    cur = latest_row(conn, cid)
    if cur is None:
        raise ApiException("profile_incomplete", "Сначала заполните анкету.")
    if cur["card_text"] == card_text and cur["card_source"] == card_source:
        return False
    _commit(conn, cid, cur, answers=dict(cur["answers"] or {}), card_text=card_text, card_source=card_source)
    return True


def refresh_template_card(conn: Connection, company: dict) -> None:
    """После смены названия, отрасли или валюты компании: шаблонная карточка пересобирается (R13 соблюдается)."""
    cid = str(company["company_id"])
    cur = latest_row(conn, cid)
    if cur is None or cur["card_source"] != "template":
        return
    card = build_card_text(dict(cur["answers"] or {}), company["name"], company["industry"], company["currency"])[:800]
    if card != cur["card_text"]:
        _commit(conn, cid, cur, answers=dict(cur["answers"] or {}), card_text=card, card_source="template")


def versions(conn: Connection, company_id: str) -> list[dict]:
    rows = conn.execute(select(pv).where(pv.c.company_id == company_id).order_by(pv.c.version.desc())).mappings()
    return [{"version": int(r["version"]), "card_source": r["card_source"],
             "is_complete": is_complete(dict(r["answers"] or {})), "updated_at": iso(r["created_at"])} for r in rows]


def get_version(conn: Connection, company_id: str, version: int) -> Any:
    return conn.execute(select(pv).where(pv.c.company_id == company_id, pv.c.version == version)).mappings().first()
