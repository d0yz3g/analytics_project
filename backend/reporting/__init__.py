"""backend/reporting — выводы и отчёт по результату диагностики (Часть Ч9).

    from backend.reporting import build_report, to_markdown, apply_to_diagnosis
    rep = build_report(diagnosis, currency="KZT")      # Diagnosis v1.2.2, оценка — из Diagnosis.assessment
    rep.data["summary_ru"], rep.data["sections"], rep.data["hypotheses"], rep.data["checks"], rep.data["charts"]
    rep.verification.ok      # каждое число текста сверено с фактом из Diagnosis
"""
from .builder import (GENERATOR_VERSION, Report, ReportConfig, ReportError, apply_to_diagnosis,
                      build_report, build_report_from, hypothesis_texts, register_facts)
from .contracts import errors as contract_errors
from .facts import FactSheet
from .render import to_markdown
from .verify import verify_report, verify_text

__all__ = ["build_report", "build_report_from", "apply_to_diagnosis", "register_facts", "to_markdown",
           "verify_text", "verify_report", "FactSheet", "Report", "ReportConfig", "ReportError",
           "GENERATOR_VERSION", "hypothesis_texts", "contract_errors"]
