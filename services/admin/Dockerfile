FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY services/admin/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY services/admin ./

ENV PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=admin_project.settings \
    NEW_RELIC_CONFIG_FILE=/app/newrelic.ini

EXPOSE 8001

# Collect static assets for whitenoise, then serve with gunicorn.
# Migrations are run via scripts/ensure_superuser.py (Railway preDeployCommand).
# New Relic APM wrapper is enabled automatically when NEW_RELIC_LICENSE_KEY is set.
CMD ["sh", "-c", "python manage.py collectstatic --noinput && newrelic-admin run-program gunicorn admin_project.wsgi --bind 0.0.0.0:${PORT:-8001}"]
