# Pulse — фронтенд (Ч11), контракты v1.2.3

React 19 + TypeScript + Tailwind CSS 4 + Vite + TanStack Query + Recharts. Все 13 страниц Ч2 (P01–P13)
работают через API раздела 11 паспорта v1.2.3: на моках (по умолчанию) или на настоящем бэкенде.

## Запуск

```bash
npm install
npm run dev              # http://localhost:5173, API на моках
npm test                 # Vitest: контракты (Ajv), правила R1–R22, страницы
npm run typecheck
npm run build
npm run contracts:types  # пересобрать src/contracts/generated.ts из ../contracts/*.schema.json
VITE_API_MODE=http VITE_API_BASE=https://host npm run dev   # настоящий бэкенд (/api/v1, cookie)
```

`/contracts` лежит в корне репозитория рядом с `/frontend` (паспорт, раздел 5) и подключён псевдонимом `@contracts`:
схемы, реестры и примеры читаются оттуда, во фронтенд не копируются.

## Структура

```
src/
  contracts/generated.ts   типы, сгенерированные из JSON Schema (не править вручную)
  contracts/validate.ts    Ajv 2020 + ajv-formats, все схемы по $id
  contracts/labels.ts      подписи кодов для интерфейса; questionnaire.ts — 9 вопросов анкеты
  api/routes.ts            таблица путей раздела 11 (метод, тело, схема ответа по статусу)
  api/client.ts            функция на каждый путь; api/transport.ts — HTTP и общий тип ошибки ApiError
  mocks/server.ts          мок-сервер всех путей; в dev и тестах каждый ответ сверяется со схемой
  mocks/datasets/          пять демо-компаний Ч8 (кофейня, косметика, стройматериалы, мебель, агентство)
  mocks/engine/            имитация monitoring, wheel/triz, diagnosis, reporting
  mocks/importer.ts        имитация importer: UploadPreview, ColumnMapping (R21), коды проблем
  pages/                   P01–P13 и тесты страниц
```

## Моки

* Демо-доступ: кнопка «Демо-доступ (моки)» на странице входа (`demo@pulse.test` / `demo-pulse-2026`).
* Панель моков (значок колбы справа внизу, от 640 px): набор демо-компании, сценарии
  `normal | slow | error | llm_down | report_error`, сброс. Сценарий можно задать и параметром `?mock=`.
* Состояние — в `localStorage` (`pulse.mock.db.v3`, набор — `pulse.mock.dataset`).
