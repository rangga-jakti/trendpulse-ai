# TrendPulse AI

> Indonesian internet trend radar with AI analysis and ML forecasting

[![Python](https://img.shields.io/badge/Python-3.12-blue?style=flat-square&logo=python)](https://python.org)
[![Django](https://img.shields.io/badge/Django-5.0-green?style=flat-square&logo=django)](https://djangoproject.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)
[![Groq](https://img.shields.io/badge/LLM-Groq%20LLaMA%203.3-orange?style=flat-square)](https://groq.com)

TrendPulse collects trending topics from Google Trends Indonesia and
related news, scores how viral each topic is, and can explain a topic
with an LLM (Groq LLaMA 3.3, OpenAI as fallback) and forecast its
interest with Prophet. When Prophet or the historical data is not
available, a lightweight linear forecast is used instead. When
pytrends cannot return historical interest, the app stores a clearly
simulated placeholder series seeded from the keyword, so treat those
points as demo data, not measurements.

## Features

| Feature | Description |
|--------|-------------|
| Trend radar | Trending topics from the Google Trends Indonesia RSS feed |
| Breaking trends | Topics with growth above 100 percent are flagged |
| Virality score | 0 to 100 score from search volume, growth velocity, news coverage, and momentum |
| AI analysis | LLM explanation of why a topic trends, plus content ideas per platform |
| ML prediction | Prophet forecast up to 30 days, linear fallback without Prophet |
| Live news | Related articles from Google News RSS, NewsAPI when a key is set |
| Export | CSV and JSON export for logged-in users |
| Auth | Register and login; analysis, prediction, manual fetch, and export need an account |

## Quick start

Prerequisites: Python 3.12 or newer. PostgreSQL, Redis, and API keys
are optional for a first local run.

```bash
git clone https://github.com/rangga-jakti/trendpulse-ai.git
cd trendpulse-ai

python -m venv venv
# Windows: venv\Scripts\activate
source venv/bin/activate

pip install -r requirements.txt

cp .env.example .env
# Edit .env if you want PostgreSQL, Redis, or API keys.
# With no database variables set, the app uses a local SQLite file.

python manage.py migrate
python manage.py createsuperuser
python manage.py fetch_trends --demo   # demo data, no API keys needed
python manage.py runserver
```

Open http://127.0.0.1:8000

For real data instead of demo data, run `python manage.py fetch_trends`.
Periodic fetching runs through Celery Beat, or through the in-process
scheduler when `SCHEDULER_ENABLED=True` is set in exactly one
long-running process.

## Configuration

Settings live in `trendpulse/settings.py` and read environment
variables. See `.env.example` for the full list. The important ones:

| Variable | Default | Notes |
|----------|---------|-------|
| `SECRET_KEY` | development fallback | Required when `DEBUG=False` |
| `DEBUG` | `True` | Set `False` in production |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma separated |
| `DATABASE_URL` | empty | Wins over the `DB_*` variables |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | empty | PostgreSQL when `DB_NAME` is set; SQLite otherwise |
| `REDIS_URL` | empty | Enables the Redis cache; in-memory cache otherwise |
| `SCHEDULER_ENABLED` | `False` | In-process periodic fetching, one process only |
| `GROQ_API_KEY` | empty | Enables LLM analysis |
| `OPENAI_API_KEY` | empty | LLM fallback |
| `NEWS_API_KEY` | empty | NewsAPI; Google News RSS is used without it |
| `MAX_TRENDS_PER_FETCH` | `20` | Topics kept per fetch |

With `DEBUG=False` the app refuses to start without `SECRET_KEY` and
turns on secure cookies, HSTS, and SSL redirect (set
`SECURE_SSL_REDIRECT=False` if your platform already redirects).

## Tests

The test suite uses a lightweight dependency set, so it runs without
Prophet, pandas, or any API keys:

```bash
pip install -r requirements-test.txt
python manage.py test tests
```

52 tests cover virality scoring and latest-score queries, traffic
parsing and slug collisions, LLM JSON parsing, the forecast fallback,
dashboard and API views (including a query-count guard against N+1
regressions), login-protected endpoints, auth edge cases such as
off-site redirect attempts and weak passwords, settings wiring, and
the scheduler start guards. CI runs the same suite plus Django system
checks and a missing-migration check on every push and pull request.

## Tech stack

**Backend:** Python 3.12, Django 5.0, PostgreSQL or SQLite, Celery, APScheduler
**AI and ML:** Groq LLaMA 3.3, OpenAI fallback, Prophet, scikit-learn
**Data:** Google Trends RSS, pytrends, Google News RSS, NewsAPI
**Frontend:** TailwindCSS, Alpine.js, Chart.js, HTMX

## License

MIT License. See [LICENSE](LICENSE) for details.
