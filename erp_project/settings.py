"""
Business ERP settings.

Configuration is read from `erp_config.ini` in the data folder
(default: ~/BusinessERP). The file is created on first start.

    [database]
    # Leave empty to use the built-in SQLite file (single PC / testing).
    # For several staff, use PostgreSQL:
    # url = postgres://erp_user:password@localhost:5432/business_erp
    url =

    [server]
    host = 0.0.0.0
    port = 8000
"""
import configparser
import os
import secrets
import sys
from pathlib import Path

import dj_database_url
from django.utils.translation import gettext_lazy as _

# When frozen by PyInstaller, bundled files live in sys._MEIPASS
if getattr(sys, "frozen", False):
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = Path(os.environ.get("ERP_DATA_DIR", Path.home() / "BusinessERP"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = DATA_DIR / "erp_config.ini"

config = configparser.ConfigParser()
if not CONFIG_FILE.exists():
    config["database"] = {"url": ""}
    config["server"] = {"host": "0.0.0.0", "port": "8000"}
    config["security"] = {"secret_key": secrets.token_urlsafe(50), "debug": "false"}
    with open(CONFIG_FILE, "w", encoding="utf-8") as fh:
        config.write(fh)
config.read(CONFIG_FILE, encoding="utf-8")
SERVER_HOST = config.get("server", "host", fallback="0.0.0.0")
SERVER_PORT = config.getint("server", "port", fallback=8000)

SECRET_KEY = os.environ.get("ERP_SECRET_KEY") or config.get("security", "secret_key", fallback=None) or secrets.token_urlsafe(50)
DEBUG = os.environ.get("ERP_DEBUG", config.get("security", "debug", fallback="false")).lower() == "true"
ALLOWED_HOSTS = ["*"]  # LAN app: staff connect by the main PC's IP address
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("ERP_TRUSTED_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "core",
    "accounting",
    "parties",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.UserLanguageMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.CurrentUserMiddleware",
    "core.middleware.FirstRunMiddleware",
]

ROOT_URLCONF = "erp_project.urls"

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
                "django.template.context_processors.i18n",
                "core.context_processors.erp",
            ],
        },
    },
]

WSGI_APPLICATION = "erp_project.wsgi.application"

_db_url = os.environ.get("DATABASE_URL") or config.get("database", "url", fallback="").strip()
if _db_url:
    DATABASES = {"default": dj_database_url.parse(_db_url, conn_max_age=60)}
    DATABASES["default"]["ATOMIC_REQUESTS"] = True
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": DATA_DIR / "erp.sqlite3",
            "ATOMIC_REQUESTS": True,
            "OPTIONS": {"timeout": 20},
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("kn", "ಕನ್ನಡ")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Kolkata"  # display timezone; DB stores UTC
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = DATA_DIR / "staticfiles"
STATIC_ROOT.mkdir(exist_ok=True)
WHITENOISE_USE_FINDERS = True  # serve straight from bundled static folders
MEDIA_ROOT = DATA_DIR / "attachments"  # private: never served directly

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "login"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 10
CSRF_COOKIE_HTTPONLY = False
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

MESSAGE_TAGS = {40: "danger"}
