"""In-process APScheduler job for periodic trend fetching.

Opt-in through SCHEDULER_ENABLED. AppConfig.ready() runs in every
process (web workers, management commands, tests, the runserver
autoreloader parent), so starting the scheduler unconditionally
fetched trends many times over and touched the database during app
loading. Enable it in exactly one long-running process, or use
Celery Beat instead.
"""
import logging
import sys

from django.conf import settings

logger = logging.getLogger(__name__)

_scheduler = None

# Management commands that must never start background fetching.
_NO_SCHEDULER_COMMANDS = {
    'migrate',
    'makemigrations',
    'collectstatic',
    'test',
    'check',
    'shell',
    'createsuperuser',
    'fetch_trends',
}


def fetch_trends_job():
    """Auto-fetch trends on the configured interval."""
    try:
        from apps.trends.services import TrendDataIngestionService

        service = TrendDataIngestionService()
        service.ingest_trending_topics()
        logger.info('Auto fetch trends completed')
    except Exception:
        logger.exception('Auto fetch error')


def should_start(argv=None):
    """Decide whether this process should run the scheduler."""
    if not getattr(settings, 'SCHEDULER_ENABLED', False):
        return False
    argv = sys.argv if argv is None else argv
    command = argv[1] if len(argv) > 1 else ''
    if command in _NO_SCHEDULER_COMMANDS:
        return False
    # runserver autoreload: only the child process (RUN_MAIN=true)
    # serves requests, so only it should schedule jobs.
    if command == 'runserver':
        import os

        return os.environ.get('RUN_MAIN') == 'true' or '--noreload' in argv
    return True


def start():
    """Start the scheduler once per process. Returns it or None."""
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    if not should_start():
        logger.debug('Trend scheduler disabled for this process')
        return None

    from apscheduler.schedulers.background import BackgroundScheduler
    from django_apscheduler.jobstores import DjangoJobStore

    interval_minutes = max(1, settings.TRENDS_FETCH_INTERVAL // 60)
    scheduler = BackgroundScheduler(timezone=settings.TIME_ZONE)
    scheduler.add_jobstore(DjangoJobStore(), 'default')
    scheduler.add_job(
        fetch_trends_job,
        'interval',
        minutes=interval_minutes,
        id='fetch_trends',
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    _scheduler = scheduler
    logger.info(
        'Scheduler started, fetching trends every %s minutes',
        interval_minutes,
    )
    return scheduler
