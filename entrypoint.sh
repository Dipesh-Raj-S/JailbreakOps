#!/bin/sh
# Entrypoint: run Alembic migrations then start the API server.
# This ensures `docker compose up` alone is sufficient — no manual
# migration step needed for reproducibility.
set -e

echo "Running database migrations..."
alembic upgrade head || echo "WARNING: Migration failed — Postgres may not be ready yet. Tables may be missing."

echo "Starting API server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
