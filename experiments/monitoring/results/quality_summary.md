# Мониторинг (Ч7): качество на наборах Ч4

Данные: `data`, генератор 1.1.0, контракты 1.2.1.

## 1. Показатели против reference/monthly_actual.csv (допуск 0,01; пустая ячейка = не выдан)

| Набор | Источник cogs | Счёт продаж | Ключей реестра сверено | Ячеек «пусто = пусто» | Макс. расхождение | Неполный месяц | Итог |
|---|---|---|---|---|---|---|---|
| coffee | unit_cost (1.0000) | rows (0.0000) | 29/29 | 214 | 0.0000 | — | сходится |
| stroymat | unit_cost (1.0000) | order_id (1.0000) | 29/29 | 15 | 0.0000 | — | сходится |
| agency | money (0.0000) | order_id (1.0000) | 29/29 | 15 | 0.0000 | — | сходится |
| mebel | unit_cost (1.0000) | order_id (0.9799) | 29/29 | 15 | 0.0000 | — | сходится |
| cosmetics | unit_cost (1.0000) | order_id (1.0000) | 29/29 | 15 | 0.0000 | — | сходится |

## 2. Отклонения

### 2.1 Внесённые проблемы

| Набор | Проблема | Начало | Месяц | Ожидается | Найдено (уровень) | z детектора | Другие срабатывания в месяце | Без сезонности |
|---|---|---|---|---|---|---|---|---|
| coffee | sales_drop | 2026-08 | 2026-08 | revenue down | да (medium) | 5.30 | avg_check down, cogs down, opex down, units_sold down | да |
| stroymat | profit_drop | 2026-06 | 2026-06 | profit down | да (medium) | 4.61 | cost_to_revenue_pct up, gross_margin_pct down, profit_margin_pct down | нет |
| agency | cash_gap | 2026-04 | 2026-09 | cash_balance down | да (high) | правило | — | да |
| mebel | cost_growth | 2026-05 | 2026-05 | opex up | нет | 0.64 | profit down | нет |
| cosmetics | sales_drop | 2026-09 | 2026-09 | revenue down | да (high) | 7.09 | avg_check down, cash_out down, cogs down, gross_margin_pct up, profit down | нет |

### 2.2 Ложные срабатывания до начала проблемы

R20: тревога — против хорошего направления реестра, «лучше» — по нему, нейтр. — better = null.

| Набор | До месяца | Срабатываний / проверок | Доля | low / medium / high | тревога / лучше / нейтр. | В месяцы нормальных событий | Без сезонности | Без правила малого объёма: low / medium / high |
|---|---|---|---|---|---|---|---|---|
| coffee | 2026-08 | 9/286 | 0.0315 | 9 / 0 / 0 | 3 / 3 / 3 | 2 | 7/286 | 9 / 0 / 0 |
| stroymat | 2026-06 | 7/280 | 0.0250 | 5 / 0 / 2 | 1 / 5 / 1 | 3 | 4/280 | 5 / 0 / 2 |
| agency | 2026-04 | 28/252 | 0.1111 | 28 / 0 / 0 | 14 / 12 / 2 | 1 | 17/252 | 14 / 5 / 9 |
| mebel | 2026-05 | 9/266 | 0.0338 | 4 / 1 / 4 | 4 / 4 / 1 | 0 | 4/266 | 4 / 1 / 4 |
| cosmetics | 2026-09 | 8/322 | 0.0248 | 6 / 1 / 1 | 2 / 4 / 2 | 0 | 21/322 | 6 / 1 / 1 |

Правило малого объёма (среднее sales_count за 12 полных месяцев < 30 → severity не выше low): coffee 1029.2; stroymat 807.9; agency 12.9 — действует; mebel 195.5; cosmetics 3897.2.

### 2.3 Нормальные события

| Набор | Событие | Месяц | Сработало | Ложных |
|---|---|---|---|---|
| coffee | summer_cold_drinks | 2026-07 | — | 0 |
| coffee | price_revision | 2026-01 | cogs up (low), revenue up (low) | 2 |
| stroymat | winter_low_season | 2026-01 | avg_check up (low), cost_to_revenue_pct down (high), profit_margin_pct up (high) | 3 |
| stroymat | capex_loader | 2025-04 | — | 0 |
| stroymat | returns | без месяца | — | — |
| agency | bonus_december | 2025-12 | cash_out up (low) | 1 |
| agency | quarterly_dividends | без месяца | — | — |
| mebel | capex_cnc | 2026-03 | — | 0 |
| mebel | loan | 2026-03 | — | 0 |
| cosmetics | december_peak | 2025-12 | — | 0 |
| cosmetics | march_8 | 2026-03 | — | 0 |
| cosmetics | sunscreen_summer | 2026-07 | — | 0 |

С сезонным предсказателем: проблем найдено точно 4 из 5 (есть срабатывание в месяце проблемы: 5); ложных до начала проблем 61 из 1406 проверок (доля 0.0434; уровня medium и high 9); нормальных событий с ложным срабатыванием 3 из 10.

Без сезонного предсказателя: проблем найдено точно 2 из 5 (есть срабатывание в месяце проблемы: 4); ложных до начала проблем 53 из 1406 проверок (доля 0.0377; уровня medium и high 6); нормальных событий с ложным срабатыванием 6 из 10.

Без правила малого объёма: проблем найдено точно 4 из 5 (есть срабатывание в месяце проблемы: 5); ложных до начала проблем 61 из 1406 проверок (доля 0.0434; уровня medium и high 23); нормальных событий с ложным срабатыванием 3 из 10.

## 3. Прогноз: MAE / MAE наивной модели (медиана по рядам; < 1 — лучше наивной)

| Метод | Весь ряд | До начала проблемы |
|---|---|---|
| выбранный метод | 0.504 | 0.352 |
| holt_damped | 0.864 | 0.765 |
| holt_winters | 0.521 | 0.364 |
| naive | 1.000 | 1.000 |
| seasonal_adj | 0.602 | 0.393 |
| seasonal_naive | 0.751 | 0.659 |

Доля рядов, где выбранный метод лучше наивного: весь ряд 0.971 (рядов 35), до начала проблемы 0.971 (рядов 35).

### Выбранные методы (весь ряд; method и backtest — как в контракте Forecast)

| Набор | Показатель | method | MAE | MAE наивной | sMAPE | beats_naive |
|---|---|---|---|---|---|---|
| coffee | revenue | holt_winters | 760290.37 | 992352.52 | 5.96 | да |
| coffee | cogs | holt_winters | 229802.60 | 302898.77 | 5.98 | да |
| coffee | opex | naive | 167915.72 | 167915.72 | 3.70 | нет |
| coffee | profit | holt_winters | 369329.88 | 732415.40 | 10.24 | да |
| coffee | cash_in | holt_winters | 635448.60 | 948744.44 | 4.96 | да |
| coffee | cash_out | holt_winters | 357165.79 | 911472.77 | 2.91 | да |
| coffee | net_cash_flow | seasonal_naive | 474772.08 | 732047.40 | 85.96 | да |
| stroymat | revenue | holt_winters | 5989726.58 | 30981517.41 | 5.22 | да |
| stroymat | cogs | seasonal_adj | 5785577.19 | 25564403.94 | 6.37 | да |
| stroymat | opex | seasonal_adj | 407313.46 | 1016714.03 | 3.30 | да |
| stroymat | profit | seasonal_adj | 4237309.01 | 9838276.48 | 34.21 | да |
| stroymat | cash_in | holt_winters | 6693467.33 | 27717740.81 | 6.52 | да |
| stroymat | cash_out | seasonal_adj | 6843924.35 | 28809168.22 | 5.50 | да |
| stroymat | net_cash_flow | holt_winters | 5694525.54 | 11999708.45 | 62.57 | да |
| agency | revenue | holt_damped | 2298929.48 | 3164955.89 | 16.17 | да |
| agency | cogs | holt_winters | 135473.20 | 249336.07 | 17.45 | да |
| agency | opex | seasonal_adj | 95667.62 | 427495.93 | 0.99 | да |
| agency | profit | holt_damped | 2382675.56 | 3829426.35 | 139.02 | да |
| agency | cash_in | holt_damped | 4004014.72 | 4497027.67 | 30.26 | да |
| agency | cash_out | seasonal_adj | 621971.99 | 3929328.67 | 3.59 | да |
| agency | net_cash_flow | holt_damped | 5046299.57 | 6277874.97 | 185.73 | да |
| mebel | revenue | holt_winters | 5826425.18 | 12472992.26 | 12.27 | да |
| mebel | cogs | holt_winters | 2993903.68 | 6482916.66 | 12.07 | да |
| mebel | opex | holt_damped | 1876902.05 | 1925177.50 | 9.13 | да |
| mebel | profit | holt_winters | 3016215.52 | 5668736.02 | 115.77 | да |
| mebel | cash_in | seasonal_adj | 6799895.56 | 11477866.04 | 13.32 | да |
| mebel | cash_out | holt_winters | 5012655.42 | 10461459.90 | 9.74 | да |
| mebel | net_cash_flow | seasonal_naive | 4599707.11 | 9302596.39 | 128.76 | да |
| cosmetics | revenue | seasonal_adj | 4089219.73 | 8159693.26 | 14.20 | да |
| cosmetics | cogs | seasonal_adj | 1933722.53 | 3753959.97 | 15.05 | да |
| cosmetics | opex | holt_winters | 650318.44 | 871537.96 | 7.37 | да |
| cosmetics | profit | seasonal_adj | 1771701.12 | 4633177.37 | 36.22 | да |
| cosmetics | cash_in | holt_winters | 4837251.82 | 7750752.04 | 16.06 | да |
| cosmetics | cash_out | holt_winters | 2339537.78 | 4520286.70 | 8.33 | да |
| cosmetics | net_cash_flow | seasonal_naive | 2443165.73 | 4861280.32 | 121.52 | да |
