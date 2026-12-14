FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Install uv matching local lockfile generator version
COPY --from=ghcr.io/astral-sh/uv:0.12.7 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY manage.py ./
COPY config ./config
COPY apps ./apps
COPY templates ./templates
COPY static ./static
COPY data ./data
COPY scripts/start_prod.sh ./scripts/start_prod.sh

RUN sed -i 's/\r$//' /app/scripts/start_prod.sh \
    && chmod +x /app/scripts/start_prod.sh \
    && DJANGO_SECRET_KEY="build-time-collectstatic-only-key-0123456789abcdef0123456789" \
       DJANGO_ALLOWED_HOSTS="localhost" \
       python manage.py collectstatic --noinput \
    && useradd --create-home --shell /bin/sh appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

CMD ["/app/scripts/start_prod.sh"]
