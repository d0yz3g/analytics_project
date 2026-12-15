"""backend/triz — ТРИЗ-гипотезы по колесу баланса (Часть Ч18, контракт v1.2.5)."""
from .library import load_library
from .llm_facts import llm_request, triz_facts
from .principles import PRINCIPLES_RU
from .service import build_for_history, build_hypotheses, find_contradictions

__all__ = ["build_hypotheses", "build_for_history", "find_contradictions", "load_library",
           "triz_facts", "llm_request", "PRINCIPLES_RU"]
