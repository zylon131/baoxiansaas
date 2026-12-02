ARG PYTHON_BASE=python:3.11-slim
FROM ${PYTHON_BASE} AS backend
WORKDIR /app
ARG GIT_SHA=local
ENV BUILD_SHA=${GIT_SHA}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 appuser
COPY --chown=appuser:appuser app app
COPY --chown=appuser:appuser migrations migrations
COPY --chown=appuser:appuser alembic.ini .
USER appuser
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

FROM backend AS mvp-demo
USER root
RUN install -d -o appuser -g appuser -m 0700 /var/lib/demo-objects /run/demo-parser
COPY --chown=appuser:appuser demo demo
USER appuser
CMD ["python", "-m", "uvicorn", "demo.entrypoint:create_demo_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--limit-concurrency", "16"]

FROM backend AS file-parser
USER root
RUN apt-get update && apt-get install -y --no-install-recommends clamav fonts-noto-cjk
RUN install -d -o appuser -g appuser -m 0750 /run/report-parser
USER appuser
CMD ["python", "-m", "app.reports.file_parser"]
