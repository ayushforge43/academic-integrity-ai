"""
config.py
----------
Centralized configuration. Which config class is used is controlled by
the FLASK_ENV environment variable ("development" or "production").
Defaults to development for a smooth local/first-run experience.

SECURITY NOTE:
The DevelopmentConfig SECRET_KEY fallback below is intentionally weak and
clearly labeled -- it exists only so the app runs out of the box locally.
In production you MUST set a real SECRET_KEY via environment variable;
ProductionConfig will refuse to start without one.
"""

import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _normalize_database_url(url):
    """Render/Heroku-style Postgres URLs sometimes use the old
    'postgres://' scheme, which SQLAlchemy 1.4+ no longer accepts.
    Normalize it to 'postgresql://' if needed.
    """

    if url and url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)

    return url


class BaseConfig:
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    DEBUG = False
    TESTING = False

    # Safer browser/session defaults. Secure cookies are enabled only for
    # production because local development normally runs on plain HTTP.
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False

    # Idle sessions expire after 8 hours rather than lasting forever --
    # meaningful on a shared/lab computer where a teacher might forget
    # to log out.
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8

    # WTF_CSRF_ENABLED protects every form on the site from cross-site
    # request forgery. Only ever disable this for automated tests.
    WTF_CSRF_ENABLED = True

    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB upload limit

    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.environ.get(
            "DATABASE_URL",
            "sqlite:///" + os.path.join(BASE_DIR, "instance", "academic_integrity.db")
        )
    )


class DevelopmentConfig(BaseConfig):
    DEBUG = os.environ.get("FLASK_DEBUG", "true").lower() in ("1", "true", "yes")

    # DEV-ONLY fallback secret. Never rely on this outside local development.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-insecure-secret-key")


class ProductionConfig(BaseConfig):
    DEBUG = False
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SESSION_COOKIE_SECURE = True


class TestingConfig(BaseConfig):
    TESTING = True
    DEBUG = True
    SECRET_KEY = "testing-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False  # simplifies posting forms in tests
    RATELIMIT_ENABLED = False  # tests register/login/upload repeatedly in quick succession


def get_config():
    """Pick a config class based on FLASK_ENV. Defaults to development.

    The SECRET_KEY requirement for production is checked HERE (at
    selection time) rather than in the class body, so simply importing
    this module never raises -- only actually running in production
    without a SECRET_KEY does.
    """

    env = os.environ.get("FLASK_ENV", "development").lower()

    if env == "production":

        if not ProductionConfig.SECRET_KEY:
            raise RuntimeError(
                "SECRET_KEY environment variable is required when "
                "FLASK_ENV=production. Set it before starting the app "
                "(e.g. `export SECRET_KEY=...`)."
            )

        return ProductionConfig

    if env == "testing":
        return TestingConfig

    return DevelopmentConfig
