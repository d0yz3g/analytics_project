"""Часть Ч19: фасад языковой модели (контракты v1.2.5, R14, R22).

    from backend.llm import generate, propose_card, report_summary, apply_llm_to_diagnosis, triz_idea
"""
from .config import LlmConfig
from .facade import LlmFacade, Outcome, default_facade, generate
from .integrations import (apply_llm_to_diagnosis, apply_llm_to_report, propose_card, propose_card_detailed,
                           report_summary, report_summary_detailed, triz_idea, triz_idea_detailed)
from .pseudonyms import PseudonymTable

__all__ = [
    "LlmConfig", "LlmFacade", "Outcome", "default_facade", "generate", "PseudonymTable",
    "propose_card", "propose_card_detailed", "report_summary", "report_summary_detailed",
    "apply_llm_to_diagnosis", "apply_llm_to_report", "triz_idea", "triz_idea_detailed",
]
