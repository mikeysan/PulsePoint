"""
What the production content security policy permits, and what it forbids.

Talisman only runs when TALISMAN_FORCE_HTTPS is set, which ProductionConfig
does. Verified against this code with that switch on: before the delivery
layer was fixed, the globe loaded nothing at all under this policy — d3
came from d3js.org, the atlas from unpkg.com, and five script blocks were
inline.
"""
import pytest

from app import create_app


@pytest.fixture
def policy(monkeypatch):
    """The Content-Security-Policy a production response carries."""
    monkeypatch.setenv('SECRET_KEY', 'test-only')
    monkeypatch.setenv('CACHE_TYPE', 'SimpleCache')

    app = create_app('production')

    with app.test_client() as client:
        # Talisman reads this to decide the request was already secure;
        # without it every response is a redirect to https.
        response = client.get('/api/health', headers={'X-Forwarded-Proto': 'https'})

    header = response.headers.get('Content-Security-Policy')
    assert header, 'production sent no policy at all'
    return header


def directive(policy, name):
    for part in policy.split(';'):
        tokens = part.split()
        if tokens and tokens[0] == name:
            return tokens[1:]
    return None


def test_scripts_come_from_this_project_or_jsdelivr(policy):
    """jsdelivr stays: the feed page loads Bootstrap from it."""
    assert directive(policy, 'script-src') == [
        "'self'", 'https://cdn.jsdelivr.net'
    ]


def test_script_src_permits_no_inline(policy):
    assert "'unsafe-inline'" not in directive(policy, 'script-src')


def test_style_src_permits_inline(policy):
    """base.html inlines critical CSS deliberately, and 16 style
    attributes remain across the globe and the feed."""
    assert "'unsafe-inline'" in directive(policy, 'style-src')


def test_fonts_and_connections_are_first_party(policy):
    """Inter is self-hosted and the only thing fetched is this app's API."""
    assert directive(policy, 'font-src') == ["'self'"]
    assert directive(policy, 'connect-src') == ["'self'"]


def test_no_third_party_script_origins_beyond_jsdelivr(policy):
    for origin in ('d3js.org', 'unpkg.com', 'fonts.googleapis.com'):
        assert origin not in policy
