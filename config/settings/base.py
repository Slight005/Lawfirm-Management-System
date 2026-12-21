import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
DEBUG = False
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")


def _database_config():
    database_url = os.getenv("DB_URL") or os.getenv("DATABASE_URL")
    if database_url:
        parsed_url = urlsplit(database_url)
        if parsed_url.scheme not in ("postgres", "postgresql"):
            raise ValueError("DB_URL must be a PostgreSQL connection URL.")
        name = unquote(parsed_url.path.lstrip("/"))
        if not parsed_url.hostname or not name:
            raise ValueError("DB_URL must include a host and database name.")
        query = parse_qs(parsed_url.query)
        options = {
            "sslmode": os.getenv("DB_SSLMODE") or query.get("sslmode", ["require"])[0],
        }
        if "channel_binding" in query:
            options["channel_binding"] = query["channel_binding"][0]
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": name,
            "USER": unquote(parsed_url.username or ""),
            "PASSWORD": unquote(parsed_url.password or ""),
            "HOST": parsed_url.hostname,
            "PORT": parsed_url.port or 5432,
            "OPTIONS": options,
            "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
            "CONN_HEALTH_CHECKS": True,
        }
    return {
        "ENGINE": "django.db.backends.postgresql",
        "OPTIONS": {"sslmode": os.getenv("DB_SSLMODE", "prefer")},
        **{k: os.getenv(f"DB_{k}", "") for k in ("NAME", "USER", "PASSWORD", "HOST", "PORT")},
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
    }


INSTALLED_APPS = [f"django.contrib.{a}" for a in ("admin", "auth", "contenttypes", "sessions", "messages", "staticfiles")]
INSTALLED_APPS += [
    "apps.core",
    "apps.firms",
    "apps.accounts",
    "apps.clients",
    "apps.conflict_checks",
    "apps.matters",
    "apps.scheduling",
    "apps.documents",
    "apps.billing",
    "apps.portal",
    "apps.notifications",
    "apps.research",
    "apps.reports",
    "apps.auditlog",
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
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [BASE_DIR / "templates"], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "apps.portal.context_processors.header_counts"]}}]
DATABASES = {"default": _database_config()}
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "smtp").strip().lower()
if EMAIL_PROVIDER not in {"smtp", "resend"}:
    raise ValueError("EMAIL_PROVIDER must be either 'smtp' or 'resend'.")

EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.smtp.EmailBackend",
)
if EMAIL_PROVIDER == "resend":
    EMAIL_HOST = "smtp.resend.com"
    EMAIL_PORT = 587
    EMAIL_HOST_USER = "resend"
    EMAIL_HOST_PASSWORD = os.getenv("RESEND_API_KEY", "")
    EMAIL_USE_TLS = True
    EMAIL_USE_SSL = False
else:
    EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
    EMAIL_PORT = int(os.getenv("EMAIL_PORT", "25"))
    EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    EMAIL_USE_SSL = os.getenv("EMAIL_USE_SSL", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "webmaster@localhost")
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "10"))
APP_BASE_URL = os.getenv("APP_BASE_URL", "").strip().rstrip("/")
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["apps.accounts.backends.EmailOrUsernameBackend"]
AUTH_PASSWORD_VALIDATORS = [{"NAME": f"django.contrib.auth.password_validation.{v}"} for v in
    ("UserAttributeSimilarityValidator", "MinimumLengthValidator", "CommonPasswordValidator", "NumericPasswordValidator")]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Africa/Nairobi"
USE_TZ = True
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LFMS_MAX_UPLOAD_SIZE = int(os.getenv("LFMS_MAX_UPLOAD_SIZE", str(10 * 1024 * 1024)))