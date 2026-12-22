"""Trend ingestion helpers: traffic parsing, slugs, fallbacks."""
from datetime import datetime

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.trends.models import TrendTopic
from apps.trends.services import (
    GoogleTrendsService,
    NewsAPIService,
    ensure_aware,
    unique_slug_for_keyword,
)


class ParseTrafficTests(TestCase):
    def setUp(self):
        self.service = GoogleTrendsService()

    def test_parses_common_traffic_formats(self):
        cases = [
            ('500+', 500),
            ('10K+', 10_000),
            ('1.5K+', 1_500),
            ('2M+', 2_000_000),
            ('1,000+', 1_000),
            ('0', 0),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(self.service._parse_traffic(raw), expected)

    def test_garbage_and_empty_become_zero(self):
        self.assertEqual(self.service._parse_traffic(''), 0)
        self.assertEqual(self.service._parse_traffic(None), 0)
        self.assertEqual(self.service._parse_traffic('banyak'), 0)


class UniqueSlugTests(TestCase):
    def test_symbol_only_keyword_gets_a_slug(self):
        self.assertEqual(unique_slug_for_keyword('!!!'), 'topik')

    def test_colliding_keywords_get_distinct_slugs(self):
        TrendTopic.objects.create(keyword='AI!', slug='ai')
        self.assertEqual(unique_slug_for_keyword('AI?'), 'ai-2')
        TrendTopic.objects.create(keyword='AI?', slug='ai-2')
        self.assertEqual(unique_slug_for_keyword('AI.'), 'ai-3')


class SimulateHistoricalTests(TestCase):
    def test_simulated_history_is_deterministic(self):
        service = GoogleTrendsService()
        first = service._simulate_historical('Kecerdasan Buatan', days=30)
        second = service._simulate_historical('Kecerdasan Buatan', days=30)
        self.assertEqual(
            list(first.values()), list(second.values())
        )
        self.assertEqual(len(first), 30)
        for value in first.values():
            self.assertGreaterEqual(value, 0)
            self.assertLessEqual(value, 100)


class EnsureAwareTests(TestCase):
    def test_naive_datetime_becomes_aware(self):
        naive = datetime(2026, 12, 23, 10, 0)
        aware = ensure_aware(naive)
        self.assertTrue(timezone.is_aware(aware))

    def test_aware_datetime_is_unchanged(self):
        aware = timezone.now()
        self.assertEqual(ensure_aware(aware), aware)
        self.assertIsNone(ensure_aware(None))


class NewsAPIServiceTests(TestCase):
    @override_settings(NEWS_API_KEY='')
    def test_no_api_key_skips_request(self):
        service = NewsAPIService()
        self.assertIsNone(service._make_request('everything', {'q': 'uji'}))
        self.assertEqual(service.search_news_for_keyword('uji'), [])

    def test_extract_keywords_counts_repeated_words(self):
        service = NewsAPIService()
        articles = [
            {'title': 'Timnas Indonesia menang besar'},
            {'title': 'Indonesia rayakan kemenangan Timnas'},
            {'title': 'Cuaca cerah hari ini'},
        ]
        keywords = service.extract_keywords_from_headlines(articles)
        self.assertIn('indonesia', keywords)
        self.assertIn('timnas', keywords)
        self.assertNotIn('cerah', keywords)
