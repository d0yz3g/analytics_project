# Боевой образ (Часть Ч14): один сервис — фронтенд Ч11 (статика) + API Ч12 на одном адресе.
# Контекст сборки — корень репозитория:  docker build -f deploy/Dockerfile -t pulse .
# Образ разработки (backend/Dockerfile, docker-compose.yml) не меняется.

# ---- 1. Сборка фронтенда: режим http, адрес API пустой = тот же адрес (относительные пути /api/v1/…)
FROM node:22-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# схемы и реестры читаются сборкой из ../contracts (vite.config.ts, alias @contracts)
COPY contracts/ /src/contracts/
ENV VITE_API_MODE=http \
    VITE_API_BASE=""
RUN npm run build \
 && find dist -type f \( -name '*.js' -o -name '*.css' -o -name '*.html' -o -name '*.svg' -o -name '*.json' \) \
      -size +1k -exec gzip -9 -k {} +

# ---- 2. Бэкенд: Python 3.12 (паспорт, раздел 4), без тестовых пакетов
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PULSE_ENV=prod \
    COOKIE_SECURE=1 \
    JOB_WORKERS=1 \
    MALLOC_ARENA_MAX=2 \
    MALLOC_MMAP_THRESHOLD_=131072 \
    MALLOC_TRIM_THRESHOLD_=131072 \
    FRONTEND_DIST=/app/frontend_dist \
    CONTRACTS_DIR=/app/contracts
WORKDIR /app
COPY backend/requirements.txt deploy/constraints.txt /tmp/req/
RUN grep -vE '^(pytest|httpx)\b' /tmp/req/requirements.txt > /tmp/req/prod.txt \
 && pip install -r /tmp/req/prod.txt -c /tmp/req/constraints.txt \
 && rm -rf /tmp/req
COPY contracts/ contracts/
COPY backend/ backend/
COPY deploy/start.sh deploy/start.sh
COPY --from=frontend /src/frontend/dist/ frontend_dist/
# тесты и e2e в образ не нужны; кэш байткода — при сборке, чтобы старт на 0,1 CPU был быстрее
RUN rm -rf backend/*/tests backend/api/e2e \
 && find backend -name __pycache__ -prune -exec rm -rf {} + \
 && python -m compileall -q backend \
 && chmod +x deploy/start.sh \
 && useradd --system --uid 10001 --no-create-home pulse
USER pulse
EXPOSE 10000
CMD ["deploy/start.sh"]
