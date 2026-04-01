FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev curl && rm -rf /var/lib/apt/lists/*

COPY packages/scrapemirror_core /app/packages/scrapemirror_core
RUN pip install --no-cache-dir -e /app/packages/scrapemirror_core

COPY services/crawler_api /app/services/crawler_api
RUN pip install --no-cache-dir -e /app/services/crawler_api

EXPOSE 8002
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002"]
