# Данные для моков фронтенда (контракты v1.2.5), сборка 12.12.2026

Настоящие выходы модулей на пяти наборах Ч4 v1.2.3 (coffee, stroymat, agency, mebel, cosmetics).
Каждый объект проверен схемами /contracts v1.2.5 координатором 12.12.2026: ошибок 0.

- company.json, business_profile.json — Ч4 (company_id общий для всех файлов набора)
- indicators.json, anomalies.json, forecasts.json — мониторинг Ч7 v3.2 (/indicators, /anomalies, /forecast)
- uploads.json — UploadReport импорта Ч6 v1.2.3 по файлам набора (/uploads)
- wheel_snapshots.json, wheel_preliminary.json — колесо Ч17 v1.2.3 (/wheel/snapshots/...): metric, value, none_reason_ru заполнены
- diagnoses.json — диагностика Ч8 v1.2.5 (тексты гипотез по реестру v1.2.5) (/diagnoses/{id}); у каждого набора своя проблема
- reports.json — отчёты Ч9 v1.2.4 по этим диагностикам (/diagnoses/{id}/report), diagnosis_id совпадает
- indicator_registry.json — реестр 29 показателей с better и formula_ru (/indicators/registry)

ТРИЗ-гипотез пока нет (Ч18 не сделан) — используйте contracts/examples. Названия товаров, клиентов и каналов вымышленные.
