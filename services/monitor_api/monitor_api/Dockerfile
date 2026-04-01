FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gcc libpq-dev curl && rm -rf /var/lib/apt/lists/*
COPY packages/scrapemirror_core /app/packages/scrapemirror_core
RUN pip install --no-cache-dir -e /app/packages/scrapemirror_core
COPY services/monitor_api /app/services/monitor_api
RUN pip install --no-cache-dir -e /app/services/monitor_api
EXPOSE 8003
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8003"]
