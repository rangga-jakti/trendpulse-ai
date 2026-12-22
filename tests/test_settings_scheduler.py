"""Settings wiring and scheduler start guards."""
import os
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from apps.trends import scheduler


class SettingsTests(SimpleTestCase):
    def test_accounts_and_htmx_apps_are_installed(self):
        # The accounts URLs and the HTMX middleware were wired up
        # while their apps were missing from INSTALLED_APPS.
        self.assertIn('apps.accounts', settings.INSTALLED_APPS)
        self.assertIn('django_htmx', settings.INSTALLED_APPS)

    def test_password_validators_are_configured(self):
        names = [v['NAME'] for v in settings.AUTH_PASSWORD_VALIDATORS]
        self.assertTrue(
            any('MinimumLengthValidator' in name for name in names)
        )
        self.assertTrue(
            any('CommonPasswordValidator' in name for name in names)
        )

    def test_root_settings_shim_matches_canonical_settings(self):
        import settings as root_settings
        from trendpulse import settings as canonical

        self.assertEqual(root_settings.BASE_DIR, canonical.BASE_DIR)
        self.assertEqual(
            root_settings.INSTALLED_APPS, canonical.INSTALLED_APPS
        )

    def test_beat_schedule_uses_configured_interval(self):
        schedule = settings.CELERY_BEAT_SCHEDULE['fetch-google-trends']
        self.assertEqual(
            schedule['schedule'], float(settings.TRENDS_FETCH_INTERVAL)
        )


class SchedulerGuardTests(SimpleTestCase):
    def test_disabled_by_default(self):
        self.assertFalse(settings.SCHEDULER_ENABLED)
        self.assertFalse(scheduler.should_start(['manage.py', 'runserver']))

    @override_settings(SCHEDULER_ENABLED=True)
    def test_never_starts_for_management_commands(self):
        for command in ('migrate', 'test', 'collectstatic', 'check'):
            with self.subTest(command=command):
                self.assertFalse(
                    scheduler.should_start(['manage.py', command])
                )

    @override_settings(SCHEDULER_ENABLED=True)
    def test_runserver_only_in_reloaded_child(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(
                scheduler.should_start(['manage.py', 'runserver'])
            )
        with mock.patch.dict(os.environ, {'RUN_MAIN': 'true'}):
            self.assertTrue(
                scheduler.should_start(['manage.py', 'runserver'])
            )
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(
                scheduler.should_start(
                    ['manage.py', 'runserver', '--noreload']
                )
            )

    @override_settings(SCHEDULER_ENABLED=True)
    def test_starts_for_long_running_server_process(self):
        self.assertTrue(scheduler.should_start(['gunicorn', 'trendpulse.wsgi']))
