FROM python:3.11-slim

WORKDIR /app

# System deps (psycopg2 needs these)
RUN apt-get update && apt-get install -y \
    gcc \
    libpq-dev \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "connector_agent.main:app", "--host", "0.0.0.0", "--port", "8000"]