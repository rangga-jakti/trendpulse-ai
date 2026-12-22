"""
TrendPulse AI - Dashboard Views
Main views for the dashboard and trend detail pages.

Read-only pages (dashboard, detail, search, topics API) are public.
Endpoints that cost money or mutate data (LLM analysis, ML
prediction, manual fetch, exports) require a logged-in user.
"""
import csv
import json
import logging

from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, OuterRef, Q, Subquery
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.analytics.models import ViralityScore
from apps.analytics.services import latest_score_queryset
from apps.trends.models import NewsArticle, TrendTopic

logger = logging.getLogger(__name__)

CONTENT_PLATFORMS = ('youtube', 'tiktok', 'blog', 'business')
LONGEVITY_CHOICES = ('hours', 'days', 'weeks', 'months', 'permanent')
SENTIMENT_CHOICES = ('positive', 'neutral', 'negative')
DIFFICULTY_CHOICES = ('easy', 'medium', 'hard')


def _with_latest_virality(queryset):
    """Annotate each topic with its newest virality score.

    One subquery for the whole list instead of one query per topic
    through the ``virality_score`` property.
    """
    latest = (
        ViralityScore.objects.filter(topic=OuterRef('pk'))
        .order_by('-calculated_at', '-id')
        .values('score')[:1]
    )
    return queryset.annotate(latest_virality_score=Subquery(latest))


def _choice_or_default(value, choices, default):
    return value if value in choices else default


def dashboard(request):
    """Main dashboard view"""
    active = TrendTopic.objects.filter(is_active=True)

    trending_topics = _with_latest_virality(
        active.order_by('-current_interest')
    )[:50]
    breaking_trends = list(
        active.filter(is_breaking=True).order_by('-growth_rate')[:6]
    )
    recent_news = NewsArticle.objects.select_related('topic').order_by(
        '-published_at'
    )[:10]

    stats = active.aggregate(
        total=Count('id'),
        avg_interest=Avg('current_interest'),
        avg_growth=Avg('growth_rate', filter=Q(growth_rate__gt=0)),
    )

    # Latest score per active topic, best first, in a single query.
    top_viral = list(
        latest_score_queryset()
        .filter(topic__is_active=True)
        .select_related('topic')
        .order_by('-score')[:8]
    )

    context = {
        'trending_topics': trending_topics,
        'breaking_trends': breaking_trends,
        'recent_news': recent_news,
        'top_viral': top_viral,
        'total_trends': stats['total'],
        'avg_interest': round(stats['avg_interest'] or 0, 1),
        'avg_growth': round(stats['avg_growth'] or 0, 1),
        'last_updated': timezone.now(),
        'breaking_count': len(breaking_trends),
    }

    return render(request, 'dashboard/index.html', context)


def trend_detail(request, slug):
    """Trend detail page with full AI analysis"""
    topic = get_object_or_404(
        _with_latest_virality(TrendTopic.objects.all()), slug=slug
    )

    ai_insight = topic.ai_insights.order_by('-created_at', '-id').first()
    ml_prediction = topic.predictions.order_by('-created_at', '-id').first()
    content_ideas = topic.content_ideas.all()
    news_articles = topic.news_articles.order_by('-published_at')[:8]

    data_points = list(
        topic.data_points.order_by('timestamp').values(
            'timestamp', 'interest_value'
        )
    )
    chart_data = {
        'labels': [dp['timestamp'].strftime('%d %b') for dp in data_points],
        'values': [dp['interest_value'] for dp in data_points],
    }

    prediction_chart = {}
    if ml_prediction and ml_prediction.forecast_30d:
        prediction_chart = ml_prediction.forecast_7d_chart_data

    context = {
        'topic': topic,
        'ai_insight': ai_insight,
        'ml_prediction': ml_prediction,
        'content_ideas': content_ideas,
        'news_articles': news_articles,
        'chart_data': json.dumps(chart_data),
        'prediction_chart': json.dumps(prediction_chart),
        'virality_score': topic.virality_score,
        'platforms': list(CONTENT_PLATFORMS),
    }

    return render(request, 'dashboard/trend_detail.html', context)


@login_required
@require_http_methods(['POST'])
def generate_ai_analysis(request, topic_id):
    """Generate AI analysis for a topic (logged-in users only)."""
    from apps.ai_engine.models import AIInsight, ContentIdea
    from apps.ai_engine.services import LLMService

    topic = get_object_or_404(TrendTopic, id=topic_id)

    try:
        llm = LLMService()
        news_articles = list(topic.news_articles.order_by('-published_at')[:5])
        analysis_data = llm.analyze_trend(
            topic, topic.virality_score, news_articles
        )

        if not analysis_data:
            return JsonResponse(
                {'error': 'Layanan AI tidak tersedia saat ini.'}, status=503
            )

        # LLM output is untrusted: only store values the model allows.
        insight = AIInsight.objects.create(
            topic=topic,
            why_trending=str(analysis_data.get('why_trending', '')),
            potential_impact=str(analysis_data.get('potential_impact', '')),
            target_audience=str(analysis_data.get('target_audience', '')),
            predicted_longevity=_choice_or_default(
                analysis_data.get('predicted_longevity'),
                LONGEVITY_CHOICES,
                'days',
            ),
            overall_sentiment=_choice_or_default(
                analysis_data.get('overall_sentiment'),
                SENTIMENT_CHOICES,
                'neutral',
            ),
            model_used=str(analysis_data.get('model_used', 'unknown'))[:100],
            tokens_used=int(analysis_data.get('tokens_used') or 0),
        )

        content_data = llm.generate_content_ideas(topic, analysis_data) or {}
        ideas_to_create = []
        for platform_key in CONTENT_PLATFORMS:
            for idea in content_data.get(platform_key) or []:
                if not isinstance(idea, dict):
                    continue
                hooks = idea.get('hooks')
                ideas_to_create.append(
                    ContentIdea(
                        topic=topic,
                        platform=platform_key,
                        title=str(idea.get('title', ''))[:500],
                        description=str(idea.get('description', '')),
                        hooks=[str(h) for h in hooks]
                        if isinstance(hooks, list)
                        else [],
                        estimated_reach=str(
                            idea.get('estimated_reach', '')
                        )[:50],
                        difficulty=_choice_or_default(
                            idea.get('difficulty'), DIFFICULTY_CHOICES, 'medium'
                        ),
                    )
                )
        if ideas_to_create:
            ContentIdea.objects.bulk_create(ideas_to_create)

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return render(
                request,
                'partials/ai_insight_panel.html',
                {
                    'insight': insight,
                    'topic': topic,
                    'content_ideas': ContentIdea.objects.filter(topic=topic),
                },
            )

        return JsonResponse({'status': 'success', 'insight_id': insight.id})

    except Exception:
        logger.exception('Error generating AI analysis for topic %s', topic_id)
        message = 'Gagal membuat analisis AI. Coba lagi nanti.'
        if getattr(request, 'htmx', None):
            return render(
                request, 'partials/error_panel.html', {'error': message}
            )
        return JsonResponse({'error': message}, status=500)


@login_required
@require_http_methods(['POST'])
def generate_ml_prediction(request, topic_id):
    """Run ML prediction for a topic (logged-in users only)."""
    from apps.ml_engine.services import ProphetForecaster

    topic = get_object_or_404(TrendTopic, id=topic_id)

    try:
        prediction = ProphetForecaster().forecast_topic(topic)
    except Exception:
        logger.exception('Error generating ML prediction for topic %s', topic_id)
        return JsonResponse(
            {'error': 'Gagal membuat prediksi. Coba lagi nanti.'}, status=500
        )

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return render(
            request,
            'partials/prediction_panel.html',
            {
                'prediction': prediction,
                'topic': topic,
                'chart_data': json.dumps(prediction.forecast_7d_chart_data)
                if prediction
                else '{}',
            },
        )

    return JsonResponse(
        {
            'status': 'success',
            'prediction_id': prediction.id if prediction else None,
        }
    )


def api_trending_topics(request):
    """JSON API: trending topics for live updates"""
    topics = _with_latest_virality(
        TrendTopic.objects.filter(is_active=True).order_by('-current_interest')
    )[:15]

    data = [
        {
            'id': t.id,
            'keyword': t.keyword,
            'slug': t.slug,
            'current_interest': t.current_interest,
            'growth_rate': t.growth_rate,
            'virality_score': t.virality_score,
            'is_breaking': t.is_breaking,
            'category': t.get_category_display(),
        }
        for t in topics
    ]

    return JsonResponse(
        {'topics': data, 'timestamp': timezone.now().isoformat()}
    )


@login_required
@require_http_methods(['POST'])
def trigger_manual_fetch(request):
    """Queue a data fetch in the background (logged-in users only)."""
    from apps.trends.tasks import fetch_google_trends, fetch_news_articles

    fetch_google_trends.delay()
    fetch_news_articles.delay()
    return JsonResponse(
        {'status': 'Pengambilan data dimulai di background'}, status=202
    )


def search_trends(request):
    """Search and filter trends"""
    q = request.GET.get('q', '').strip()
    category = request.GET.get('category', '')
    sort = request.GET.get('sort', 'interest')
    min_growth = request.GET.get('min_growth', '')

    topics = TrendTopic.objects.filter(is_active=True)

    if q:
        topics = topics.filter(
            Q(keyword__icontains=q) | Q(category__icontains=q)
        )
    if category:
        topics = topics.filter(category=category)
    if min_growth:
        try:
            topics = topics.filter(growth_rate__gte=float(min_growth))
        except ValueError:
            return JsonResponse(
                {'error': 'Parameter min_growth harus berupa angka.'},
                status=400,
            )

    if sort == 'growth':
        topics = topics.order_by('-growth_rate')
    elif sort == 'breaking':
        topics = topics.order_by('-is_breaking', '-growth_rate')
    else:
        topics = topics.order_by('-current_interest')

    topics = topics[:50]

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return render(
            request,
            'partials/trend_list.html',
            {'trending_topics': topics},
        )

    return JsonResponse(
        {
            'topics': [
                {
                    'id': t.id,
                    'keyword': t.keyword,
                    'slug': t.slug,
                    'current_interest': t.current_interest,
                    'growth_rate': t.growth_rate,
                    'is_breaking': t.is_breaking,
                }
                for t in topics
            ]
        }
    )


@login_required
def export_csv(request):
    """Export trending topics as CSV (logged-in users only)."""
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = (
        'attachment; filename="trendpulse-export.csv"'
    )
    response.write('\ufeff')  # BOM so Excel reads UTF-8 correctly

    writer = csv.writer(response)
    writer.writerow(
        [
            'Keyword',
            'Kategori',
            'Sumber',
            'Interest Score',
            'Growth Rate (%)',
            'Virality Score',
            'Breaking',
            'Pertama Terdeteksi',
            'Diperbarui',
        ]
    )

    topics = _with_latest_virality(
        TrendTopic.objects.filter(is_active=True).order_by('-current_interest')
    )
    for t in topics.iterator():
        score = t.latest_virality_score
        writer.writerow(
            [
                t.keyword,
                t.get_category_display(),
                t.source,
                t.current_interest,
                f'{t.growth_rate:+.1f}',
                f'{score:.0f}' if score is not None else '-',
                'Ya' if t.is_breaking else 'Tidak',
                t.first_detected.strftime('%d/%m/%Y %H:%M')
                if t.first_detected
                else '-',
                t.last_updated.strftime('%d/%m/%Y %H:%M')
                if t.last_updated
                else '-',
            ]
        )

    return response


@login_required
def export_json(request):
    """Export trending topics as JSON (logged-in users only)."""
    topics = _with_latest_virality(
        TrendTopic.objects.filter(is_active=True).order_by('-current_interest')
    )
    data = [
        {
            'keyword': t.keyword,
            'category': t.get_category_display(),
            'source': t.source,
            'interest_score': t.current_interest,
            'growth_rate': t.growth_rate,
            'virality_score': t.latest_virality_score,
            'is_breaking': t.is_breaking,
            'first_detected': t.first_detected.isoformat()
            if t.first_detected
            else None,
            'last_updated': t.last_updated.isoformat()
            if t.last_updated
            else None,
        }
        for t in topics
    ]

    return JsonResponse(
        {
            'trends': data,
            'total': len(data),
            'exported_at': timezone.now().isoformat(),
        }
    )
