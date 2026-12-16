FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/

RUN mkdir -p /downloads && useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app /downloads

USER appuser

ENTRYPOINT ["python", "-m", "cli"]