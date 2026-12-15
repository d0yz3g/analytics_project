"""Часть Ч8: диагностика (sales_drop, profit_drop, cash_gap, cost_growth). Контракты v1.2.2.

Импортировать как backend.diagnosis из корня репозитория."""
from .config import DiagnosisConfig
from .contract import rule_errors, schema_errors
from .data import DiagnosisData, prepare_data
from .hypotheses import build_hypotheses, library
from .service import (ANOMALY_MAP, DiagnosisError, DiagnosisResult, baseline_for, diagnose,
                      diagnose_from_anomaly, problem_type_for_anomaly)

__all__ = ["DiagnosisConfig", "DiagnosisData", "DiagnosisError", "DiagnosisResult", "ANOMALY_MAP",
           "baseline_for", "build_hypotheses", "diagnose", "diagnose_from_anomaly", "library",
           "prepare_data", "problem_type_for_anomaly", "rule_errors", "schema_errors"]
