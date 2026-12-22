"""
TrendPulse AI - Django settings.

Configuration comes from environment variables (see .env.example).
Defaults are for local development only: SQLite, in-memory cache, and
DEBUG on. Set DEBUG=False plus a real SECRET_KEY and ALLOWED_HOSTS
before deploying anywhere public.
"""
from pathlib import Path

import dj_database_url
from decouple import config
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = config('DEBUG', default=True, cast=bool)

SECRET_KEY = config('SECRET_KEY', default='')
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            'SECRET_KEY must be set in the environment when DEBUG is False.'
        )
    # Development-only fallback. Never used when DEBUG is False.
    SECRET_KEY = 'django-insecure-local-development-only'

ALLOWED_HOSTS = [
    host.strip()
    for host in config(
        'ALLOWED_HOSTS', default='localhost,127.0.0.1'
    ).split(',')
    if host.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in config('CSRF_TRUSTED_ORIGINS', default='').split(',')
    if origin.strip()
]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third party
    'django_apscheduler',
    'django_htmx',
    # TrendPulse apps
    'apps.accounts',
    'apps.trends',
    'apps.analytics',
    'apps.ai_engine',
    'apps.ml_engine',
    'apps.dashboard',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'django_htmx.middleware.HtmxMiddleware',
]

ROOT_URLCONF = 'trendpulse.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'trendpulse.wsgi.application'

# Database.
# Priority: DATABASE_URL, then the DB_* variables (PostgreSQL), then a
# local SQLite file so a fresh clone runs without a database server.
DATABASE_URL = config('DATABASE_URL', default='')
if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=config('DB_CONN_MAX_AGE', default=600, cast=int),
            conn_health_checks=True,
        )
    }
elif config('DB_NAME', default=''):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': config('DB_NAME'),
            'USER': config('DB_USER', default='postgres'),
            'PASSWORD': config('DB_PASSWORD', default=''),
            'HOST': config('DB_HOST', default='localhost'),
            'PORT': config('DB_PORT', default='5432'),
            'CONN_MAX_AGE': config('DB_CONN_MAX_AGE', default=600, cast=int),
            'CONN_HEALTH_CHECKS': True,
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Password validation (also used by the register view).
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 8},
    },
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Cache and Celery.
# Redis is only used when REDIS_URL is set explicitly. Without it the
# cache is process-local, which keeps local runs and tests dependency
# free. Celery still defaults to a local Redis broker; tasks are only
# queued when something calls .delay().
REDIS_URL = config('REDIS_URL', default='')
if REDIS_URL:
    CACHES = {
        'default': {
            'BACKEND': 'django_redis.cache.RedisCache',
            'LOCATION': REDIS_URL,
            'OPTIONS': {
                'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            },
        }
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        }
    }

CELERY_BROKER_URL = config(
    'CELERY_BROKER_URL', default=REDIS_URL or 'redis://127.0.0.1:6379/0'
)
CELERY_RESULT_BACKEND = config(
    'CELERY_RESULT_BACKEND', default=REDIS_URL or 'redis://127.0.0.1:6379/0'
)
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'Asia/Jakarta'

# Celery Beat schedule (periodic tasks). Intervals are in seconds.
TRENDS_FETCH_INTERVAL = config('TRENDS_FETCH_INTERVAL', default=900, cast=int)
CELERY_BEAT_SCHEDULE = {
    'fetch-google-trends': {
        'task': 'apps.trends.tasks.fetch_google_trends',
        'schedule': float(TRENDS_FETCH_INTERVAL),
    },
    'fetch-news': {
        'task': 'apps.trends.tasks.fetch_news_articles',
        'schedule': 1800.0,  # Every 30 minutes
    },
    'calculate-virality-scores': {
        'task': 'apps.analytics.tasks.calculate_all_virality_scores',
        'schedule': 1800.0,
    },
    'run-ml-predictions': {
        'task': 'apps.ml_engine.tasks.run_predictions_for_active_trends',
        'schedule': 3600.0,  # Every hour
    },
}

# The in-process APScheduler job is opt-in. Starting it in every web
# worker, management command, and test run would fetch trends many
# times over. Enable it in exactly one long-running process, or use
# Celery Beat instead.
SCHEDULER_ENABLED = config('SCHEDULER_ENABLED', default=False, cast=bool)

# Static and media files
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
_static_dir = BASE_DIR / 'static'
STATICFILES_DIRS = [_static_dir] if _static_dir.is_dir() else []
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Internationalization
LANGUAGE_CODE = 'id'
TIME_ZONE = 'Asia/Jakarta'
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# API keys (empty means the related feature stays off)
GROQ_API_KEY = config('GROQ_API_KEY', default='')
OPENAI_API_KEY = config('OPENAI_API_KEY', default='')
NEWS_API_KEY = config('NEWS_API_KEY', default='')

# App settings
MAX_TRENDS_PER_FETCH = config('MAX_TRENDS_PER_FETCH', default=20, cast=int)
VIRALITY_SCORE_THRESHOLD = config('VIRALITY_SCORE_THRESHOLD', default=60, cast=int)

# LLM model to use
LLM_MODEL = config('LLM_MODEL', default='llama-3.3-70b-versatile')
LLM_MAX_TOKENS = config('LLM_MAX_TOKENS', default=1024, cast=int)

LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/login/'

# Production hardening. Only applied when DEBUG is off so local HTTP
# development keeps working. Set SECURE_SSL_REDIRECT=False if TLS is
# terminated somewhere that already redirects.
if not DEBUG:
    SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=True, cast=bool)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=31536000, cast=int)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'same-origin'
    X_FRAME_OPTIONS = 'DENY'
