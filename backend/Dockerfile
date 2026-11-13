# PyroX backend image (Phase 11 deployment configuration).
#
# NOTE: Docker is not available on the dev machine that produced this
# file, so `docker build` / `docker compose up` verification is
# BLOCKED (recorded as such in DEVELOPMENT_PROGRESS.md) -- the config
# is written to the documented conventions of the stack, not claimed
# as run.
FROM python:3.13-slim

# Never bytecode-compile in the image, keep logs unbuffered so
# `docker logs` shows Django output immediately.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# System deps: libpq for psycopg, gcc only as a fallback for any
# wheel that needs building (psycopg[binary] ships wheels).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpq5 \
        gcc \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend/ /app/

# Static files are served by the app in dev; a production deploy
# should put a reverse proxy in front (see docs/DEPLOYMENT_GUIDE.md).
EXPOSE 8000

# The entrypoint runs migrations then serves with gunicorn (the
# production WSGI server; runserver is dev-only). For zero-downtime
# deploys split migrate into an init job instead.
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 60"]
