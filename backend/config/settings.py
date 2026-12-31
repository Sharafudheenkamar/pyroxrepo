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
    "apps.optimization",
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
# Path to the trained YOLO weights. The primary model lives in the
# backend's own model directory (backend/ml/artefacts/models/best.pt),
# so it is deployed with the backend and is independent of whether the
# related training artifact under ml/artifacts/ is present.
#
# Relative values are resolved against BASE_DIR (the backend root), never
# against the process working directory (runserver vs. gunicorn vs.
# tests). The YOLO adapter also applies this rule itself, which keeps
# ``override_settings`` and standalone scripts predictable.
#
# ``last.pt`` is kept as a fallback and is only used when the primary
# weights file is missing. ``best.pt`` is always preferred when present.
# Status semantics (backend/ai/yolo_adapter.py):
#   empty path                 -> "not_configured"
#   path set, files absent     -> "not_trained"
#   file on disk + ultralytics -> "ready"
#   load/inference failure     -> "error" with the actual exception logged
# Neither non-ready state ever yields a synthetic prediction.
YOLO_WEIGHTS_PATH = env(
    "YOLO_WEIGHTS_PATH",
    default=str(BASE_DIR / "ml" / "artefacts" / "models" / "best.pt"),
)
YOLO_FALLBACK_WEIGHTS_PATH = env(
    "YOLO_FALLBACK_WEIGHTS_PATH",
    default=str(BASE_DIR / "ml" / "artefacts" / "models" / "last.pt"),
)
for _yolo_setting in ("YOLO_WEIGHTS_PATH", "YOLO_FALLBACK_WEIGHTS_PATH"):
    _yolo_value = globals()[_yolo_setting].strip()
    if _yolo_value and not Path(_yolo_value).is_absolute():
        globals()[_yolo_setting] = str((BASE_DIR / _yolo_value).resolve())
    else:
        globals()[_yolo_setting] = _yolo_value
YOLO_CONFIDENCE_THRESHOLD = env.float("YOLO_CONFIDENCE_THRESHOLD", default=0.25)
# OCR is an optional, independent evidence source. Disabling it or
# removing easyocr must never disable YOLO detection; the decision engine
# treats missing OCR as "no OCR evidence", not negative evidence.
OCR_ENABLED = env.bool("OCR_ENABLED", default=True)

# FAISS plant-recommendation index (spec section 6, 2026-11-20).
# Directory holding plants.faiss + plants_meta.json (id<->plant mapping
# and content hash). Rebuilt automatically whenever approved plant data
# changes; `manage.py rebuild_faiss_index` forces a rebuild. Git-ignored
# (derived artifact -- the database stays the source of truth).
FAISS_INDEX_DIR = env(
    "FAISS_INDEX_DIR",
    default=str(BASE_DIR / "artifacts" / "faiss"),
)
if not Path(FAISS_INDEX_DIR).is_absolute():
    FAISS_INDEX_DIR = str((REPO_ROOT / FAISS_INDEX_DIR).resolve())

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

# TFT waste-forecast artifacts (Phase 10). Same honesty gate as the
# RF/XGB adapters: missing artifact files -> "not_trained" and the
# forecast endpoint serves NO numbers. The forecast inputs CSV holds
# the 60-day encoder windows (one per location) the serving adapter
# reads at inference time. Tests pin TFT_ARTIFACT_DIR at an empty temp
# dir so "not_trained" is asserted machine-independently.
TFT_ARTIFACT_DIR = env(
    "TFT_ARTIFACT_DIR", default=str(REPO_ROOT / "ml" / "artifacts" / "tft")
)
TFT_FORECAST_INPUTS = env(
    "TFT_FORECAST_INPUTS",
    default=str(
        REPO_ROOT / "ml" / "datasets" / "tft" / "sample_waste_forecast_inputs.csv"
    ),
)
TFT_MIN_TRAIN_WINDOWS = env.int("TFT_MIN_TRAIN_WINDOWS", default=100)

# Carbon-savings recovery assumption (Phase 10). A documented
# ILLUSTRATIVE assumption, not a measurement: forecast waste x this
# rate = recoverable plastic. Labelled with every estimate it feeds.
CARBON_RECOVERY_RATE = env.float("CARBON_RECOVERY_RATE", default=0.65)
CARBON_RECOVERY_RATE_LABEL = env(
    "CARBON_RECOVERY_RATE_LABEL",
    default="illustrative academic assumption (not a measured rate)",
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

# --- AI-based collection optimization (DBSCAN / GNN / DRL) --------------
# Artifacts (GNN weights, PPO zips) live under ml/artifacts/optimization
# (git-ignored). The database stores only artifact FILE NAMES, never
# filesystem paths, and every model reports its real training metrics.
OPTIMIZATION_ARTIFACT_DIR = env(
    "OPTIMIZATION_ARTIFACT_DIR",
    default=str(REPO_ROOT / "ml" / "artifacts" / "optimization"),
)
OPTIMIZATION_GRAPH_THRESHOLD_KM = env.float(
    "OPTIMIZATION_GRAPH_THRESHOLD_KM", default=3.0
)
OPTIMIZATION_GNN_EPOCHS = env.int("OPTIMIZATION_GNN_EPOCHS", default=300)
OPTIMIZATION_GNN_SEED = env.int("OPTIMIZATION_GNN_SEED", default=42)
OPTIMIZATION_DRL_EPISODES = env.int("OPTIMIZATION_DRL_EPISODES", default=200)
OPTIMIZATION_DRL_SEED = env.int("OPTIMIZATION_DRL_SEED", default=42)
OPTIMIZATION_VEHICLE_CAPACITY_KG = env.float(
    "OPTIMIZATION_VEHICLE_CAPACITY_KG", default=250.0
)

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
        # Password-reset request/confirm (Phase D): deliberately low.
        "password_reset": f"{env.int('THROTTLE_PASSWORD_RESET_RATE', default=5)}/min",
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

# --- Email (Phase D: password reset) ---
# Console backend by default so dev/test never pretend to send real
# mail; set EMAIL_BACKEND + EMAIL_* in .env for real SMTP delivery.
EMAIL_BACKEND = env(
    "EMAIL_BACKEND",
    default="django.core.mail.backends.console.EmailBackend",
)
EMAIL_HOST = env("EMAIL_HOST", default="")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="PyroX <no-reply@pyrox.local>")
# Reset links expire after this many seconds (Django's
# default_token_generator honours it); default = 3 days.
PASSWORD_RESET_TIMEOUT = env.int("PASSWORD_RESET_TIMEOUT_SECONDS", default=60 * 60 * 24 * 3)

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
