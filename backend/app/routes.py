"""
Routes for PulsePoint application.
Defines API endpoints and view handlers using Flask Blueprints.
"""
import hmac
import time

import psutil
from flask import Blueprint, render_template, jsonify, current_app, request, make_response
from werkzeug.exceptions import HTTPException

from . import cache, talisman
from .services.aggregator import get_globe_data
from .utils.assets import PRECACHED, asset_version
from .services.articles import get_articles
from .utils.async_helpers import run_coro

# Prime psutil's CPU delta baseline at import so the handler can sample
# without blocking; the first read otherwise reports 0.0.
psutil.cpu_percent(interval=None)

# Create blueprint
main_bp = Blueprint('main', __name__)


def _metrics_access_allowed():
    """
    Whether the caller may read /api/performance.

    The endpoint reports host CPU, memory and disk, so it is internal-only.
    An IP allowlist would not work here: the app runs behind nginx without
    ProxyFix, so request.remote_addr is the proxy's address for every
    caller, and loopback would match the whole internet. A shared token is
    checked instead, which holds whatever sits in front.

    Returns:
        bool: True only when METRICS_TOKEN is configured and matches.
    """
    expected = current_app.config.get('METRICS_TOKEN')
    if not expected:
        return False

    return hmac.compare_digest(
        request.headers.get('X-Metrics-Token', ''), expected
    )


@main_bp.route('/globe')
def globe_view():
    """
    Render the 3D Globe visualization.
    """
    return render_template('globe_view.html')


@main_bp.route('/')
@cache.cached(timeout=300)  # Cache for 5 minutes (configurable via CACHE_PAGE_TIMEOUT)
def index():
    """
    Render the 3D Globe visualization as the default landing page.

    Returns:
        HTML: Rendered globe template
    """
    return render_template('globe_view.html')


@main_bp.route('/feed')
@cache.cached(timeout=300)  # Cache for 5 minutes (configurable via CACHE_PAGE_TIMEOUT)
def news_feed():
    """
    Render the main news feed page.

    Returns:
        HTML: Rendered template with news articles
    """
    try:
        articles = get_articles()

        from .services.feed_health import snapshot

        return render_template(
            'index.html',
            articles=articles,
            dark_countries=snapshot()['dark_countries'],
        )

    except Exception as e:
        current_app.logger.error(f"Error fetching news: {str(e)}")
        return render_template('index.html', articles=[], error='Failed to load news feed. Please try again later.')


@main_bp.route('/api/news')
@cache.cached(timeout=180)  # Cache for 3 minutes (configurable via CACHE_API_TIMEOUT)
def get_news():
    """
    API endpoint to get news articles as JSON.

    Returns:
        JSON: List of news articles
    """
    try:
        articles_data = [article.to_dict() for article in get_articles()]

        return jsonify(
            {'success': True, 'count': len(articles_data), 'articles': articles_data}
        )

    except Exception as e:
        current_app.logger.error(f"API Error: {str(e)}")
        return jsonify({'success': False, 'error': 'Failed to fetch news articles.'}), 500


@main_bp.route('/sources')
def sources():
    """
    The state of every configured feed.

    Not cached: the page exists to say what is true now, and a report
    that is itself five minutes stale is worse than none.
    """
    from .services.feed_health import snapshot

    health = snapshot()

    # Failures first — that is why anyone opens this page.
    order = {'failing': 0, 'not checked': 1, 'ok': 2}
    health['feeds'].sort(key=lambda row: (order[row['status']], row['name']))

    return render_template('sources.html', health=health)


@main_bp.route('/api/health')
def health_check():
    """
    Health check endpoint for monitoring.

    Returns:
        JSON: Health status
    """
    return jsonify({'status': 'healthy', 'service': 'PulsePoint'})


@main_bp.route('/api/globe-data')
def get_globe_data_api():
    """
    API endpoint to get aggregated globe data.
    """
    try:
        # Run async aggregator in sync context
        data = run_coro(get_globe_data)

        return jsonify(data)
    except Exception as e:
        current_app.logger.error(f"Globe API Error: {str(e)}")
        return jsonify({'error': 'Failed to load globe data.'}), 500


@main_bp.route('/api/performance')
def performance_monitoring():
    """
    Performance monitoring endpoint for tracking application metrics.

    Returns:
        JSON: Performance metrics and system information
    """
    if not _metrics_access_allowed():
        # 404 rather than 403: an internal endpoint should not confirm it exists.
        return jsonify({'error': 'Not found.'}), 404

    try:
        # interval=None samples against the previous call rather than blocking
        # for a second. The figure is therefore average utilisation since the
        # last scrape, not an instantaneous reading — two calls in quick
        # succession legitimately report 0.0.
        cpu_percent = psutil.cpu_percent(interval=None)
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage('/')

        # Cache metrics
        cache_stats = {
            'type': current_app.config.get('CACHE_TYPE', 'unknown'),
            'default_timeout': current_app.config.get('CACHE_DEFAULT_TIMEOUT', 300),
        }

        # RSS feed configuration
        rss_config = {
            'total_feeds': len(current_app.config['RSS_FEEDS']),
            'timeout': current_app.config['REQUEST_TIMEOUT'],
            'max_articles_per_feed': current_app.config['MAX_ARTICLES_PER_FEED'],
        }

        metrics = {
            'timestamp': time.time(),
            'system': {
                'cpu_percent': cpu_percent,
                'memory_percent': memory.percent,
                'memory_available_gb': round(memory.available / (1024**3), 2),
                'disk_percent': disk.percent,
                'disk_free_gb': round(disk.free / (1024**3), 2),
            },
            'cache': cache_stats,
            'rss_config': rss_config,
            'performance_features': {
                'compression_enabled': current_app.config.get('ENABLE_COMPRESSION', True),
                'critical_css_enabled': True,
                'resource_hints_enabled': True,
                'async_css_loading': True,
            }
        }

        return jsonify({
            'success': True,
            'metrics': metrics,
            'service': 'PulsePoint Performance Monitor'
        })

    except Exception as e:
        current_app.logger.error(f"Performance monitoring error: {str(e)}")
        return jsonify({
            'success': False,
            'error': 'Failed to retrieve performance metrics.',
            'service': 'PulsePoint Performance Monitor'
        }), 500


@main_bp.route('/api/performance/vitals', methods=['POST'])
def record_core_web_vitals():
    """
    Endpoint to record Core Web Vitals metrics from client-side.

    Returns:
        JSON: Success status
    """
    try:
        data = request.get_json()

        if not data:
            return jsonify({'success': False, 'error': 'No data provided'}), 400

        # Log the Core Web Vitals metrics
        current_app.logger.info(f"Core Web Vitals - LCP: {data.get('lcp')}, FID: {data.get('fid')}, CLS: {data.get('cls')}")

        # Logged only. There is no metrics store behind this, so the response
        # must not claim the values were recorded anywhere.
        return jsonify({
            'success': True,
            'message': 'Core Web Vitals received.',
            'received_at': time.time()
        })

    except HTTPException:
        # Werkzeug's own responses carry the right status — 413 for a body over
        # MAX_CONTENT_LENGTH, 400 for malformed JSON. Reporting those as 500
        # would misattribute a client error to the server.
        raise
    except Exception as e:
        current_app.logger.error(f"Error recording Core Web Vitals: {str(e)}")
        return jsonify({'success': False, 'error': 'Failed to record metrics.'}), 500


@main_bp.route('/api/briefing')
@cache.cached(timeout=3600)
def get_briefing():
    """
    Returns the daily news briefing generated via Ollama.
    Cached for 1 hour. Falls back gracefully if Ollama is unavailable.
    """
    try:
        from .services.briefing import get_briefing
        data = get_briefing()
        return jsonify(data)
    except Exception as e:
        current_app.logger.error(f"Briefing error: {str(e)}")
        return jsonify({'available': False, 'reason': 'internal_error'})


@main_bp.route('/api/clusters')
def get_clusters():
    """
    Returns raw article clusters without AI summarization.
    """
    try:
        from .services.briefing import _get_articles_from_feed, compute_clusters
        articles = _get_articles_from_feed()
        clusters = compute_clusters(articles)
        return jsonify({'clusters': clusters, 'article_count': len(articles)})
    except Exception as e:
        current_app.logger.error(f"Clusters error: {str(e)}")
        return jsonify({'clusters': [], 'error': 'Failed to compute clusters.'}), 500


@main_bp.route('/manifest.json')
def manifest():
    """Serve PWA manifest."""
    return current_app.send_static_file('manifest.json')


# A worker runs under the policy served with its own script, not the
# page's. This one fetches the origins in sw.js's CACHEABLE_ORIGINS itself,
# so it must be allowed to connect to them, which the pages need not be.
SERVICE_WORKER_POLICY = {
    'default-src': "'self'",
    'connect-src': ["'self'", 'https://cdn.jsdelivr.net'],
}


@main_bp.route('/sw.js')
@talisman(content_security_policy=SERVICE_WORKER_POLICY)
def service_worker():
    """
    Serve the PWA service worker.

    Rendered rather than served as a static file so its cache name can
    carry a fingerprint of the assets it caches. no-cache because the
    browser must see a new worker to install one.
    """
    body = render_template(
        'sw.js',
        asset_version=asset_version(),
        assets_to_cache=list(PRECACHED),
    )

    response = make_response(body)
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Cache-Control'] = 'no-cache'
    return response
