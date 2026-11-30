"""
Unit tests for Flask routes.
"""
import pytest
from app import create_app


@pytest.fixture
def client():
    """Create test client."""
    app = create_app('testing')
    app.config['TESTING'] = True

    with app.test_client() as client:
        yield client


class TestRoutes:
    """Tests for application routes."""

    def test_index_route_exists(self, client):
        """Test that index route exists."""
        response = client.get('/')
        assert response.status_code == 200

    def test_index_route_returns_html(self, client):
        """Test that index route returns HTML."""
        response = client.get('/')
        assert response.content_type == 'text/html; charset=utf-8'

    def test_index_route_contains_title(self, client):
        """Test that index route contains PulsePoint title."""
        response = client.get('/')
        assert b'PulsePoint' in response.data

    def test_api_news_route_exists(self, client):
        """Test that API news route exists."""
        response = client.get('/api/news')
        assert response.status_code == 200

    def test_api_news_returns_json(self, client):
        """Test that API news route returns JSON."""
        response = client.get('/api/news')
        assert response.content_type == 'application/json'

    def test_api_news_response_structure(self, client):
        """Test API news response structure."""
        response = client.get('/api/news')
        data = response.get_json()

        assert 'success' in data
        assert 'articles' in data
        assert isinstance(data['articles'], list)

    def test_health_check_route(self, client):
        """Test health check endpoint."""
        response = client.get('/api/health')
        assert response.status_code == 200

        data = response.get_json()
        assert data['status'] == 'healthy'
        assert data['service'] == 'PulsePoint'

    def test_health_check_returns_json(self, client):
        """Test that health check returns JSON."""
        response = client.get('/api/health')
        assert response.content_type == 'application/json'

    def test_404_route(self, client):
        """Test 404 error for non-existent route."""
        response = client.get('/nonexistent')
        assert response.status_code == 404


class TestCaching:
    """Tests for route caching."""

    def test_index_caching(self, client):
        """Test that index route is cached."""
        # First request
        response1 = client.get('/')
        # Second request should be cached
        response2 = client.get('/')

        assert response1.status_code == 200
        assert response2.status_code == 200

    def test_api_news_caching(self, client):
        """Test that API news route is cached."""
        # First request
        response1 = client.get('/api/news')
        # Second request should be cached
        response2 = client.get('/api/news')

        assert response1.status_code == 200
        assert response2.status_code == 200


class TestTemplateRendering:
    """Tests for template rendering."""

    def test_base_template_elements(self, client):
        """Test that base template elements are present."""
        response = client.get('/feed')
        data = response.data.decode('utf-8')

        assert 'PulsePoint' in data
        assert 'Your Streamlined News Pulse' in data
        assert 'Bootstrap' in data or 'bootstrap' in data

    def test_news_container_exists(self, client):
        """Test that news container exists in template."""
        response = client.get('/feed')
        assert b'news-container' in response.data


class TestErrorPolicy:
    """Client-facing error responses must not disclose internal detail."""

    def test_clusters_error_does_not_leak_exception_text(self, client, monkeypatch):
        """/api/clusters must report a generic message, not str(e)."""
        from app.services import briefing

        detail = 'kaboom at /srv/secret/path.py line 42'

        def _explode(*args, **kwargs):
            raise RuntimeError(detail)

        monkeypatch.setattr(briefing, '_get_articles_from_feed', lambda: [
            {'title': 't', 'summary': 's', 'source': 'Test', 'link': 'https://e.com'}
        ])
        monkeypatch.setattr(briefing, 'compute_clusters', _explode)

        response = client.get('/api/clusters')
        body = response.get_data(as_text=True)

        assert response.status_code == 500
        assert detail not in body
        assert 'RuntimeError' not in body
        assert response.get_json()['clusters'] == []


class TestPerformanceEndpointIsInternal:
    """/api/performance reports host utilisation and must not be public."""

    def test_hidden_when_no_token_configured(self, client):
        """Off by default: an operator opts in by setting METRICS_TOKEN."""
        client.application.config['METRICS_TOKEN'] = None

        response = client.get('/api/performance')

        assert response.status_code == 404

    def test_rejected_without_the_header(self, client):
        client.application.config['METRICS_TOKEN'] = 'sekrit'

        response = client.get('/api/performance')

        assert response.status_code == 404

    def test_rejected_with_a_wrong_token(self, client):
        client.application.config['METRICS_TOKEN'] = 'sekrit'

        response = client.get('/api/performance',
                              headers={'X-Metrics-Token': 'guess'})

        assert response.status_code == 404

    def test_does_not_disclose_that_it_exists(self, client):
        """404 body must look like any other missing route."""
        client.application.config['METRICS_TOKEN'] = 'sekrit'

        blocked = client.get('/api/performance').get_data(as_text=True)

        assert 'metrics' not in blocked.lower()
        assert 'cpu' not in blocked.lower()

    def test_allowed_with_the_right_token(self, client):
        client.application.config['METRICS_TOKEN'] = 'sekrit'

        response = client.get('/api/performance',
                              headers={'X-Metrics-Token': 'sekrit'})

        assert response.status_code == 200
        assert response.get_json()['metrics']['system']['cpu_percent'] is not None

    def test_does_not_block_a_worker_for_a_second(self, client):
        """psutil sampling must not stall the request; it used to take ~1s."""
        import time

        client.application.config['METRICS_TOKEN'] = 'sekrit'

        start = time.time()
        client.get('/api/performance', headers={'X-Metrics-Token': 'sekrit'})
        elapsed = time.time() - start

        assert elapsed < 0.5, f'request took {elapsed:.2f}s'


class TestVitalsBeacon:
    """The vitals beacon stays public — browsers post to it — but stays honest."""

    def test_does_not_claim_metrics_were_recorded(self, client):
        response = client.post('/api/performance/vitals',
                               json={'lcp': 1.2, 'fid': 0.1, 'cls': 0.05})

        assert response.status_code == 200
        assert 'recorded' not in response.get_json()['message'].lower()

    def test_oversized_body_is_refused(self, client):
        """MAX_CONTENT_LENGTH caps what an anonymous caller can push."""
        oversized = 'x' * (client.application.config['MAX_CONTENT_LENGTH'] + 1024)

        response = client.post('/api/performance/vitals',
                               data=oversized,
                               content_type='application/json')

        assert response.status_code == 413


class TestSourcesPage:
    """Where you look when a country has gone quiet."""

    def test_sources_page_lists_every_active_feed(self, client):
        body = client.get('/sources').data.decode()

        for feed in client.application.config['RSS_FEEDS']:
            assert feed['name'] in body, feed['name']

    def test_sources_page_renders_with_nothing_recorded(self, client):
        """A cold cache is the first thing anyone will hit."""
        from app import cache

        with client.application.app_context():
            cache.clear()

        response = client.get('/sources')

        assert response.status_code == 200
        assert b'not checked' in response.data

    def test_sources_page_names_a_dark_country(self, client):
        from unittest.mock import patch

        from app.models import FeedResult
        from app.services.feed_health import record

        feeds = [{'name': 'Only Feed', 'url': 'http://ph.example/rss',
                  'country_iso': 'PH', 'lat': 0.0, 'lng': 0.0,
                  'region_name': 'Manila'}]

        with client.application.app_context():
            with patch.dict(client.application.config, {'RSS_FEEDS': feeds}):
                record([FeedResult(source='Only Feed',
                                   url='http://ph.example/rss',
                                   success=False, error='HTTP 403')])

            with patch.dict(client.application.config, {'RSS_FEEDS': feeds}):
                body = client.get('/sources').data.decode()

        assert 'Philippines' in body
        assert 'HTTP 403' in body


class TestSourcesPageReporting:
    """The parts of the health surface that had no test at all."""

    PH = [{'name': 'Only Feed', 'url': 'http://ph.example/rss',
           'country_iso': 'PH', 'lat': 0.0, 'lng': 0.0, 'region_name': 'Manila'}]

    @staticmethod
    def _plant(client, feeds, results):
        """Record health and seed the article cache.

        Without the seed, /feed's own fetch would run for real and
        overwrite the planted state with the live feeds' outcomes.
        """
        from unittest.mock import patch

        from app import cache
        from app.services.articles import ARTICLES_CACHE_KEY
        from app.services.feed_health import record

        with client.application.app_context():
            with patch.dict(client.application.config, {'RSS_FEEDS': feeds}):
                record(results)
            cache.set(ARTICLES_CACHE_KEY, [], timeout=600)

    def test_the_feed_page_names_a_dark_country(self, client):
        from unittest.mock import patch

        from app.models import FeedResult

        self._plant(client, self.PH, [
            FeedResult(source='Only Feed', url='http://ph.example/rss',
                       success=False, error='HTTP 403'),
        ])

        with patch.dict(client.application.config, {'RSS_FEEDS': self.PH}):
            body = client.get('/feed').data.decode()

        assert 'Philippines has no sources' in body
        assert 'href="/sources"' in body

    def test_the_feed_page_says_nothing_while_coverage_is_intact(self, client):
        from unittest.mock import patch

        from app.models import Article, FeedResult

        self._plant(client, self.PH, [
            FeedResult(source='Only Feed', url='http://ph.example/rss',
                       articles=[Article(title='t', link='http://ph.example/1',
                                         summary='.', source='Only Feed')]),
        ])

        with patch.dict(client.application.config, {'RSS_FEEDS': self.PH}):
            body = client.get('/feed').data.decode()

        assert 'has no sources' not in body

    def test_sources_lists_failures_first(self, client):
        """Why anyone opens the page. With 35 rows, three failures sorted
        to the bottom is the difference between useful and a wall."""
        from unittest.mock import patch

        from bs4 import BeautifulSoup

        from app.models import Article, FeedResult

        def ok(name, url):
            return FeedResult(source=name, url=url, articles=[
                Article(title='t', link=f'{url}/1', summary='.', source=name)])

        # Config order deliberately puts the failure last, so an unsorted
        # page and a reversed sort both fail this.
        feeds = [
            {'name': name, 'url': f'http://{name.lower()}.example/rss',
             'country_iso': 'GB', 'lat': 0.0, 'lng': 0.0, 'region_name': 'x'}
            for name in ('Alpha', 'Bravo', 'Charlie', 'Zulu')
        ]
        self._plant(client, feeds, [
            ok('Alpha', 'http://alpha.example/rss'),
            ok('Bravo', 'http://bravo.example/rss'),
            FeedResult(source='Zulu', url='http://zulu.example/rss',
                       success=False, error='HTTP 500'),
            # Charlie is never recorded, so it reads as 'not checked'.
        ])

        with patch.dict(client.application.config, {'RSS_FEEDS': feeds}):
            soup = BeautifulSoup(client.get('/sources').data, 'html.parser')

        order = [cell.get_text(strip=True)
                 for cell in soup.select('.source-name')]
        assert order == ['Zulu', 'Charlie', 'Alpha', 'Bravo']

    def test_a_cold_cache_does_not_read_as_total_failure(self, client):
        """Every deploy restarts the server. '0 of 35 reporting' on the
        first visit afterwards reads as everything having failed."""
        from app import cache

        with client.application.app_context():
            cache.clear()

        body = client.get('/sources').data.decode()

        assert '0 of' not in body
        assert 'Nothing checked yet' in body
