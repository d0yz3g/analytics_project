# Ч9: примеры отчётов и проверка чисел

Вход: contracts/examples/diagnosis.*.example.json (Diagnosis, выход Ч8). Схема: contracts/report.schema.json (schema_version 1.0).

| Пример | Тип | Чисел в тексте | Сверено | Фактов в trace | из Diagnosis (без assessment) | из Diagnosis.assessment | assessment = null: сверено | Схема Report | verification.ok |
|---|---|---|---|---|---|---|---|---|---|
| agency_cash_gap_client_nonpayment | cash_gap | 108 | 108 | 69 | 49 | 20 | 78 | да | True |
| coffee_sales_drop_delivery | sales_drop | 80 | 80 | 39 | 27 | 12 | 47 | да | True |
| cosmetics_sales_drop_premium_mix | sales_drop | 116 | 116 | 58 | 36 | 22 | 63 | да | True |
| mebel_cost_growth_logistics | cost_growth | 99 | 99 | 50 | 34 | 16 | 58 | да | True |
| stroymat_profit_drop_supplier_price | profit_drop | 92 | 92 | 43 | 31 | 12 | 59 | да | True |

## Искажения чисел (строгая проверка)

| Искажение | Попыток | Поймано | Доля |
|---|---|---|---|
| последний разряд +1 | 255 | 255 | 100,0 % |
| последний разряд −1 | 255 | 255 | 100,0 % |
| значение ×1,1 | 249 | 249 | 100,0 % |
| добавленное число | 74 | 74 | 100,0 % |
| всего | 833 | 833 | 100,0 % |

Округление: ROUND_HALF_UP от десятичной записи; строгая проверка принимает только такое округление (7 861 964,5 → «7 861 965»); каждый факт, объявленный абзацем, обязан в нём показаться. Искажаются все числа всех абзацев разделов; добавленное число — по одному на абзац (random.Random(9)).

### Не пойманные искажения

Нет.
