"""
Flask application factory for PulsePoint.
"""
from flask import Flask, make_response
from flask_caching import Cache
from flask_talisman import Talisman
from flask_compress import Compress

from config import get_config

# Initialize extensions
cache = Cache()
talisman = Talisman()
compress = Compress()


def create_app(config_name=None):
    """
    Application factory pattern for Flask.

    Args:
        config_name (str): Configuration environment name

    Returns:
        Flask: Configured Flask application
    """
    app = Flask(
        __name__,
        template_folder='../../frontend/templates',
        static_folder='../../frontend/static',
    )

    # Load configuration
    config_obj = get_config(config_name)
    app.config.from_object(config_obj)

    # Initialize extensions
    cache.init_app(app)

    # Initialize compression middleware
    if app.config.get('ENABLE_COMPRESSION', True):
        compress.init_app(app)

    # Initialize Talisman for security headers (only in production)
    if app.config.get('TALISMAN_FORCE_HTTPS'):
        talisman.init_app(
            app,
            force_https=True,
            strict_transport_security=True,
            content_security_policy={
                'default-src': ["'self'"],
                # jsdelivr stays for the feed page's Bootstrap. Everything
                # the globe runs — d3, topojson, the atlas, Inter — is
                # served from this project, so no other origin is needed.
                'script-src': ["'self'", 'https://cdn.jsdelivr.net'],
                # 'unsafe-inline' is deliberate and limited to styles:
                # base.html inlines its critical CSS as a performance
                # feature, and both pages still set style attributes from
                # JavaScript. Injected styling is a far weaker vector than
                # injected script, which the line above forbids outright.
                'style-src': [
                    "'self'", "'unsafe-inline'", 'https://cdn.jsdelivr.net'
                ],
                'font-src': ["'self'"],
                'img-src': ["'self'", 'data:'],
                'connect-src': ["'self'"],
            },
        )

    # Add performance headers
    @app.after_request
    def add_performance_headers(response):
        # A route that set its own Cache-Control meant it: /sw.js asks for
        # no-cache, and a year-long immutable here would let any shared
        # cache in front of Flask hand out a stale service worker, which
        # is the one file that must never be stale.
        if 'Cache-Control' in response.headers:
            return response

        # Add caching headers for different content types
        if response.content_type and 'text/html' in response.content_type:
            # Stale-while-revalidate for HTML pages
            response.headers['Cache-Control'] = 'public, max-age=300, stale-while-revalidate=600'
        elif response.content_type and ('text/css' in response.content_type or
                                       'application/javascript' in response.content_type):
            # Long caching for static assets
            response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'

        # Add compression header indicator
        if app.config.get('ENABLE_COMPRESSION', True):
            response.headers['Vary'] = 'Accept-Encoding'

        return response

    # Register blueprints
    from .routes import main_bp

    app.register_blueprint(main_bp)

    return app
