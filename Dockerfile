FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
WORKDIR /app
COPY pyproject.toml alembic.ini ./
COPY backend ./backend
COPY benchmarks ./benchmarks
RUN pip install --no-cache-dir . && playwright install --with-deps chromium \
    && useradd -m ghostqa && mkdir /app/artifacts && chown ghostqa:ghostqa /app/artifacts
USER ghostqa
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn backend.app.main:app --host 0.0.0.0 --port 8000"]
