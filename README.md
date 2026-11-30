# PulsePoint

> **Your Streamlined News Pulse** — Stay informed, without the noise.

PulsePoint is a modern, minimalist RSS news aggregator that consolidates live feeds from trusted sources into a clean, responsive interface. Built with Flask and Bootstrap 5, it prioritizes security, performance, and simplicity.

[![Run Tests](https://github.com/mikeysan/PulsePoint/actions/workflows/tests.yml/badge.svg)](https://github.com/mikeysan/PulsePoint/actions/workflows/tests.yml)

## Features

- 📰 **Multi-source aggregation** — Fetches from 35 active sources across 44 configured
- ⚡ **Async RSS parsing** — Fast, concurrent feed fetching
- 🎨 **Minimalist UI** — Clean, responsive Bootstrap 5 design
- 🔒 **Security-first** — Input sanitization, XSS protection, security headers
- 💾 **Smart caching** — Reduces load and respects rate limits
- 🧪 **Comprehensive tests** — 115 tests with pytest
- 🚀 **CI/CD** — Automated testing with GitHub Actions

## News Sources

PulsePoint aggregates news from multiple news sources from around the world.


## Tech Stack

**Backend:**
- Flask 3.1
- Flask-Caching
- Flask-Talisman (security headers)
- feedparser (RSS parsing)
- aiohttp (async HTTP)
- bleach (input sanitization)

**Frontend:**
- Bootstrap 5
- Custom CSS (minimalist design)

**Testing:**
- pytest
- pytest-asyncio
- pytest-cov

**Deployment:**
- Gunicorn (WSGI server)
- Nginx (reverse proxy)

## Quick Start

### Prerequisites

- Python 3.12+
- pip

### Local Development

1. **Clone the repository:**
   ```bash
   git clone https://github.com/mikeysan/PulsePoint.git
   cd PulsePoint
   ```

2. **Install dependencies:**
   ```bash
   cd backend
   pip install -r requirements.txt
   ```

3. **Set up environment variables:**
   ```bash
   cp .env.example .env
   # Edit .env with your configuration
   ```

4. **Run the application:**
   ```bash
   python wsgi.py
   ```

5. **Access the application:**
   - Web interface: http://localhost:8000
   - API endpoint: http://localhost:8000/api/news
   - Health check: http://localhost:8000/api/health

### Running Tests

```bash
cd backend

# Run all unit tests
pytest tests -v

# Run with coverage
pytest --cov=app tests/

# Quick test
pytest --maxfail=1 --disable-warnings -q
```



## Project Structure

```
PulsePoint/
│
├── backend/
│   ├── app/
│   │   ├── __init__.py          # Flask app factory
│   │   ├── routes.py            # API routes and views
│   │   ├── models.py            # Data models
│   │   ├── services/
│   │   │   └── rss_reader.py    # RSS feed fetching logic
│   │   └── utils/
│   │       └── security.py      # Security utilities
│   ├── tests/
│   │   ├── test_routes.py
│   │   ├── test_rss_reader.py
│   │   └── test_security.py
│   ├── requirements.txt
│   ├── config.py                # Configuration management
│   ├── wsgi.py                  # WSGI entry point
│   └── pytest.ini
│
├── frontend/
│   ├── static/
│   │   └── css/
│   │       └── style.css
│   └── templates/
│       ├── base.html
│       └── index.html
│

├── .github/
│   └── workflows/
│       └── tests.yml
│
├── LICENSE
└── README.md
```

## Configuration

Create a `.env` file in the `backend/` directory:

```env
FLASK_ENV=development
SECRET_KEY=your-secret-key-here
CACHE_TYPE=SimpleCache
CACHE_DEFAULT_TIMEOUT=300
REQUEST_TIMEOUT=5
MAX_ARTICLES_PER_FEED=10
TALISMAN_FORCE_HTTPS=false
```

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `FLASK_ENV` | Environment (development/production) | `production` |
| `SECRET_KEY` | Flask secret key | Random |
| `CACHE_TYPE` | Cache backend type | `SimpleCache`, or `RedisCache` under `FLASK_ENV=production` |
| `CACHE_DEFAULT_TIMEOUT` | Cache timeout in seconds | `300` |
| `REQUEST_TIMEOUT` | RSS request timeout in seconds | `5` |
| `MAX_ARTICLES_PER_FEED` | Max articles per feed | `10` |
| `TALISMAN_FORCE_HTTPS` | Force HTTPS **and send the security headers** | `false` |
| `METRICS_TOKEN` | Enables `/api/performance`; required in `X-Metrics-Token` | unset (endpoint off) |
| `MAX_CONTENT_LENGTH` | Max request body in bytes | `65536` |

#### Security headers

`TALISMAN_FORCE_HTTPS=true` is the single switch for both HTTPS enforcement
and the Content-Security-Policy; with it unset, neither is sent. The app must
sit behind something that sets `X-Forwarded-Proto`, which the nginx front end
does — without it Talisman redirects every request, including the service
worker's own fetch of `/sw.js`.

The policy serves d3, topojson, the country atlas and Inter from
`static/vendor`, so no third-party script origin is needed beyond jsdelivr for
the feed page's Bootstrap. It forbids inline script, which is why page
JavaScript lives in `static/js` rather than in the templates. Inline *styles*
are permitted: the critical CSS in `base.html` is inlined deliberately.

## API Endpoints

### `GET /`
Renders the 3D globe visualization (the landing page).

**Response:** HTML

### `GET /feed`
Renders the news feed page.

**Response:** HTML

### `GET /api/news`
Returns all aggregated news articles as JSON.

### `GET /api/performance`
**Internal only.** Reports host CPU, memory and disk. Disabled unless
`METRICS_TOKEN` is set, and then requires that value in an `X-Metrics-Token`
header; unauthorized callers get a 404 so the endpoint is not disclosed.

`cpu_percent` is average utilisation since the previous request, not an
instantaneous sample, so polling twice in quick succession reports `0.0`.

Block it at the edge as well — the in-app token is a backstop, not the only
line. In the Nginx server block:

```nginx
location = /api/performance {
    allow 127.0.0.1;
    deny all;
}
```

An IP allowlist inside Flask would not work here: the app runs behind Nginx
without `ProxyFix`, so `request.remote_addr` is the proxy address for every
caller.

**Response:**
```json
{
  "success": true,
  "count": 95,
  "articles": [
    {
      "title": "Article Title",
      "link": "https://example.com/article",
      "summary": "Article summary...",
      "source": "BBC News",
      "published": "Wed, 08 Jan 2025 12:00:00 GMT",
      "published_parsed": "2025-01-08T12:00:00"
    }
  ]
}
```

### `GET /api/health`
Health check endpoint for monitoring.

**Response:**
```json
{
  "status": "healthy",
  "service": "PulsePoint"
}
```

## Security Features

- **Input Sanitization** — All user-facing content is sanitized using bleach
- **XSS Protection** — HTML tags stripped from titles and summaries
- **URL Validation** — Only HTTP/HTTPS URLs allowed
- **Security Headers** — Flask-Talisman enforces HTTPS and CSP in production
- **Rate Limiting** — Caching prevents excessive RSS requests

## Testing

Tests are written using pytest. Coverage includes:

- Security utilities (sanitization, validation)
- RSS feed parsing and error handling
- Route responses and template rendering
- Article sorting and data structures
- Globe aggregation, recency ordering and API shape
- Generated CSS artifacts matching their sources

Browser end-to-end tests skip unless a server is running and Playwright
browsers are installed:

```bash
playwright install chromium
python backend/wsgi.py           # then set PULSEPOINT_E2E_URL if not :5000
```

Run tests before every commit:

```bash
cd backend
pytest tests -v
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests: `pytest -v`
5. Commit with descriptive message
6. Push and create a Pull Request

## License

MIT License - see [LICENSE](LICENSE) file for details.

## Acknowledgments

- RSS feeds provided by BBC, The Guardian, Sky News, Al Jazeera, TechCrunch, Wired, The Verge, NASA, CNN, and NPR
- Built with [Flask](https://flask.palletsprojects.com/)
- Styled with [Bootstrap 5](https://getbootstrap.com/)

---

**PulsePoint** — *Stay informed, without the noise.*
