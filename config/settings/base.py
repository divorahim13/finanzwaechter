"""Base Django settings for FinanzWaechter.

All environment-specific modules (local, test, production) import from this module.
Audit timestamps are stored in UTC; display formatting converts to Europe/Berlin.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or secrets.token_hex(32)

DEBUG = False

ALLOWED_HOSTS: list[str] = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.accounts.apps.AccountsConfig",
    "apps.imports.apps.ImportsConfig",
    "apps.reconciliation.apps.ReconciliationConfig",
    "apps.reviews.apps.ReviewsConfig",
    "apps.reporting.apps.ReportingConfig",
    "apps.demo.apps.DemoConfig",
    "apps.web.apps.WebConfig",
    "apps.api.apps.ApiConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.web.middleware.ContentSecurityPolicyMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


def _build_database_config() -> dict[str, object]:
    """Build PostgreSQL configuration from DATABASE_URL (Neon/Railway) or POSTGRES_* vars."""
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if db_url:
        parsed = urlparse(db_url)
        query = parse_qs(parsed.query)
        options: dict[str, str] = {}
        sslmode = query.get("sslmode", [""])[0]
        if sslmode:
            options["sslmode"] = sslmode
        channel_binding = query.get("channel_binding", [""])[0]
        if channel_binding:
            options["channel_binding"] = channel_binding
        hostname = parsed.hostname or "127.0.0.1"
        is_pooled = "-pooler" in hostname
        cfg: dict[str, object] = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote(parsed.path.lstrip("/")),
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": hostname,
            "PORT": str(parsed.port or 5432),
            "CONN_MAX_AGE": 0 if is_pooled else 60,
            "CONN_HEALTH_CHECKS": True,
            "ATOMIC_REQUESTS": False,
        }
        if is_pooled:
            cfg["DISABLE_SERVER_SIDE_CURSORS"] = True
        if options:
            cfg["OPTIONS"] = options
        return cfg

    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "finanzwaechter"),
        "USER": os.environ.get("POSTGRES_USER", "fw_dev"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.environ.get("POSTGRES_PORT", "55433"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
        # Explicit short transaction.atomic() blocks are used after Pandas completes.
        "ATOMIC_REQUESTS": False,
    }


DATABASES = {"default": _build_database_config()}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "de"
LANGUAGES = [
    ("de", "Deutsch"),
    ("en", "English"),
]

TIME_ZONE = "UTC"
DISPLAY_TIME_ZONE = "Europe/Berlin"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Session & Cookie hardening defaults
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# Upload envelope guard for two 5 MiB CSVs plus multipart headers
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# Domain constants (FW-1 / DE-1)
FW_RULE_VERSION = "FW-1"
FW_IMPORT_PROFILE = "DE-1"
FW_MAX_FILE_BYTES = 5 * 1024 * 1024
FW_MAX_DATA_ROWS = 10_000
FW_MAX_PERIOD_DAYS = 31
FW_DEMO_SESSION_TTL_MINUTES = 30
FW_APP_VERSION = os.environ.get("FW_APP_VERSION", "1.0.0")

REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.api.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/minute",
        "user": "300/minute",
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "FinanzWaechter API",
    "DESCRIPTION": (
        "Synthetic transaction reconciliation API (contract v1). "
        "All money values are signed 64-bit integer cents with explicit currency EUR."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "safe": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "safe",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}
