# Multi-stage production Dockerfile for Swiggy NutriCircle AI (React + FastAPI + ML artifacts)
FROM node:22-alpine AS frontend-builder
WORKDIR /build/frontend_react
COPY frontend_react/package.json frontend_react/package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY frontend_react/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1

RUN useradd --create-home --shell /bin/bash appuser

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY prompts /app/prompts
COPY ml /app/ml
COPY backend /app/backend
COPY frontend /app/frontend
COPY --from=frontend-builder /build/frontend_react/dist /app/frontend_react/dist

RUN python -m ml.evaluation.run_evaluation \
    && chown -R appuser:appuser /app

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
