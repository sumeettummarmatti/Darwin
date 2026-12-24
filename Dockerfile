# HiRa: single container: API + kernel + built console + SQLite. Synthetic data only.
FROM node:22-alpine AS web
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci
COPY apps/web/ ./
RUN npm run build

FROM python:3.12-slim
# Reads pictures of bills inside this container (Tesseract, Apache-2.0).
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY core core
COPY mocks mocks
COPY tools tools
COPY bench bench
RUN pip install --no-cache-dir -e ".[match]"
# The chat's small sentence model runs inside this container. Its files are checked against fingerprints in the code.
ENV SETU_MATCH_MODEL=/opt/match-model
RUN python -m tools.fetch_match_model
COPY . .
COPY --from=web /web/dist apps/web/dist
ENV SETU_VAR=/app/var
EXPOSE 8000
# Some hosts choose the port and pass it as PORT; otherwise it is 8000.
CMD ["sh", "-c", "exec python -m uvicorn apps.api.server:app --host 0.0.0.0 --port ${PORT:-8000}"]
