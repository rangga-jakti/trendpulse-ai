"""
TrendPulse AI - Virality Scoring Engine
Calculates virality scores using multiple data signals.

The math here is plain arithmetic, so it uses the standard library
instead of numpy. That keeps this module importable (and testable)
without the heavy ML stack installed.
"""
import logging
import math
from datetime import timedelta

from django.db.models import Count, OuterRef, Subquery
from django.utils import timezone

logger = logging.getLogger(__name__)

# Virality weights
WEIGHTS = {
    'search_volume': 0.35,
    'growth_velocity': 0.30,
    'news_coverage': 0.20,
    'momentum': 0.15,
}


def clamp_score(value):
    """Clamp a component score to the 0-100 range.

    Non-finite values (NaN, infinity) become 0 instead of poisoning
    the weighted sum and the stored score.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return max(0.0, min(100.0, number))


def latest_score_queryset():
    """ViralityScore rows that are the newest score for their topic.

    Portable across databases. The previous implementation used
    ``distinct('topic')``, which only works on PostgreSQL and raises
    NotSupportedError on SQLite.
    """
    from apps.analytics.models import ViralityScore

    latest_id = (
        ViralityScore.objects.filter(topic=OuterRef('topic'))
        .order_by('-calculated_at', '-id')
        .values('id')[:1]
    )
    return ViralityScore.objects.filter(id=Subquery(latest_id))


class ViralityEngine:
    """
    Calculates virality score for a trending topic.

    Formula:
    virality = (
        w1 * normalized_search_volume +
        w2 * growth_velocity +
        w3 * news_coverage_score +
        w4 * momentum_score
    )
    Every component is clamped to 0-100 before weighting, so the
    final score is always inside 0-100 as well.
    """

    def calculate_score(self, topic):
        """Calculate comprehensive virality score for a topic"""
        from apps.analytics.models import ViralityScore

        search_volume_score = self._calc_search_volume_score(topic)
        growth_velocity_score = self._calc_growth_velocity_score(topic)
        news_coverage_score = self._calc_news_coverage_score(topic)
        momentum_score = self._calc_momentum_score(topic)

        final_score = clamp_score(
            WEIGHTS['search_volume'] * search_volume_score
            + WEIGHTS['growth_velocity'] * growth_velocity_score
            + WEIGHTS['news_coverage'] * news_coverage_score
            + WEIGHTS['momentum'] * momentum_score
        )

        tier = ViralityScore.get_tier_for_score(final_score)

        return ViralityScore.objects.create(
            topic=topic,
            score=final_score,
            search_volume_score=search_volume_score,
            growth_velocity_score=growth_velocity_score,
            news_coverage_score=news_coverage_score,
            momentum_score=momentum_score,
            tier=tier,
        )

    def _calc_search_volume_score(self, topic):
        """Score based on current search interest (0-100 from Google Trends)"""
        return clamp_score(topic.current_interest)

    def _calc_growth_velocity_score(self, topic):
        """Score based on how fast the trend is growing"""
        growth = topic.growth_rate
        if growth is None or not math.isfinite(growth) or growth <= 0:
            return 0.0
        if growth >= 500:
            return 100.0
        # Logarithmic scale for growth
        return clamp_score((math.log1p(growth) / math.log1p(500)) * 100)

    def _calc_news_coverage_score(self, topic):
        """Score based on news article coverage in the last 24 hours"""
        yesterday = timezone.now() - timedelta(hours=24)
        recent_news_count = topic.news_articles.filter(
            published_at__gte=yesterday
        ).count()

        # Scale: 0 articles = 0, 10+ articles = 100
        return clamp_score(recent_news_count * 10.0)

    def _calc_momentum_score(self, topic):
        """Score based on sustained growth over time"""
        # Newest 14 data points, oldest first.
        values = list(
            topic.data_points.order_by('-timestamp')
            .values_list('interest_value', flat=True)[:14]
        )[::-1]

        if len(values) < 4:
            return clamp_score(topic.current_interest)

        half = len(values) // 2
        first_half = values[:half]
        second_half = values[half:]
        first_half_avg = sum(first_half) / len(first_half)
        second_half_avg = sum(second_half) / len(second_half)

        if first_half_avg == 0:
            return clamp_score(second_half_avg)

        momentum_ratio = second_half_avg / first_half_avg

        # Growing (>1.0) boosts the score, declining reduces it.
        if momentum_ratio >= 2.0:
            return 100.0
        if momentum_ratio >= 1.0:
            return clamp_score((momentum_ratio - 1.0) * 100.0)
        return clamp_score(momentum_ratio * 50.0)


class ViralityAnalytics:
    """Provides analytics aggregations for virality data"""

    def get_top_viral_topics(self, limit=10):
        """Latest score per topic, highest score first."""
        return list(
            latest_score_queryset()
            .filter(topic__is_active=True)
            .select_related('topic')
            .order_by('-score')[:limit]
        )

    def get_virality_distribution(self):
        """Count of topics per virality tier, by latest score."""
        return list(
            latest_score_queryset()
            .values('tier')
            .annotate(count=Count('id'))
            .order_by('tier')
        )
