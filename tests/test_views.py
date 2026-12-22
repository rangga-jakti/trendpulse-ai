"""Dashboard, API, export, and auth view behaviour."""
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.analytics.models import ViralityScore
from apps.trends.models import TrendTopic

# Fixture credential for the test database only.
TEST_PASSWORD = 'Kata-Sandi-Uji-2026!'


def make_topic(keyword, **kwargs):
    defaults = {
        'slug': keyword.lower().replace(' ', '-'),
        'current_interest': 60.0,
        'growth_rate': 25.0,
    }
    defaults.update(kwargs)
    return TrendTopic.objects.create(keyword=keyword, **defaults)


class DashboardViewTests(TestCase):
    def setUp(self):
        self.topic = make_topic('Tren Dashboard')
        ViralityScore.objects.create(
            topic=self.topic, score=72.0, tier='high'
        )

    def test_dashboard_loads(self):
        response = self.client.get(reverse('dashboard:index'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Tren Dashboard')

    def test_trend_detail_loads_and_404s_for_unknown_slug(self):
        response = self.client.get(
            reverse('dashboard:trend_detail', args=[self.topic.slug])
        )
        self.assertEqual(response.status_code, 200)
        missing = self.client.get(
            reverse('dashboard:trend_detail', args=['tidak-ada'])
        )
        self.assertEqual(missing.status_code, 404)

    def test_api_topics_includes_latest_virality(self):
        ViralityScore.objects.create(
            topic=self.topic, score=88.0, tier='high'
        )
        response = self.client.get(reverse('dashboard:api_topics'))
        self.assertEqual(response.status_code, 200)
        topics = response.json()['topics']
        self.assertEqual(topics[0]['virality_score'], 88.0)

    def test_api_topics_query_count_does_not_grow_with_topics(self):
        for i in range(6):
            topic = make_topic(f'Tren Tambahan {i}')
            ViralityScore.objects.create(
                topic=topic, score=50.0 + i, tier='medium'
            )
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse('dashboard:api_topics'))
        self.assertEqual(response.status_code, 200)
        # Session/auth lookups plus one annotated topics query.
        # The old per-topic property needed one extra query per row.
        self.assertLessEqual(len(queries), 4)

    def test_search_filters_and_rejects_bad_min_growth(self):
        make_topic('Topik Lain', growth_rate=5.0)
        response = self.client.get(
            reverse('dashboard:search'), {'q': 'dashboard'}
        )
        keywords = [t['keyword'] for t in response.json()['topics']]
        self.assertEqual(keywords, ['Tren Dashboard'])

        bad = self.client.get(
            reverse('dashboard:search'), {'min_growth': 'bukan-angka'}
        )
        self.assertEqual(bad.status_code, 400)


class ProtectedEndpointTests(TestCase):
    """Mutating, costly, and export endpoints require login."""

    def setUp(self):
        self.topic = make_topic('Tren Terlindungi')
        self.user = User.objects.create_user(
            username='penguji', password=TEST_PASSWORD
        )

    def test_anonymous_users_are_redirected_to_login(self):
        urls = [
            ('post', reverse('dashboard:generate_analysis', args=[self.topic.id])),
            ('post', reverse('dashboard:generate_prediction', args=[self.topic.id])),
            ('post', reverse('dashboard:manual_fetch')),
            ('get', reverse('dashboard:export_csv')),
            ('get', reverse('dashboard:export_json')),
        ]
        for method, url in urls:
            with self.subTest(url=url):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn('/login/', response.url)

    def test_export_csv_and_json_for_logged_in_user(self):
        ViralityScore.objects.create(
            topic=self.topic, score=64.0, tier='medium'
        )
        self.client.force_login(self.user)

        csv_response = self.client.get(reverse('dashboard:export_csv'))
        self.assertEqual(csv_response.status_code, 200)
        body = csv_response.content.decode('utf-8-sig')
        self.assertIn('Tren Terlindungi', body)
        self.assertIn('64', body)

        json_response = self.client.get(reverse('dashboard:export_json'))
        self.assertEqual(json_response.status_code, 200)
        data = json_response.json()
        self.assertEqual(data['total'], 1)
        self.assertEqual(data['trends'][0]['virality_score'], 64.0)

    def test_generate_for_missing_topic_is_404_not_500(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('dashboard:generate_analysis', args=[999999])
        )
        self.assertEqual(response.status_code, 404)

    def test_manual_fetch_rejects_get(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('dashboard:manual_fetch'))
        self.assertEqual(response.status_code, 405)


class AuthViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='rangga-uji', password=TEST_PASSWORD
        )

    def test_login_rejects_offsite_next_redirect(self):
        response = self.client.post(
            reverse('accounts:login') + '?next=https://evil.example.com/',
            {'username': 'rangga-uji', 'password': TEST_PASSWORD},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, '/')

    def test_login_allows_local_next_redirect(self):
        response = self.client.post(
            reverse('accounts:login') + '?next=/search/',
            {'username': 'rangga-uji', 'password': TEST_PASSWORD},
        )
        self.assertEqual(response.url, '/search/')

    def test_login_with_wrong_password_stays_on_page(self):
        response = self.client.post(
            reverse('accounts:login'),
            {'username': 'rangga-uji', 'password': 'salah-total'},
        )
        self.assertEqual(response.status_code, 200)

    def test_register_rejects_weak_password(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'pengguna-baru',
                'email': 'baru@example.com',
                'password1': '12345678',
                'password2': '12345678',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            User.objects.filter(username='pengguna-baru').exists()
        )

    def test_register_rejects_case_insensitive_duplicate(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'RANGGA-UJI',
                'email': 'lain@example.com',
                'password1': TEST_PASSWORD,
                'password2': TEST_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            User.objects.filter(username__iexact='rangga-uji').count(), 1
        )

    def test_register_success_creates_and_logs_in(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'username': 'pengguna-baru',
                'email': 'baru@example.com',
                'password1': TEST_PASSWORD,
                'password2': TEST_PASSWORD,
                'full_name': 'Pengguna Baru',
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(username='pengguna-baru')
        self.assertEqual(user.first_name, 'Pengguna')
        self.assertEqual(user.last_name, 'Baru')

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        get_response = self.client.get(reverse('accounts:logout'))
        self.assertEqual(get_response.status_code, 405)

        post_response = self.client.post(reverse('accounts:logout'))
        self.assertEqual(post_response.status_code, 302)
        # Session is gone: a protected page redirects to login again.
        protected = self.client.get(reverse('dashboard:export_json'))
        self.assertEqual(protected.status_code, 302)
