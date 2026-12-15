# Образ бэкенда для разработки (Ч12). Контекст сборки — корень репозитория.
# Боевой образ и деплой — Часть Ч14.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt
COPY contracts contracts
COPY backend backend
EXPOSE 8000
# Миграции до запуска сервера; модули импортируются как backend.* из /app.
CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && uvicorn backend.api.main:app --host 0.0.0.0 --port 8000"]
