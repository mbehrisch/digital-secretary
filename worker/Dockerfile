# Build context: the repository root. The worker uses the backend package for
# the domain, the DAO layer and intake, so both are installed.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --system --uid 10002 --home /app secretary
WORKDIR /app
COPY backend/pyproject.toml ./backend/
COPY backend/app ./backend/app
COPY worker/pyproject.toml ./worker/
COPY worker/secretary_worker ./worker/secretary_worker
RUN pip install --no-cache-dir ./backend ./worker
COPY modules ./modules
ENV SECRETARY_MODULES_DIR=/app/modules
USER secretary
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import time,sys; sys.exit(0 if time.time()-float(open('/tmp/worker-heartbeat').read())<120 else 1)"
CMD ["python", "-m", "secretary_worker.main"]
