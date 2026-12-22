"""LLM JSON parsing and the lightweight forecast fallback."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.ai_engine.services import parse_llm_json
from apps.ml_engine.models import MLPrediction
from apps.ml_engine.services import ProphetForecaster
from apps.trends.models import TrendDataPoint, TrendTopic


class ParseLlmJsonTests(TestCase):
    def test_plain_json(self):
        self.assertEqual(parse_llm_json('{"a": 1}'), {'a': 1})

    def test_fenced_json_with_and_without_language(self):
        self.assertEqual(
            parse_llm_json('```json\n{"a": 1}\n```'), {'a': 1}
        )
        self.assertEqual(parse_llm_json('```\n{"a": 1}\n```'), {'a': 1})

    def test_prose_around_json(self):
        text = 'Berikut hasilnya: {"a": 1} semoga membantu.'
        self.assertEqual(parse_llm_json(text), {'a': 1})

    def test_unparseable_and_non_object_return_none(self):
        self.assertIsNone(parse_llm_json('tidak ada json di sini'))
        self.assertIsNone(parse_llm_json('[1, 2, 3]'))
        self.assertIsNone(parse_llm_json(''))
        self.assertIsNone(parse_llm_json(None))


class SimpleForecastTests(TestCase):
    def setUp(self):
        self.topic = TrendTopic.objects.create(
            keyword='Tren Ramalan',
            slug='tren-ramalan',
            current_interest=80.0,
            growth_rate=10.0,
        )
        self.forecaster = ProphetForecaster()

    def _add_points(self, values, start_days_ago):
        now = timezone.now()
        for i, value in enumerate(values):
            TrendDataPoint.objects.create(
                topic=self.topic,
                timestamp=now - timedelta(days=start_days_ago - i),
                interest_value=value,
            )

    def test_rising_series_forecasts_rising(self):
        self._add_points([10, 20, 30, 40, 50], start_days_ago=5)
        prediction = self.forecaster._simple_forecast(self.topic)
        self.assertEqual(prediction.trend_direction, 'rising')
        self.assertEqual(len(prediction.forecast_7d), 7)
        self.assertEqual(len(prediction.forecast_30d), 30)
        self.assertEqual(prediction.training_data_points, 5)

    def test_uses_newest_points_not_oldest(self):
        # Long flat history, then a sharp recent rise. Taking the
        # oldest 30 points (the old bug) would miss the rise.
        self._add_points([50.0] * 40, start_days_ago=45)
        self._add_points([60, 70, 80, 90, 100], start_days_ago=5)
        prediction = self.forecaster._simple_forecast(self.topic)
        self.assertEqual(prediction.training_data_points, 30)
        self.assertEqual(prediction.trend_direction, 'rising')
        # Flat old data would forecast about 50 and stay stable.
        self.assertGreater(prediction.forecast_7d[0]['value'], 60)

    def test_no_data_falls_back_to_placeholder(self):
        prediction = self.forecaster._simple_forecast(self.topic)
        self.assertEqual(prediction.model_type, 'heuristic')
        self.assertEqual(len(prediction.forecast_30d), 30)

    def test_forecast_values_stay_in_range(self):
        self._add_points([90, 95, 99, 100, 100], start_days_ago=5)
        prediction = self.forecaster._simple_forecast(self.topic)
        for point in prediction.forecast_30d:
            self.assertGreaterEqual(point['value'], 0)
            self.assertLessEqual(point['value'], 100)
            self.assertLessEqual(point['lower'], point['value'])
            self.assertGreaterEqual(point['upper'], point['value'])


class ChartDataTests(TestCase):
    def test_chart_data_tolerates_missing_keys(self):
        topic = TrendTopic.objects.create(
            keyword='Tren Grafik', slug='tren-grafik'
        )
        prediction = MLPrediction.objects.create(
            topic=topic,
            forecast_7d=[
                {'date': '2026-12-24', 'value': 55.0},
                {'value': 60.0, 'lower': 50.0, 'upper': 70.0},
                'bukan-dict',
            ],
        )
        chart = prediction.forecast_7d_chart_data
        self.assertEqual(chart['labels'], ['2026-12-24', ''])
        self.assertEqual(chart['values'], [55.0, 60.0])
        self.assertEqual(chart['lower'], [0, 50.0])
