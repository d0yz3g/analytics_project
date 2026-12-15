# backend/diagnosis — диагностика (Часть Ч8), контракты v1.2.2

Импорт из корня репозитория: `from backend.diagnosis import prepare_data, diagnose`.

```python
data = prepare_data(sales_rows, money_rows, company)        # SaleRow (с order_id), MoneyRow (с cost_class), Company
res = diagnose(data, "sales_drop", "2026-08", "prev_period", profile_answers, profile_version=1)
res.diagnosis    # контракт Diagnosis v1.2.2: assessment, decomposition_target, hot_spots[].measure
                 # (summary_ru = null, тексты делает Ч9)
res.assessment   # внутренняя оценка: поля diagnosis.assessment + status_ru, dimensions_used, profile_used,
                 # dimension_scores, hypotheses_detail, expected_without_seasonality, полные expected и hot_spots_detail
res.facts        # числа сценария для Ч9 (названия реальные: псевдонимы ставит слой llm)
diagnose_from_anomaly(data, anomaly)                        # trigger = auto по Anomaly из Ч7
```

| Файл | Назначение |
|---|---|
| config.py | пороги DiagnosisConfig |
| data.py | проверка строк и правила R18 — backend.monitoring.prepare (Ч7 v3); месячные агрегаты по реестру |
| seasonal.py | ожидание и σ: модели none / seasonal / drift, выбор по наименьшему σ |
| profile_ctx.py | влияние профиля (resolve_impact Ч5): разрезы, поднятие гипотез, приоритет статей |
| hotspots.py | вклад участников, порядок разрезов; строки hot_spots и hot_spots_detail |
| scenarios.py | четыре сценария: разложение, точки, факты, статус; measure по R17 (HOT_SPOT_MEASURE) |
| hypotheses.py | правила гипотез; библиотека и тексты — contracts/registries/hypotheses.json (локальной копии нет); text_ru = шаблон реестра после подстановки {member} (render_text) |
| service.py | diagnose, diagnose_from_anomaly, сборка контракта |
| contract.py | проверка по JSON Schema v1.2.2 и правилам R3, R4, R5, R17 |

Контракт v1.2.2:
- `decomposition_target`: headline.change_abs для sales_drop, profit_drop, cost_growth; для cash_gap —
  отклонение чистого потока окна от ожидаемого (facts.dev). Сумма факторов = decomposition_target (R4).
- `profit_drop`: факторы revenue = ΔR, cogs = −Δcogs, opex = −Δopex, tax = −Δtax.
- `hot_spots[].measure` (R17): sales_drop → revenue; profit_drop: product, customer, channel → gross_profit,
  category, counterparty → cost; cash_gap: customer → unpaid, counterparty → inflow, category → cost;
  cost_growth → cost.
- `assessment.expected`: expected, sigma, z, method, scale (log | diff), dev_abs = actual − expected, dev_pct.
- R18: источник cogs и счёт продаж — функции Ч7 v3 (backend.monitoring.prepare: choose_cogs_source,
  choose_sales_count_source, sales_count_by_period; order_id переносит prepare_sales). Своих копий нет.
- active_customers = NaN во всех месяцах, если customer пуст во всех строках компании (как Ч7 и эталон Ч4);
  разрезы, гипотезы и недоплаты по клиентам при этом не строятся.
- months_of_cash = 0 при отрицательном остатке.
- cash_gap с окном 12 месяцев (база «тот же месяц прошлого года»): ожидание без тренда, метод activity:none,
  assessment.expected.dev_abs = decomposition_target. С окном 1 месяц тренд или сезонность остаются, и dev_abs
  отличается от decomposition_target на сезонную поправку: владельцу показывать decomposition_target.

Статусы assessment.status: confirmed, expected_change, not_significant, no_deterioration, insufficient_history.

Каталог контрактов: `contracts/` в корне репозитория или переменная `DIAGNOSIS_CONTRACTS`.
Тесты: `python -m pytest backend/diagnosis/tests -q` (тесты на наборах Ч4 ищут `data/sets/ground_truth.json`,
путь можно задать `DIAGNOSIS_CH4_DATA`).
Качество: `python3 -m experiments.diagnosis.run_quality --data data --out experiments/diagnosis/results`
(пишет quality.json, quality_summary.md, examples/<problem_id>.json и examples/diagnosis.<problem_id>.example.json).
