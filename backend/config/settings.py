"""
Django settings for the PyroX backend.

All secrets and environment-specific values come from `.env` at the
repository root (see `.env.example`). Nothing secret is hard-coded.
"""
import sys
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
REPO_ROOT = BASE_DIR.parent

# Read the repository-root .env file if present.
env = environ.Env()
environ.Env.read_env(REPO_ROOT / ".env")

# --- Core Django ---
SECRET_KEY = env("DJANGO_SECRET_KEY", default="insecure-dev-only-key-change-me")
DEBUG = env.bool("DJANGO_DEBUG", default=True)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS = env.list(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    default=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        # Dev server port on this machine is 8010 (8000 is taken) --
        # needed for the /dashboard/ HTML form posts.
        "http://localhost:8010",
        "http://127.0.0.1:8010",
    ],
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third party
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "corsheaders",
    # PyroX apps
    "apps.accounts",
    "apps.waste",
    "apps.classification",
    "apps.recyclability",
    "apps.analytics",
    "apps.collection",
    "apps.plants",
    "apps.credits",
    "apps.predictions",
    # Server-rendered dashboards for administrators / plant managers
    # (no models, no migrations -- see docs/DECISIONS.md D-006).
    "apps.web",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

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
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- Database ---
# SQLite is the local default. Set DATABASE_ENGINE=postgresql for an
# explicit PostgreSQL deployment (including docker-compose).
DATABASE_ENGINE = env("DATABASE_ENGINE", default="sqlite").strip().lower()
if DATABASE_ENGINE == "sqlite":
    sqlite_name = env("SQLITE_NAME", default=str(BASE_DIR / "db.sqlite3"))
    if sqlite_name != ":memory:" and not Path(sqlite_name).is_absolute():
        sqlite_name = str(BASE_DIR / sqlite_name)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": sqlite_name,
        }
    }
elif DATABASE_ENGINE == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("POSTGRES_DB", default="pyrox"),
            "USER": env("POSTGRES_USER", default="postgres"),
            "PASSWORD": env("POSTGRES_PASSWORD", default=""),
            "HOST": env("POSTGRES_HOST", default="127.0.0.1"),
            "PORT": env.int("POSTGRES_PORT", default=5432),
            "CONN_MAX_AGE": env.int("POSTGRES_CONN_MAX_AGE", default=60),
        }
    }
else:
    raise ValueError(
        "DATABASE_ENGINE must be either 'sqlite' or 'postgresql'."
    )

# --- Auth / users ---
AUTH_USER_MODEL = "accounts.User"
# Where @login_required sends anonymous visitors (the /dashboard/ pages
# use their own explicit redirect, but keep the setting truthful).
LOGIN_URL = "/dashboard/login/"

# --- Password validation ---
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internationalization ---
LANGUAGE_CODE = "en-us"
TIME_ZONE = env("DJANGO_TIME_ZONE", default="UTC")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = REPO_ROOT / env("MEDIA_ROOT", default="backend/media")

# --- Uploads ---
# Maximum single image upload accepted by the waste-report API
# (docs/DECISIONS.md D-016). Validation also sniffs and decodes the
# bytes with Pillow; size alone is never trusted.
MAX_UPLOAD_SIZE = env.int("MAX_UPLOAD_SIZE", default=10485760)  # 10 MB

# --- AI/ML inference (backend/ai/) ---
# Path to the trained YOLO weights. Defaults to the documented training
# output of ml/scripts/train_yolo.py (config yolo_baseline.yaml), so the
# backend picks weights up automatically once training completes.
# Env name is YOLO_WEIGHTS_PATH (the old YOLO_MODEL_PATH key in .env was
# never read by the backend -- see .env.example).
# Status semantics (backend/ai/yolo_adapter.py):
#   empty path                 -> "not_configured"
#   path set, file absent      -> "not_trained" (e.g. training running)
#   file on disk + ultralytics -> "ready"
# Neither of the first two ever yields a synthetic prediction.
YOLO_WEIGHTS_PATH = env(
    "YOLO_WEIGHTS_PATH",
    default=str(REPO_ROOT / "ml" / "artifacts" / "yolo11n_baseline" / "best.pt"),
)
if YOLO_WEIGHTS_PATH and not Path(YOLO_WEIGHTS_PATH).is_absolute():
    # Resolve against the repo so the adapter's Path(...).is_file() check
    # does not depend on the process working directory (runserver vs.
    # gunicorn vs. tests).
    YOLO_WEIGHTS_PATH = str((REPO_ROOT / YOLO_WEIGHTS_PATH).resolve())
YOLO_CONFIDENCE_THRESHOLD = env.float("YOLO_CONFIDENCE_THRESHOLD", default=0.25)

# OCR evidence source (Phase 5). EasyOCR is optional: absent -> adapter
# status "not_configured" and classification proceeds without OCR.
OCR_LANGUAGES = env.list("OCR_LANGUAGES", default=["en"])

# Provisional unknown threshold (MASTER section 5.6): a documented
# starting point for early testing ONLY -- not scientifically validated.
# Select a production threshold from validation metrics + error costs
# and bump CLASSIFICATION_THRESHOLD_VERSION when the value changes.
CLASSIFICATION_UNKNOWN_THRESHOLD = env.float(
    "CLASSIFICATION_UNKNOWN_THRESHOLD", default=0.55
)
CLASSIFICATION_THRESHOLD_VERSION = env(
    "CLASSIFICATION_THRESHOLD_VERSION", default="provisional-v1"
)
CLASSIFICATION_RULES_VERSION = env(
    "CLASSIFICATION_RULES_VERSION", default="rules-v1"
)

# Random Forest suitability artifacts (Phase 6). Empty/missing artifact
# directory -> adapter status "not_trained" + the provisional rule
# assessment; an artifact trained on fewer than RF_MIN_TRAINING_ROWS
# labelled rows is reported "insufficient_data" and never served.
RF_ARTIFACT_DIR = env(
    "RF_ARTIFACT_DIR", default=str(REPO_ROOT / "ml" / "artifacts" / "rf")
)
RF_MIN_TRAINING_ROWS = env.int("RF_MIN_TRAINING_ROWS", default=50)
RF_RULES_VERSION = env("RF_RULES_VERSION", default="rf-rules-v1")

# XGBoost fuel prediction artifacts (Phase 10). Same honesty rules as
# the RF adapter: no artifact -> "not_trained", artifact trained on
# fewer than XGB_MIN_TRAINING_ROWS labelled rows -> "insufficient_data"
# and never served. Units and data requirements are recorded with the
# artifact metadata and echoed by the prediction endpoint.
XGB_ARTIFACT_DIR = env(
    "XGB_ARTIFACT_DIR", default=str(REPO_ROOT / "ml" / "artifacts" / "xgb_fuel")
)
XGB_MIN_TRAINING_ROWS = env.int("XGB_MIN_TRAINING_ROWS", default=100)

# Forecasting (Phase 10). A series shorter than FORECAST_MIN_DAYS
# daily observations is honestly reported insufficient -- the baseline
# forecast (labelled baseline-naive-v1) runs only when the series
# qualifies; TFT stays "not_trained" until a reviewed dataset exists.
FORECAST_MIN_DAYS = env.int("FORECAST_MIN_DAYS", default=14)
FORECAST_BASELINE_VERSION = env(
    "FORECAST_BASELINE_VERSION", default="baseline-naive-v1"
)

# Collection clustering + route baseline (Phase 8). Every value below
# is an ASSUMPTION recorded per route/clustering run -- changing one
# here changes future plans only, never retroactively rewrites history.
COLLECTION_DBSCAN_EPS_M = env.float("COLLECTION_DBSCAN_EPS_M", default=250.0)
COLLECTION_DBSCAN_MIN_SAMPLES = env.int(
    "COLLECTION_DBSCAN_MIN_SAMPLES", default=2
)
COLLECTION_ROUTE_SPEED_KMH = env.float(
    "COLLECTION_ROUTE_SPEED_KMH", default=30.0
)
COLLECTION_SERVICE_SECONDS_PER_STOP = env.int(
    "COLLECTION_SERVICE_SECONDS_PER_STOP", default=300
)
COLLECTION_ROUTE_START_HOUR = env.int("COLLECTION_ROUTE_START_HOUR", default=8)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- CORS ---
CORS_ALLOWED_ORIGINS = env.list(
    "DJANGO_CORS_ALLOWED_ORIGINS",
    default=["http://localhost:3000", "http://localhost:8080"],
)
CORS_ALLOW_CREDENTIALS = True

# --- Django REST Framework ---
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "config.pagination.DefaultPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": f"{env.int('THROTTLE_ANON_RATE', default=60)}/min",
        "user": f"{env.int('THROTTLE_USER_RATE', default=300)}/min",
    },
    "EXCEPTION_HANDLER": "config.api.api_exception_handler",
    "DATETIME_FORMAT": "%Y-%m-%dT%H:%M:%S%z",
    "DATE_FORMAT": "%Y-%m-%d",
}

# Throttling is disabled only under the Django test runner so rate
# limits never mask test results; real limits stay in effect otherwise.
if "test" in sys.argv:
    REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = []

# --- simplejwt ---
from datetime import timedelta  # noqa: E402

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=env.int("ACCESS_TOKEN_LIFETIME_MINUTES", default=30)
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=env.int("REFRESH_TOKEN_LIFETIME_DAYS", default=14)
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# --- OpenAPI ---
SPECTACULAR_SETTINGS = {
    "TITLE": "PyroX API",
    "DESCRIPTION": (
        "PyroX -- An AI-Driven Pyrolysis Management System. "
        "All AI outputs record model version and provenance; "
        "untrained models report explicit unavailable states."
    ),
    "VERSION": "v1",
    "SERVE_INCLUDE_SCHEMA": False,
}

# --- Logging (never log passwords/tokens/personal data) ---
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "{asctime} {levelname} {name} {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "root": {"handlers": ["console"], "level": env("DJANGO_LOG_LEVEL", default="INFO")},
    "loggers": {
        "django.request": {"level": "WARNING", "handlers": ["console"], "propagate": False},
    },
}
