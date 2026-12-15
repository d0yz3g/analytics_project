"""Версии профиля бизнеса.

Хранилище здесь в памяти (ProfileHistory): база данных появится в Части 3.
Интерфейс методов рассчитан на то, чтобы позже подставить PostgreSQL.

Правила версий (R13, контракты v1.2.2):
  * создание профиля даёт версию 1;
  * повторное сохранение тех же данных ничего не меняет;
  * незавершённая версия (is_complete = False) правится на месте: номер версии
    тот же, обновляются данные и updated_at;
  * завершённая версия (все девять ключей answers присутствуют) неизменяема:
    любое изменение даёт новую версию. Ответ нельзя удалить (патч только
    добавляет или заменяет ключи), поэтому после завершённой версии все
    следующие тоже завершённые;
  * карточка пересобирается автоматически, пока владелец не правил её вручную;
    после ручной правки карточка не затирается, а помечается card_stale=True,
    когда ответы изменились;
  * to_contract() отдаёт ровно поля BusinessProfile из
    contracts/business_profile.schema.json; внутренний card_source
    (auto | manual) переводится в контрактный (template | user).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from .card import CARD_MAX_LEN, build_card_text, card_for_llm, strip_company_name
from .questions import ANSWER_KEYS
from .validation import (
    Issue,
    ProfileValidationError,
    normalize_answers,
    normalize_company_fields,
)

Clock = Callable[[], datetime]

# Внутренний источник карточки -> BusinessProfile.card_source.
# "llm" зарезервирован за Ч19: модуль профиля его пока не выставляет.
CARD_SOURCE_TO_CONTRACT: dict[str, str] = {"auto": "template", "manual": "user"}


def answers_complete(answers: Mapping[str, Any]) -> bool:
    """R13: профиль завершён, когда присутствуют все девять ключей (null допустим)."""
    return all(key in answers for key in ANSWER_KEYS)


class ProfileNotFoundError(LookupError):
    pass


class ProfileExistsError(ValueError):
    pass


@dataclass(frozen=True)
class ProfileRecord:
    company_id: str
    name: str
    industry: str
    currency: str
    answers: dict[str, Any]
    card_text: str
    version: int
    updated_at: str
    card_source: str = "auto"      # внутренний: "auto" | "manual"; в контракте template | user
    card_stale: bool = False       # ответы менялись после ручной правки карточки (в контракт не входит)

    @property
    def is_complete(self) -> bool:
        return answers_complete(self.answers)

    def to_contract(self) -> dict:
        """BusinessProfile по contracts/business_profile.schema.json (v1.2.2)."""
        return {
            "company_id": self.company_id,
            "name": self.name,
            "industry": self.industry,
            "currency": self.currency,
            "answers": copy.deepcopy(self.answers),
            "card_text": self.card_text,
            "card_source": CARD_SOURCE_TO_CONTRACT[self.card_source],
            "version": self.version,
            "updated_at": self.updated_at,
            "is_complete": self.is_complete,
        }

    def card_for_llm(self) -> str:
        """Карточка без названия компании для внешней модели."""
        if self.card_source == "manual":
            return strip_company_name(self.card_text, self.name)
        return card_for_llm(self.answers, self.industry, self.currency)

    def llm_card_request(self) -> dict:
        """LlmTextRequest(task="card") по Паспорту: только коды, без названий.

        facts.currency — код валюты ("KZT", "RUB", "USD", "EUR"), допустим
        с контрактов v1.2.2.
        """
        return {
            "task": "card",
            "facts": {"currency": self.currency, "answers": copy.deepcopy(self.answers)},
            "profile_card": self.card_for_llm(),
            "language": "ru",
        }


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class ProfileHistory:
    clock: Clock = _utc_now
    _store: dict[str, list[ProfileRecord]] = field(default_factory=dict)

    # ---------- создание и изменение ----------
    def create(
        self,
        company_id: str,
        name: str,
        industry: str,
        currency: str,
        answers: Mapping[str, Any] | None = None,
    ) -> ProfileRecord:
        cid, nm, ind, cur = normalize_company_fields(company_id, name, industry, currency)
        if cid in self._store:
            raise ProfileExistsError(f"Профиль {cid} уже существует.")
        norm = normalize_answers(answers or {})
        record = ProfileRecord(
            company_id=cid, name=nm, industry=ind, currency=cur, answers=norm,
            card_text=build_card_text(norm, nm, ind, cur),
            version=1, updated_at=self._now(),
        )
        self._store[cid] = [record]
        return record

    def update(
        self,
        company_id: str,
        *,
        answers_patch: Mapping[str, Any] | None = None,
        name: str | None = None,
        industry: str | None = None,
        currency: str | None = None,
    ) -> ProfileRecord:
        """Меняет профиль. answers_patch сливается с текущими ответами;
        None в патче означает «Затрудняюсь ответить»."""
        cur_rec = self.latest(company_id)
        _, nm, ind, cur = normalize_company_fields(
            cur_rec.company_id,
            cur_rec.name if name is None else name,
            cur_rec.industry if industry is None else industry,
            cur_rec.currency if currency is None else currency,
        )
        merged = dict(cur_rec.answers)
        merged.update(answers_patch or {})
        norm = normalize_answers(merged)

        changed = (
            norm != cur_rec.answers
            or (nm, ind, cur) != (cur_rec.name, cur_rec.industry, cur_rec.currency)
        )
        if not changed:
            return cur_rec

        if cur_rec.card_source == "auto":
            card_text, source, stale = build_card_text(norm, nm, ind, cur), "auto", False
        else:
            card_text, source, stale = cur_rec.card_text, "manual", True
        return self._commit(cur_rec, name=nm, industry=ind, currency=cur, answers=norm,
                            card_text=card_text, card_source=source, card_stale=stale)

    def set_card_text(self, company_id: str, text: str) -> ProfileRecord:
        """Ручная правка карточки владельцем."""
        cur_rec = self.latest(company_id)
        if not isinstance(text, str) or not text.strip():
            raise ProfileValidationError([Issue("empty_card", "card_text", "Карточка не может быть пустой.")])
        text = " ".join(text.split())
        if len(text) > CARD_MAX_LEN:
            raise ProfileValidationError(
                [Issue("card_too_long", "card_text", f"Карточка: не больше {CARD_MAX_LEN} знаков.")]
            )
        auto = build_card_text(cur_rec.answers, cur_rec.name, cur_rec.industry, cur_rec.currency)
        if text == auto:
            return self.regenerate_card(company_id)
        if text == cur_rec.card_text and cur_rec.card_source == "manual" and not cur_rec.card_stale:
            return cur_rec
        return self._commit(cur_rec, card_text=text, card_source="manual", card_stale=False)

    def regenerate_card(self, company_id: str) -> ProfileRecord:
        cur_rec = self.latest(company_id)
        auto = build_card_text(cur_rec.answers, cur_rec.name, cur_rec.industry, cur_rec.currency)
        if cur_rec.card_source == "auto" and cur_rec.card_text == auto and not cur_rec.card_stale:
            return cur_rec
        return self._commit(cur_rec, card_text=auto, card_source="auto", card_stale=False)

    # ---------- чтение ----------
    def latest(self, company_id: str) -> ProfileRecord:
        try:
            return self._store[company_id][-1]
        except KeyError:
            raise ProfileNotFoundError(company_id) from None

    def get(self, company_id: str, version: int) -> ProfileRecord:
        for rec in self._store.get(company_id, []):
            if rec.version == version:
                return rec
        raise ProfileNotFoundError(f"{company_id} v{version}")

    def versions(self, company_id: str) -> list[tuple[int, str]]:
        self.latest(company_id)
        return [(r.version, r.updated_at) for r in self._store[company_id]]

    def diff(self, company_id: str, version_from: int, version_to: int) -> dict:
        """Что изменилось между версиями.

        fields: {поле: {"old": ..., "new": ...}} для name, industry, currency, card_text.
        answers: {ключ: {"old": ..., "new": ...}}; если ответа не было, ключа "old" нет,
        если ответ исчез — нет ключа "new" (отличает «нет ответа» от None = «Затрудняюсь»).
        """
        a, b = self.get(company_id, version_from), self.get(company_id, version_to)
        fields = {
            f: {"old": getattr(a, f), "new": getattr(b, f)}
            for f in ("name", "industry", "currency", "card_text")
            if getattr(a, f) != getattr(b, f)
        }
        answers: dict[str, dict] = {}
        for key in sorted(set(a.answers) | set(b.answers)):
            in_a, in_b = key in a.answers, key in b.answers
            if in_a and in_b and a.answers[key] == b.answers[key]:
                continue
            entry: dict[str, Any] = {}
            if in_a:
                entry["old"] = a.answers[key]
            if in_b:
                entry["new"] = b.answers[key]
            answers[key] = entry
        return {"fields": fields, "answers": answers}

    # ---------- внутреннее ----------
    def _now(self) -> str:
        return self.clock().astimezone(timezone.utc).isoformat(timespec="seconds")

    def _commit(self, prev: ProfileRecord, **changes: Any) -> ProfileRecord:
        """R13: завершённую версию не трогаем (новая версия), незавершённую правим на месте.

        prev всегда последняя версия компании (вызывается только из update,
        set_card_text и regenerate_card после latest()).
        """
        data = {
            "company_id": prev.company_id, "name": prev.name, "industry": prev.industry,
            "currency": prev.currency, "answers": copy.deepcopy(prev.answers),
            "card_text": prev.card_text,
            "card_source": prev.card_source, "card_stale": prev.card_stale,
        }
        data.update(changes)
        history = self._store[prev.company_id]
        if prev.is_complete:
            rec = ProfileRecord(version=prev.version + 1, updated_at=self._now(), **data)
            history.append(rec)
        else:
            rec = ProfileRecord(version=prev.version, updated_at=self._now(), **data)
            history[-1] = rec
        return rec
