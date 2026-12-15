"""Часть Ч5: анкета и профиль бизнеса.

Импортировать как backend.profile (имя пакета совпадает с модулем стандартной
библиотеки profile, поэтому не запускайте Python из каталога backend/ и не
добавляйте backend/ в sys.path).
"""
from .card import CARD_MAX_LEN, build_card_text, card_for_llm, strip_company_name
from .flow import Progress, Questionnaire
from .questions import (
    ANSWER_KEYS,
    BLOCKS,
    QUESTIONS,
    QUESTIONS_BY_KEY,
    TOTAL_QUESTIONS,
    UNSURE_LABEL_RU,
    Question,
    questions_as_dicts,
)
from .rules import RulesError, default_rules, load_rules, resolve_impact, validate_rules
from .validation import (
    CURRENCIES,
    Issue,
    ProfileValidationError,
    normalize_answers,
    validate_answers,
)
from .versions import (
    ProfileExistsError,
    ProfileHistory,
    ProfileNotFoundError,
    ProfileRecord,
)

__all__ = [
    "ANSWER_KEYS", "BLOCKS", "CARD_MAX_LEN", "CURRENCIES", "Issue", "Progress",
    "ProfileExistsError", "ProfileHistory", "ProfileNotFoundError", "ProfileRecord",
    "ProfileValidationError", "QUESTIONS", "QUESTIONS_BY_KEY", "Question",
    "Questionnaire", "RulesError", "TOTAL_QUESTIONS", "UNSURE_LABEL_RU",
    "build_card_text", "card_for_llm", "default_rules", "load_rules",
    "normalize_answers", "questions_as_dicts", "resolve_impact",
    "strip_company_name", "validate_answers", "validate_rules",
]
