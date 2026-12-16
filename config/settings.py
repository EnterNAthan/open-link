import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from config.env import env_bool, load_env_file

BASE_DIR = Path(__file__).resolve().parent.parent
load_env_file(BASE_DIR / ".env")

SECRET_KEY = os.environ.get("APP_SECRET", "")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "APP_SECRET est absent. Ajoutez-le dans le fichier .env ou dans l'environnement. "
        'Pour en générer un : python -c "import secrets; print(secrets.token_urlsafe(48))"'
    )

DATA_DIR = Path(os.environ.get("DATA_DIR") or BASE_DIR / "data").resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

DRY_RUN = env_bool("DRY_RUN", False)
# Leads collected longer ago than this are erased every day, unless marked "keep".
_retention = os.environ.get("LEAD_RETENTION_DAYS", "").strip() or "180"
if not _retention.isascii() or not _retention.isdigit() or int(_retention) < 1:
    raise ImproperlyConfigured(
        "LEAD_RETENTION_DAYS doit être un nombre entier de jours, supérieur ou égal à 1 "
        f"(valeur reçue : « {_retention} »). Un nombre plus petit effacerait tous les leads."
    )
LEAD_RETENTION_DAYS = int(_retention)
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL") or "claude-sonnet-5-5"

# Local v1: runserver only, bound to localhost. The Docker image must set DEBUG=false.
DEBUG = env_bool("DEBUG", True)
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "openprospect.core",
    "openprospect.web",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
        "OPTIONS": {
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA busy_timeout=20000;",
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
        },
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = os.environ.get("TZ") or "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = DATA_DIR / "static"

_CONSOLE = {"handlers": ["console"], "level": "INFO", "propagate": False}
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"mask_secrets": {"()": "openprospect.core.log_filter.SecretFilter"}},
    "formatters": {"simple": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["mask_secrets"],
            "formatter": "simple",
        }
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    # Override Django's own handlers so that every handler goes through the filter.
    "loggers": {"django": _CONSOLE, "django.server": _CONSOLE},
}
