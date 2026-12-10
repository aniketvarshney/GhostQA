FROM node:22-slim AS ui
WORKDIR /app
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ARG GHOSTQA_DEMO_ONLY=true
ARG GHOSTQA_DEMO_ALLOW_AI=false
ENV VITE_GHOSTQA_DEMO=$GHOSTQA_DEMO_ONLY VITE_GHOSTQA_DEMO_AI=$GHOSTQA_DEMO_ALLOW_AI
RUN npm run build

FROM caddy:2-alpine
COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=ui /app/dist /srv
