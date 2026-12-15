# Качество диагностики на наборах Ч4

| Вариант | Найдено (осн. база) | Найдено (обе базы) | Статус | Фактор | Точка top-1 в разрезе | Точка top-1 в списке | Участник top-1 в списке | Гипотеза top-1 | top-3 | Ложные срабатывания | Нормальные события |
|---|---|---|---|---|---|---|---|---|---|---|---|
| full | 1.0 | 0.9 | 1.0 | 1.0 | 1.0 | 0.8 | 1.0 | 1.0 | 1.0 | 9/696 (0.0129) | 0/78 |
| no_profile | 0.8 | 0.7 | 1.0 | 1.0 | 0.8 | 0.6 | 0.6 | 0.8 | 0.8 | 9/696 (0.0129) | 0/78 |
| no_seasonality | 0.2 | 0.2 | 0.4 | 0.8 | 1.0 | 0.8 | 1.0 | 1.0 | 1.0 | 13/696 (0.0187) | 3/78 |

## Внесённые проблемы (вариант full)

| Проблема | База | Статус | z | Фактор | Точка в разрезе | Место в списке | Гипотеза | Найдено |
|---|---|---|---|---|---|---|---|---|
| coffee_sales_drop_delivery | prev_period (осн.) | confirmed | -3.07 | volume | да | 1 | 1 | да |
| coffee_sales_drop_delivery | same_period_last_year | confirmed | -5.62 | volume | да | 1 | 1 | да |
| stroymat_profit_drop_supplier_price | prev_period (осн.) | confirmed | -4.17 | cogs | да | 1 | 1 | да |
| stroymat_profit_drop_supplier_price | same_period_last_year | confirmed | -6.40 | cogs | да | 1 | 1 | да |
| agency_cash_gap_client_nonpayment | same_period_last_year (осн.) | confirmed | -0.78 | inflow | да | 7 | 1 | да |
| agency_cash_gap_client_nonpayment | prev_period | confirmed | -0.61 | inflow | нет | None | 1 | нет |
| mebel_cost_growth_logistics | prev_period (осн.) | confirmed | 4.26 | category_growth | да | 1 | 1 | да |
| mebel_cost_growth_logistics | same_period_last_year | confirmed | 2.54 | category_growth | да | 1 | 1 | да |
| cosmetics_sales_drop_premium_mix | prev_period (осн.) | confirmed | -5.78 | mix | да | 1 | 1 | да |
| cosmetics_sales_drop_premium_mix | same_period_last_year | confirmed | -5.35 | mix | да | 1 | 1 | да |

## Ложные срабатывания по сценариям (full)

| Сценарий | Запусков | Ложных | Доля |
|---|---|---|---|
| sales_drop | 174 | 3 | 0.0172 |
| profit_drop | 174 | 1 | 0.0057 |
| cash_gap | 174 | 2 | 0.0115 |
| cost_growth | 174 | 3 | 0.0172 |

Ложные срабатывания (full): agency 2025-05 sales_drop prev_period; agency 2025-07 sales_drop prev_period; agency 2025-07 profit_drop prev_period; mebel 2026-01 cash_gap prev_period; cosmetics 2025-01 sales_drop prev_period; cosmetics 2025-01 cash_gap prev_period; cosmetics 2026-03 cost_growth prev_period; cosmetics 2026-05 cost_growth prev_period; cosmetics 2026-05 cost_growth same_period_last_year

## Чувствительность к порогу z (full)

| z | Найдено (осн.) | Найдено (обе) | Ложные |
|---|---|---|---|
| 2.0 | 1.0 | 0.9 | 12/696 (0.0172) |
| 2.5 | 1.0 | 0.9 | 9/696 (0.0129) |
| 3.0 | 1.0 | 0.8 | 5/696 (0.0072) |

## Сравнение с прошлым пакетом (контракты v1.0, данные Ч4 v1.0)

Прогон на контрактах v1.2.2 и данных Ч4 v1.2.1 дал те же числа во всех трёх вариантах:
сводка по внесённым проблемам, статусы и z по каждой проверке, список ложных срабатываний (9 из 696),
статусы на нормальных событиях (0 из 78) и чувствительность к порогу z совпадают с прошлым пакетом.
Все диагностики прогона (2 088 на чистых месяцах и 30 на внесённых проблемах) проходят схему
Diagnosis v1.2.2 и правила R3–R5, R17.

Повторный прогон с мониторингом Ч7 v3 (R18 из Ч7, active_customers = NaN без клиентов) дал тот же
quality.json и те же examples, байт в байт.

## cash_gap с окном 12 месяцев: ожидание без тренда (04.12.2026)

Соседние 12-месячные окна делят 11 месяцев, поэтому тренд (drift) по ним поглощал затяжной разрыв.
Теперь для окна в 12 месяцев ожидание базовое (прошлогоднее окно × k, метод activity:none), и
assessment.expected.dev_abs = decomposition_target. Для окна в 1 месяц сезонная поправка остаётся.
Прогон: сводки, статусы чистых месяцев (9 из 696 ложных), нормальные события и чувствительность к z
не изменились во всех трёх вариантах. Изменилась одна проверка: agency, база «тот же месяц прошлого
года» — статус confirmed прежний, z −0,78 → −1,70, dev_abs −11 325 022 → −30 923 215 (= decomposition_target).
