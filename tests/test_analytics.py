"""Virality scoring: clamping, tiers, and latest-score queries."""
import math
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.analytics.models import ViralityScore
from apps.analytics.services import (
    ViralityAnalytics,
    ViralityEngine,
    clamp_score,
)
from apps.trends.models import NewsArticle, TrendDataPoint, TrendTopic


def make_topic(keyword='Topik Uji', **kwargs):
    defaults = {
        'slug': keyword.lower().replace(' ', '-'),
        'current_interest': 50.0,
        'growth_rate': 0.0,
    }
    defaults.update(kwargs)
    return TrendTopic.objects.create(keyword=keyword, **defaults)


class ClampScoreTests(TestCase):
    def test_clamps_out_of_range_values(self):
        self.assertEqual(clamp_score(150), 100.0)
        self.assertEqual(clamp_score(-20), 0.0)
        self.assertEqual(clamp_score(42.5), 42.5)

    def test_non_finite_and_garbage_become_zero(self):
        self.assertEqual(clamp_score(math.nan), 0.0)
        self.assertEqual(clamp_score(math.inf), 0.0)
        self.assertEqual(clamp_score(None), 0.0)
        self.assertEqual(clamp_score('bukan angka'), 0.0)


class TierTests(TestCase):
    def test_tier_boundaries(self):
        cases = [
            (100, 'mega'),
            (90, 'mega'),
            (89.9, 'high'),
            (70, 'high'),
            (50, 'medium'),
            (30, 'low'),
            (29.9, 'minimal'),
            (0, 'minimal'),
        ]
        for score, expected in cases:
            with self.subTest(score=score):
                self.assertEqual(
                    ViralityScore.get_tier_for_score(score), expected
                )


class ViralityEngineTests(TestCase):
    def setUp(self):
        self.engine = ViralityEngine()

    def test_score_stays_within_0_to_100_for_extreme_topic(self):
        topic = make_topic(current_interest=250.0, growth_rate=5000.0)
        score = self.engine.calculate_score(topic)
        self.assertLessEqual(score.score, 100.0)
        self.assertGreaterEqual(score.score, 0.0)
        self.assertLessEqual(score.search_volume_score, 100.0)

    def test_negative_growth_scores_zero_velocity(self):
        topic = make_topic(growth_rate=-80.0)
        score = self.engine.calculate_score(topic)
        self.assertEqual(score.growth_velocity_score, 0.0)

    def test_recent_news_raises_news_coverage(self):
        topic = make_topic()
        now = timezone.now()
        for i in range(5):
            NewsArticle.objects.create(
                topic=topic,
                title=f'Berita {i}',
                url=f'https://example.com/berita-{i}',
                source_name='Uji',
                published_at=now - timedelta(hours=1),
            )
        # Old articles outside the 24 hour window must not count.
        NewsArticle.objects.create(
            topic=topic,
            title='Berita lama',
            url='https://example.com/berita-lama',
            source_name='Uji',
            published_at=now - timedelta(days=3),
        )
        score = self.engine.calculate_score(topic)
        self.assertEqual(score.news_coverage_score, 50.0)

    def test_momentum_rewards_sustained_growth(self):
        topic = make_topic()
        now = timezone.now()
        values = [10, 10, 10, 10, 30, 30, 30, 30]
        for i, value in enumerate(values):
            TrendDataPoint.objects.create(
                topic=topic,
                timestamp=now - timedelta(days=len(values) - i),
                interest_value=value,
            )
        score = self.engine.calculate_score(topic)
        self.assertEqual(score.momentum_score, 100.0)


class LatestScoreQueryTests(TestCase):
    """Latest-per-topic queries must work on SQLite, not only Postgres."""

    def setUp(self):
        self.now = timezone.now()
        self.topic_a = make_topic('Topik A')
        self.topic_b = make_topic('Topik B')
        ViralityScore.objects.create(
            topic=self.topic_a,
            score=95.0,
            tier='mega',
            calculated_at=self.now - timedelta(days=1),
        )
        ViralityScore.objects.create(
            topic=self.topic_a,
            score=40.0,
            tier='low',
            calculated_at=self.now,
        )
        ViralityScore.objects.create(
            topic=self.topic_b,
            score=80.0,
            tier='high',
            calculated_at=self.now,
        )

    def test_top_viral_uses_latest_score_per_topic(self):
        top = ViralityAnalytics().get_top_viral_topics(limit=10)
        self.assertEqual(
            [(vs.topic.keyword, vs.score) for vs in top],
            [('Topik B', 80.0), ('Topik A', 40.0)],
        )

    def test_distribution_counts_latest_tiers_only(self):
        distribution = {
            row['tier']: row['count']
            for row in ViralityAnalytics().get_virality_distribution()
        }
        self.assertEqual(distribution, {'high': 1, 'low': 1})

    def test_topic_virality_score_property(self):
        self.assertEqual(self.topic_a.virality_score, 40.0)
        unscored = make_topic('Topik C')
        self.assertEqual(unscored.virality_score, 0.0)
