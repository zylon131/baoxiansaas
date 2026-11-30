ARG PYTHON_BASE=python:3.11-slim
FROM ${PYTHON_BASE}
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 appuser
COPY --chown=appuser:appuser app app
COPY --chown=appuser:appuser migrations migrations
COPY --chown=appuser:appuser alembic.ini .
USER appuser
CMD ["python", "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
