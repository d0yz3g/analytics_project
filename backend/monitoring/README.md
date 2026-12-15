# backend/monitoring — показатели, отклонения, прогноз (Часть Ч7, контракты v1.2.4)

Импорт: `from backend.monitoring import run_monitoring, Company` (запуск из корня репозитория).

```python
res = run_monitoring(sales_rows, money_rows, Company(currency="KZT", opening_balance=1e6,
                                                      opening_balance_date="2024-01-01"))
res.indicators   # список Indicator v1.2.4 (29 ключей, period_complete)
res.anomalies    # список Anomaly v1.2.4 (expected — центр ожидания)
res.forecasts    # список Forecast v1.2.4 (method = внутреннее имя, backtest, beats_naive)
res.data_quality # счётчики строк, cogs_source, unit_cost_coverage, sales_count_source, order_id_coverage, заметки
res.low_volume   # правило малого объёма: {applies, mean_sales_count, months}
res.forecast_details  # внутреннее: проверка всех методов-кандидатов
res.table        # месяц × 29 ключей реестра
```

Вход: очищенные строки SaleRow (с order_id) и MoneyRow (с `cost_class`; если его нет,
применяется `category_map`, затем правило по умолчанию in→revenue, out→opex).

Реестр показателей (ключи, названия, единицы, better, formula_ru) модуль читает из
`contracts/registries/indicator_registry.json` при импорте; своей копии нет. Каталог контрактов —
`MONITORING_CONTRACTS`, по умолчанию `<корень репозитория>/contracts`; без файла реестра импорт
останавливается с понятной ошибкой. Формулы общие с диагностикой (R18).
Общие функции для Ч8 (импортировать, а не копировать):

```python
from backend.monitoring.prepare import (prepare_sales, choose_cogs_source,
                                        choose_sales_count_source, sales_count_by_period)
src = choose_sales_count_source(sales)            # "order_id" | "rows", один раз на компанию
cnt = sales_count_by_period(sales, periods, src)  # различные order_id + строки без order_id
```

| Файл | Назначение |
|---|---|
| registry.py | чтение реестра 29 показателей из контракта; свои списки ключей для отклонений, прогноза и знаковых рядов |
| prepare.py | защитная проверка строк, Company, выбор источника cogs и способа счёта продаж (R18), периоды, неполный месяц |
| indicators.py | таблица «месяц × показатель», записи Indicator (prev, yoy, period_complete) |
| anomalies.py | ожидание по истории (сезонное или по уровню), робастная σ, пороги, правило «остаток < 0», правило малого объёма |
| forecast.py | 5 методов, проверка скользящим началом, backtest и beats_naive по R10, интервал 80 % |
| service.py | run_monitoring: всё вместе |

Пороги отклонений (AnomalyConfig): z ≥ 3 / 4 / 5 и существенность ≥ 5 / 10 / 20 %
(для процентов 1 / 2 / 4 п.п.) для low / medium / high; в первый год пороги строже в 1,5 и 2 раза.
Малый объём: если среднее sales_count за последние 12 полных месяцев < 30, severity статистических
отклонений не выше low (`low_volume_sales=None` выключает; правило «остаток < 0» не ограничивается).
better реестра детектор не использует (R20).

Идентификатор отклонения (anomaly_id), detected_at и seen_at модуль не ставит: их даёт слой БД.

Тесты: `python -m pytest backend/monitoring/tests -q`. Пути по умолчанию: `contracts/` (схемы,
реестры, schema.sql; нужны всегда) и `data/sets/` (наборы Ч4); переопределяются `MONITORING_CONTRACTS`,
`MONITORING_SCHEMA_SQL`, `MONITORING_CH4_DATA`. Без данных Ч4 и schema.sql соответствующие тесты
пропускаются; тест общих правил с Ч8 пропускается, если `backend.diagnosis` не импортируется.

Качество на наборах Ч4:
`python3 -m experiments.monitoring.run_quality --data data --out experiments/monitoring/results`
