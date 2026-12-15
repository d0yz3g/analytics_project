"""Логика прохождения анкеты: прогресс, пропуски, возврат, продолжение.

Интерфейса здесь нет: класс хранит состояние и отвечает на вопросы
«что показать дальше» и «сколько пройдено». Состояние сериализуется в dict
(to_dict / from_dict), поэтому анкету можно продолжить в другой день.

Правила:
  * «Затрудняюсь ответить» (None) считается пройденным ответом;
  * «Пропустить» ничего не записывает: вопрос остаётся ждущим и вернётся в конце;
  * закончить можно, когда на все 9 вопросов есть ответ (значение или None);
  * до этого момента первый анализ запускать нельзя (can_finish == False).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .questions import (
    QUESTIONS,
    QUESTIONS_BY_KEY,
    QUESTIONS_BY_NUMBER,
    TOTAL_QUESTIONS,
    Question,
)
from .validation import (
    Issue,
    ProfileValidationError,
    normalize_answer,
    normalize_answers,
    validate_answer,
)

STATE_VERSION = 1


@dataclass(frozen=True)
class Progress:
    total: int
    answered: int          # есть ответ, включая «Затрудняюсь»
    unsure: int            # из них «Затрудняюсь ответить»
    skipped: int           # пропущены и ещё без ответа
    percent: int
    current: int | None    # номер вопроса к показу; None, если всё пройдено
    pending: tuple[int, ...]
    can_finish: bool

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "answered": self.answered,
            "unsure": self.unsure,
            "skipped": self.skipped,
            "percent": self.percent,
            "current": self.current,
            "pending": list(self.pending),
            "can_finish": self.can_finish,
        }


@dataclass
class Questionnaire:
    _answers: dict[str, Any] = field(default_factory=dict)
    _skipped: list[int] = field(default_factory=list)
    _current: int | None = 1

    # ---------- создание и сохранение ----------
    @classmethod
    def new(cls) -> "Questionnaire":
        return cls()

    @classmethod
    def from_answers(cls, answers: Mapping[str, Any]) -> "Questionnaire":
        """Продолжить анкету по уже сохранённым ответам (например, из профиля)."""
        q = cls(_answers=normalize_answers(answers))
        q._current = q._first_pending_from(0)
        return q

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Questionnaire":
        if data.get("version") != STATE_VERSION:
            raise ProfileValidationError([Issue("bad_state", "state", "Неизвестная версия состояния анкеты.")])
        answers = normalize_answers(data.get("answers") or {})
        skipped = [n for n in (data.get("skipped") or []) if _is_number(n)]
        skipped = [n for n in dict.fromkeys(skipped) if QUESTIONS_BY_NUMBER[n].key not in answers]
        current = data.get("current")
        if current is not None and not _is_number(current):
            raise ProfileValidationError([Issue("bad_state", "current", "Неверный номер текущего вопроса.")])
        return cls(_answers=answers, _skipped=skipped, _current=current)

    def to_dict(self) -> dict:
        return {
            "version": STATE_VERSION,
            "answers": dict(self._answers),
            "skipped": list(self._skipped),
            "current": self._current,
        }

    # ---------- чтение состояния ----------
    @property
    def answers(self) -> dict[str, Any]:
        return dict(self._answers)

    @property
    def is_complete(self) -> bool:
        return len(self._answers) == TOTAL_QUESTIONS

    @property
    def current(self) -> int | None:
        return self._current

    def current_question(self) -> Question | None:
        return None if self._current is None else QUESTIONS_BY_NUMBER[self._current]

    def pending_numbers(self) -> list[int]:
        return [q.number for q in QUESTIONS if q.key not in self._answers]

    def progress(self) -> Progress:
        answered = len(self._answers)
        unsure = sum(1 for v in self._answers.values() if v is None)
        skipped = sum(1 for n in self._skipped if QUESTIONS_BY_NUMBER[n].key not in self._answers)
        return Progress(
            total=TOTAL_QUESTIONS,
            answered=answered,
            unsure=unsure,
            skipped=skipped,
            percent=answered * 100 // TOTAL_QUESTIONS,
            current=self._current,
            pending=tuple(self.pending_numbers()),
            can_finish=self.is_complete,
        )

    def result(self) -> dict[str, Any]:
        """Итоговые ответы; бросает ProfileValidationError, если анкета не пройдена."""
        return normalize_answers(self._answers, require_complete=True)

    # ---------- действия ----------
    def answer(self, key_or_number: str | int, value: Any) -> Progress:
        question = self._resolve(key_or_number)
        issues = validate_answer(question, value)
        if issues:
            raise ProfileValidationError(issues)
        self._answers[question.key] = normalize_answer(question, value)
        if question.number in self._skipped:
            self._skipped.remove(question.number)
        self._current = self._next_after(question.number)
        return self.progress()

    def answer_unsure(self, key_or_number: str | int) -> Progress:
        return self.answer(key_or_number, None)

    def skip(self, key_or_number: str | int | None = None) -> Progress:
        if key_or_number is None:
            if self._current is None:
                raise ValueError("Нечего пропускать: анкета пройдена.")
            question = QUESTIONS_BY_NUMBER[self._current]
        else:
            question = self._resolve(key_or_number)
        if question.key in self._answers:
            raise ValueError("Вопрос уже отвечен; чтобы изменить ответ, ответьте ещё раз.")
        if question.number not in self._skipped:
            self._skipped.append(question.number)
        self._current = self._next_after(question.number)
        return self.progress()

    def go_to(self, number: int) -> Progress:
        if number not in QUESTIONS_BY_NUMBER:
            raise ValueError("Нет такого вопроса.")
        self._current = number
        return self.progress()

    def back(self) -> Progress:
        if self._current is None:
            self._current = TOTAL_QUESTIONS
        else:
            self._current = max(1, self._current - 1)
        return self.progress()

    # ---------- внутреннее ----------
    def _resolve(self, key_or_number: str | int) -> Question:
        if isinstance(key_or_number, int) and not isinstance(key_or_number, bool):
            if key_or_number in QUESTIONS_BY_NUMBER:
                return QUESTIONS_BY_NUMBER[key_or_number]
        elif isinstance(key_or_number, str) and key_or_number in QUESTIONS_BY_KEY:
            return QUESTIONS_BY_KEY[key_or_number]
        raise ProfileValidationError([Issue("unknown_key", str(key_or_number), "Нет такого вопроса.")])

    def _first_pending_from(self, after: int) -> int | None:
        for n in range(after + 1, TOTAL_QUESTIONS + 1):
            if QUESTIONS_BY_NUMBER[n].key not in self._answers:
                return n
        for n in range(1, after + 1):
            if QUESTIONS_BY_NUMBER[n].key not in self._answers:
                return n
        return None

    def _next_after(self, number: int) -> int | None:
        """Сначала не пропускавшиеся вопросы (вперёд, затем с начала), потом пропущенные."""
        pending = self.pending_numbers()
        fresh = [n for n in pending if n not in self._skipped]
        skipped = [n for n in pending if n in self._skipped]
        for group in (fresh, skipped):
            ahead = [n for n in group if n > number]
            wrap = [n for n in group if n <= number]
            if ahead or wrap:
                return (ahead + wrap)[0]
        return None


def _is_number(n: Any) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and n in QUESTIONS_BY_NUMBER
