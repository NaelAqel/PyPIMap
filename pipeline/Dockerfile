FROM docker.io/library/python:3.12-slim

WORKDIR /app

# Install compilation tools needed for heavy libraries like DuckDB/Pandas.
# Chromium and fonts are for report PDF/PNG rendering in the report script.
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    g++ \
    chromium \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

COPY pipeline/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Container logs will stream immediately to stdout without buffering
ENV PYTHONUNBUFFERED=1

CMD ["python", "-u", "-m", "pipeline.etl"]