# Optional Dockerfile — Render can build directly from requirements.txt without
# this, but it's included for local Docker-based development or for deploying
# to any other container host.
FROM python:3.11-slim

WORKDIR /app

# System deps needed by PyMuPDF / psycopg2 / sentence-transformers wheel builds
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p uploads chroma_store

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
