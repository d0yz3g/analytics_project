# Pulse — срез репозитория на 15.12.2026 (финальный перед деплоем, проверен координатором)

Паспорт v1.2.7 (docs/PASSPORT_v1.2.7.md), контракты v1.2.6. Этот архив целиком загружается в приватный репозиторий GitHub (см. deploy/README_DEPLOY.md).

Прогон в этом срезе (Python, PostgreSQL 16): контракты + Ч5 + Ч9 + Ч18 + Ч19 — 465/465; Ч7 + Ч17 — 125/125; Ч6 + Ч8 — 366/366; Ч4 — 69/69; Ч12 + Ч14 — 106/106 (включая интеграцию на 5 наборах Ч4 и фиксацию транзакции до ответа). Фронтенд Ч11 — 68/68.

| Папка | Часть | Версия |
|---|---|---|
| contracts/ | Ч3 | v1.2.6 (паспорт v1.2.7) |
| data/ | Ч4 | v1.2.4 |
| backend/profile | Ч5 | v1.2.2 |
| backend/importer | Ч6 | v1.2.4 |
| backend/monitoring | Ч7 | v3.3 |
| backend/diagnosis | Ч8 | v1.2.5 |
| backend/reporting | Ч9 | v1.2.4 |
| frontend/ | Ч11 | v1.2.5 |
| backend/api, backend/migrations | Ч12 | финал + правки 13.12 и 15.12 |
| deploy/, backend/deploy, render.yaml | Ч14 | финал |
| backend/wheel | Ч17 | v1.2.3 |
| backend/triz | Ч18 | v1.1 |
| backend/llm | Ч19 | v1.1 |

Разработка: docker compose up --build. Облако: deploy/README_DEPLOY.md.
