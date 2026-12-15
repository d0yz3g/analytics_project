"""Настройки диагностики. Все пороги заданы экспертно [допущение] и проверяются
прогоном experiments/diagnosis/run_quality.py (раздел «чувствительность»)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DiagnosisConfig:
    # --- статус ухудшения ---
    z_threshold: float = 2.5          # |z| отклонения от ожидания (в сторону ухудшения)
    materiality_pct: float = 5.0      # и не меньше 5 % от ожидания
    cost_materiality_pct: float = 10.0  # cost_growth: не меньше 10 % [допущение, подобрано на наборах Ч4]
    first_year_z_factor: float = 1.5  # нет сезонной истории для перехода: пороги строже, как в Ч7
    first_year_mat_factor: float = 2.0
    profit_materiality_rev_pct: float = 1.0  # прибыль: отклонение >= 1 % выручки базы
    cash_runway_months: float = 1.0   # cash_gap: запас денег меньше месяца операционных выплат
    min_sigma_rel: float = 0.02       # нижняя граница σ в логарифмах (2 %)
    min_residuals: int = 6            # сколько прошлых ошибок нужно для σ
    use_seasonality: bool = True      # False: абляция «без сезонности»
    # --- горячие точки ---
    top_k_per_dimension: int = 3
    min_dimension_coverage: float = 0.5   # разрез берём, если поле заполнено у >= 50 % суммы
    member_ratio_clip: tuple[float, float] = (0.5, 2.0)  # сезонный коэффициент участника
    # --- клиенты ---
    regular_months: int = 3           # «регулярный» клиент: покупал в 2 из 3 месяцев до периода
    regular_min_hits: int = 2
    key_customer_share_pct: float = 10.0
    receivables_lookback: int = 6     # cash_gap: окно дебиторки, месяцев
    receivables_history: int = 12     # окно «привычной» доли оплаты
    # --- платежи ---
    large_payment_factor: float = 2.0     # месяц статьи > 2 × медианы за 12 мес -> излишек «разовый»
    large_payment_history: int = 12
    # --- эластичность расходов к выручке ---
    elasticity_history: int = 24
    fixed_cv_strict: float = 0.10
    fixed_cv_loose: float = 0.30
    fixed_corr: float = 0.5
