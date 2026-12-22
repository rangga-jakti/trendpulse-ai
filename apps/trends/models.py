from django.db import models
from django.utils import timezone


class TrendTopic(models.Model):
    """Represents a trending topic detected from Google Trends or News"""
    
    CATEGORY_CHOICES = [
        ('technology', 'Teknologi'),
        ('business', 'Bisnis'),
        ('entertainment', 'Hiburan'),
        ('sports', 'Olahraga'),
        ('politics', 'Politik'),
        ('science', 'Sains'),
        ('health', 'Kesehatan'),
        ('general', 'Umum'),
    ]
    
    SOURCE_CHOICES = [
        ('google_trends', 'Google Trends'),
        ('news_api', 'News API'),
        ('combined', 'Gabungan'),
    ]

    keyword = models.CharField(max_length=255, unique=True, db_index=True)
    slug = models.SlugField(max_length=255, unique=True)
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='general')
    source = models.CharField(max_length=50, choices=SOURCE_CHOICES, default='google_trends')
    
    # Current metrics
    current_interest = models.FloatField(default=0.0, help_text='0-100 scale from Google Trends')
    peak_interest = models.FloatField(default=0.0)
    growth_rate = models.FloatField(default=0.0, help_text='Percentage growth in last 24h')
    
    # Flags
    is_active = models.BooleanField(default=True)
    is_breaking = models.BooleanField(default=False, help_text='Sudden spike detected')
    
    # Timestamps
    first_detected = models.DateTimeField(default=timezone.now)
    last_updated = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-current_interest', '-last_updated']
        verbose_name = 'Topik Tren'
        verbose_name_plural = 'Topik-Topik Tren'
        indexes = [
            # Dashboard and API list active topics by interest.
            models.Index(
                fields=['is_active', '-current_interest'],
                name='trend_active_interest_idx',
            ),
            models.Index(
                fields=['is_active', 'is_breaking', '-growth_rate'],
                name='trend_breaking_idx',
            ),
        ]
    
    def __str__(self):
        return self.keyword
    
    @property
    def virality_score(self):
        # Views that list many topics annotate latest_virality_score
        # instead of calling this per row (one query per topic).
        if hasattr(self, 'latest_virality_score'):
            return self.latest_virality_score or 0.0
        latest = self.virality_scores.order_by('-calculated_at', '-id').first()
        return latest.score if latest else 0.0

    @property
    def latest_prediction(self):
        return self.predictions.order_by('-created_at', '-id').first()


class TrendDataPoint(models.Model):
    """Time-series data points for a trend topic"""
    
    topic = models.ForeignKey(TrendTopic, on_delete=models.CASCADE, related_name='data_points')
    timestamp = models.DateTimeField(db_index=True)
    interest_value = models.FloatField(help_text='Interest value 0-100')
    news_count = models.IntegerField(default=0, help_text='Number of news articles at this time')
    
    class Meta:
        ordering = ['timestamp']
        unique_together = ['topic', 'timestamp']
        verbose_name = 'Data Point Tren'
    
    def __str__(self):
        return f"{self.topic.keyword} @ {self.timestamp}: {self.interest_value}"


class NewsArticle(models.Model):
    """News articles related to trending topics"""
    
    topic = models.ForeignKey(
        TrendTopic, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='news_articles'
    )
    title = models.TextField()
    description = models.TextField(blank=True)
    url = models.URLField(max_length=1000, unique=True)
    source_name = models.CharField(max_length=255)
    published_at = models.DateTimeField()
    sentiment_score = models.FloatField(default=0.0, help_text='-1 negative, 0 neutral, 1 positive')
    relevance_score = models.FloatField(default=0.0)
    
    class Meta:
        ordering = ['-published_at']
        verbose_name = 'Artikel Berita'
        indexes = [
            models.Index(fields=['-published_at'], name='news_published_idx'),
            models.Index(
                fields=['topic', '-published_at'], name='news_topic_pub_idx'
            ),
        ]
    
    def __str__(self):
        return self.title[:80]
