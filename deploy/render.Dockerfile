FROM node:22-slim AS ui
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_GHOSTQA_DEMO=true VITE_GHOSTQA_DEMO_AI=false
RUN npm run build

FROM caddy:2-alpine AS proxy

FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
WORKDIR /app
COPY pyproject.toml alembic.ini ./
COPY backend ./backend
COPY benchmarks ./benchmarks
RUN pip install --no-cache-dir . && playwright install --with-deps chromium \
    && useradd -m ghostqa && mkdir /app/artifacts && chown ghostqa:ghostqa /app/artifacts
COPY --from=proxy /usr/bin/caddy /usr/local/bin/caddy
COPY --from=ui /app/dist /srv
COPY deploy/render.Caddyfile deploy/render-start.sh /app/deploy/
USER ghostqa
CMD ["bash", "/app/deploy/render-start.sh"]
