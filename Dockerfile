FROM python:3.12-slim

WORKDIR /srv

# psycopg2-binary needs libpq at runtime; build tools only needed transiently.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .

RUN useradd --create-home --uid 1000 appuser
USER appuser

EXPOSE 8000

# Run migrations, then start the API. In a real deployment this would be a
# separate init container/job; kept inline here for a one-command local run.
CMD ["sh", "-c", "python -m alembic upgrade head && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"]
