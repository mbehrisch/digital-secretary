FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --system --uid 10002 --home /app secretary
WORKDIR /app
COPY pyproject.toml ./
COPY secretary_worker ./secretary_worker
RUN pip install --no-cache-dir .
USER secretary
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import time,sys; sys.exit(0 if time.time()-float(open('/tmp/worker-heartbeat').read())<60 else 1)"
CMD ["python", "-m", "secretary_worker.main"]
