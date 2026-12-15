# Колесо баланса на наборах Ч4 (правила 1.0, f7c3936d250a421f)

## Внесённые проблемы

| Набор | Проблема | Месяц | Ожидаемая/допустимые | Две самые низкие | Два наибольших падения | Итог |
|---|---|---|---|---|---|---|
| coffee | coffee_sales_drop_delivery | 2026-08 (до: 2026-07) | channels / revenue_streams | channels 3.9, customer_relationships 6.0 | channels −5.0, revenue_streams −1.6 | да |
| stroymat | stroymat_profit_drop_supplier_price | 2026-06 (до: 2026-05) | cost_structure / key_partners | key_activities 2.2, key_partners 3.8 | key_activities −7.8, cost_structure −3.0 | да |
| agency | agency_cash_gap_client_nonpayment | 2026-09 (до: 2026-03) | revenue_streams / customer_relationships | key_resources 0.0, customer_segments 3.8 | key_resources −7.6, revenue_streams −1.9 | да |
| mebel | mebel_cost_growth_logistics | 2026-05 (до: 2026-04) | cost_structure | cost_structure 3.0, revenue_streams 5.4 | cost_structure −4.5, revenue_streams −3.8 | да |
| cosmetics | cosmetics_sales_drop_premium_mix | 2026-09 (до: 2026-08) | revenue_streams / value_propositions | value_propositions 4.1, revenue_streams 5.4 | value_propositions −5.4, revenue_streams −3.9 | да |

## Нормальные события (порог падения 2.0 балла)

| Набор | Событие | Месяц | Проверяемые оси | Наибольшее падение | Итог | Справочно: по всем осям |
|---|---|---|---|---|---|---|
| coffee | summer_cold_drinks | 2026-07 | все | channels 0.1 | да | channels 0.1 |
| coffee | price_revision | 2026-01 | все | channels 0.2 | да | channels 0.2 |
| stroymat | winter_low_season | 2026-01 | все | channels 0.4 | да | channels 0.4 |
| stroymat | capex_loader | 2025-04 | все | key_resources 0.9 | да | key_resources 0.9 |
| stroymat | returns | — | — | не проверялось: событие без периода, по данным месяц не выделить (идёт постоянно) | — | — |
| agency | bonus_december | 2025-12 | все | channels 0.4 | да | channels 0.4 |
| agency | quarterly_dividends | 2024-04 | key_resources | key_resources 1.4 | да | key_resources 1.4 |
| agency | quarterly_dividends | 2024-07 | key_resources | — 0.0 | да | — 0.0 |
| agency | quarterly_dividends | 2024-10 | key_resources | key_resources 1.7 | да | key_resources 1.7 |
| agency | quarterly_dividends | 2025-01 | key_resources | key_resources 1.7 | да | revenue_streams 3.1 |
| agency | quarterly_dividends | 2025-04 | key_resources | key_resources 0.6 | да | channels 5.2 |
| agency | quarterly_dividends | 2025-07 | key_resources | — 0.0 | да | cost_structure 6.7 |
| agency | quarterly_dividends | 2025-10 | key_resources | key_resources 1.0 | да | key_activities 6.7 |
| agency | quarterly_dividends | 2026-01 | key_resources | key_resources 0.9 | да | channels 3.3 |
| mebel | capex_cnc | 2026-03 | все | channels 0.8 | да | channels 0.8 |
| mebel | loan | 2026-03 | все | channels 0.8 | да | channels 0.8 |
| cosmetics | december_peak | 2025-12 | все | revenue_streams 0.3 | да | revenue_streams 0.3 |
| cosmetics | march_8 | 2026-03 | все | key_partners 0.5 | да | key_partners 0.5 |
| cosmetics | sunscreen_summer | 2026-07 | все | channels 0.2 | да | channels 0.2 |
