FROM node:22-bookworm-slim AS dashboard
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig*.json frontend/vite.config.ts ./
COPY frontend/src ./src
COPY frontend/public ./public
RUN npm run build

FROM python:3.12-slim-trixie AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --no-create-home lab
COPY app ./app
COPY data/synthetic_lab_results.csv ./data/
COPY --from=dashboard /web/dist ./static
USER lab
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ['PORT']+'/ready', timeout=4).close()"
CMD ["sh", "-c", "exec uvicorn app.production:app --host 0.0.0.0 --port \"$PORT\" --no-access-log"]

FROM runtime AS worker
USER root
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client-17 \
    && rm -rf /var/lib/apt/lists/* && install -d -m 700 -o lab /queue
USER lab
HEALTHCHECK NONE
CMD ["python", "-m", "app.worker", "--root", "/queue"]

FROM runtime AS web
